"""Identidade exclusiva da administração do Gestor. Datas internas em UTC."""

import base64, hashlib, hmac, json, re, secrets, sqlite3, time
from datetime import datetime, timezone
from cryptography.hazmat.primitives.ciphers.aead import AESGCM


class Denied(Exception):
    def __init__(self, msg="Acesso negado.", status=403):
        self.msg, self.status = msg, status


def iso(t):
    return datetime.fromtimestamp(t, timezone.utc).isoformat()


def digest(s):
    return hashlib.sha256(s.encode()).hexdigest()


def now():
    return int(time.time())


def dbopen(path):
    db = sqlite3.connect(path, timeout=12, isolation_level=None)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA foreign_keys=ON")
    return db


def init(db):
    db.executescript("""
    CREATE TABLE IF NOT EXISTS admins(name TEXT PRIMARY KEY,role TEXT NOT NULL,pw TEXT NOT NULL,seed BLOB NOT NULL,last_step INTEGER NOT NULL,active INTEGER NOT NULL DEFAULT 1);
    CREATE TABLE IF NOT EXISTS sessions(id TEXT PRIMARY KEY,token TEXT UNIQUE,name TEXT REFERENCES admins(name),start INTEGER,last INTEGER,mfa INTEGER,fresh INTEGER);
    CREATE TABLE IF NOT EXISTS attempts(bucket TEXT,at INTEGER);
    CREATE INDEX IF NOT EXISTS attempt_time ON attempts(at);
    CREATE TABLE IF NOT EXISTS admin_events(at INTEGER,name TEXT,action TEXT,result TEXT);
    CREATE TABLE IF NOT EXISTS operations(actor TEXT,id TEXT,action TEXT,result TEXT,PRIMARY KEY(actor,id));
    """)


def audit(db, name, action, result):
    db.execute(
        "INSERT INTO admin_events VALUES(?,?,?,?)", (now(), name, action, result)
    )


def throttle(db, bucket, limit, window=900):
    owned = not db.in_transaction
    if owned:
        db.execute("BEGIN IMMEDIATE")
    try:
        t = now()
        db.execute("DELETE FROM attempts WHERE at<?", (t - 86400,))
        ident = digest(bucket)
        n = db.execute("SELECT count(*) FROM attempts WHERE bucket=? AND at>?", (ident, t-window)).fetchone()[0]
        if n >= limit:
            raise Denied("Limite de tentativas atingido. Aguarde para tentar novamente.", 429)
        db.execute("INSERT INTO attempts VALUES(?,?)", (ident, t))
        if owned:
            db.commit()
    except BaseException:
        if owned:
            db.rollback()
        raise


def password(p, salt=None):
    if not isinstance(p, str) or not 12 <= len(p) <= 256:
        raise Denied("Use uma senha de 12 a 256 caracteres.", 400)
    salt = salt or secrets.token_hex(16)
    return (
        salt
        + ":"
        + hashlib.scrypt(
            p.encode(),
            salt=bytes.fromhex(salt),
            n=32768,
            r=8,
            p=3,
            maxmem=64 * 1024 * 1024,
            dklen=32,
        ).hex()
    )


def matches(p, encoded):
    try:
        return hmac.compare_digest(password(p, encoded.split(":")[0]), encoded)
    except (Denied, ValueError):
        return False


def seal(key, data, aad):
    nonce = secrets.token_bytes(12)
    return nonce + AESGCM(key).encrypt(nonce, data, aad.encode())


def unseal(key, data, aad):
    return AESGCM(key).decrypt(data[:12], data[12:], aad.encode())


def totp(seed, step):
    code = hmac.digest(seed, step.to_bytes(8, "big"), "sha1")
    pos = code[-1] & 15
    return f"{(int.from_bytes(code[pos : pos + 4], 'big') & 0x7FFFFFFF) % 1000000:06d}"


def step_for(seed, otp, last):
    if not isinstance(otp, str) or not re.fullmatch("[0-9]{6}", otp):
        return None
    for step in (now() // 30, now() // 30 - 1, now() // 30 + 1):
        if step > last and hmac.compare_digest(totp(seed, step), otp):
            return step


def add(db, key, d):
    name = d.get("username", "")
    role = d.get("role")
    seed = d.get("seed", "").replace(" ", "").upper()
    if (
        not re.fullmatch("[A-Za-z0-9_.@-]{3,64}", name)
        or role not in ("owner", "operator", "viewer")
        or not re.fullmatch("[A-Z2-7]{32}", seed)
    ):
        raise Denied("Confira usuário, perfil e chave do autenticador.", 400)
    raw = base64.b32decode(seed)
    step = step_for(raw, d.get("otp"), -1)
    if step is None:
        raise Denied("Código de confirmação inválido.", 400)
    db.execute(
        "INSERT INTO admins(name,role,pw,seed,last_step) VALUES(?,?,?,?,?)",
        (
            name,
            role,
            password(d.get("password")),
            seal(key, raw, "admin:" + name),
            step,
        ),
    )
    return {"username": name}


def verified_admin(db, name, supplied):
    admin = db.execute("SELECT * FROM admins WHERE name=? AND active=1", (name,)).fetchone()
    encoded = admin["pw"] if admin else "00" * 16 + ":" + "00" * 32
    if not matches(supplied, encoded) or not admin:
        raise Denied("Confira suas credenciais e os campos solicitados.", 401)
    return admin


def verify_otp(db, key, admin, otp):
    name = admin["name"]
    step = step_for(unseal(key, admin["seed"], "admin:" + name), otp, admin["last_step"])
    if step is None or db.execute(
        "UPDATE admins SET last_step=? WHERE name=? AND active=1 AND last_step<?",
        (step, name, step),
    ).rowcount != 1:
        raise Denied("Confira suas credenciais e os campos solicitados.", 401)


def check(db, key, name, p, otp, require_mfa=True):
    admin = verified_admin(db, name, p)
    if require_mfa:
        verify_otp(db, key, admin, otp)


def login_totp_required(db):
    # Somente o booleano JSON false desativa. A 0.3.2 não possui este campo.
    row = db.execute(
        "SELECT json_type(data, '$.admin_login_totp') FROM saas_settings WHERE id=1"
    ).fetchone()
    return row is None or row[0] != "false"


def set_login_policy(db, key, token, data):
    if set(data) != {"required", "password", "otp"} or type(data["required"]) is not bool:
        raise Denied("Confira os campos de confirmação.", 400)
    db.execute("BEGIN IMMEDIATE")
    try:
        actor = session(db, token)
        if actor["role"] != "owner":
            raise Denied()
        required = data["required"]
        if login_totp_required(db) == required:
            raise Denied("A configuração já está nesse estado. Atualize a tela.", 409)
        try:
            check(db, key, actor["name"], data["password"], data["otp"])
        except Denied:
            raise Denied("Confira sua senha e use um código novo do autenticador.", 403) from None
        if db.execute(
            "UPDATE saas_settings SET data=json_set(data,'$.admin_login_totp',json(?)) WHERE id=1",
            (json.dumps(required),),
        ).rowcount != 1:
            raise Denied("Configuração indisponível.", 503)
        db.execute("DELETE FROM sessions")
        audit(db, actor["name"], "auth.setLoginPolicy", "ativado" if required else "desativado")
        db.commit()
    except Exception:
        db.rollback()
        raise
    return {"required": required}


def login(db, key, d, ip):
    name = d.get("username", "")
    if not isinstance(name, str) or len(name) > 64:
        raise Denied()
    throttle(db, "auth-ip:" + ip, 50)
    throttle(db, "auth-user:" + name, 8)
    try:
        verified = verified_admin(db, name, d.get("password"))
        # Política e criação da sessão são serializadas com a alteração pelo proprietário.
        db.execute("BEGIN IMMEDIATE")
        admin = db.execute("SELECT * FROM admins WHERE name=? AND active=1", (name,)).fetchone()
        if not admin or admin["pw"] != verified["pw"]:
            raise Denied("Verifique suas credenciais.", 401)
        required = login_totp_required(db)
        if required:
            verify_otp(db, key, admin, d.get("otp"))
        t = now()
        proof = t if required else 0
        token = secrets.token_urlsafe(32)
        # O hospedeiro 0.3.2 só conhece o hash de uma sessão com MFA confirmado.
        token_hash = digest(token)
        if not required:
            token_hash = "senha:" + token_hash
        db.execute("DELETE FROM sessions WHERE start<=? OR last<=?", (t - 28800, t - 1200))
        db.execute(
            "INSERT INTO sessions VALUES(?,?,?,?,?,?,?)",
            (secrets.token_hex(12), token_hash, name, t, t, proof, proof),
        )
        db.commit()
        return token
    except Denied:
        db.rollback()
        audit(db, "—", "auth.login", "negado")
        raise
    except Exception:
        db.rollback()
        raise


def session(db, token):
    t = now()
    token_hash = digest(token)
    a = db.execute(
        "SELECT s.*,a.role FROM sessions s JOIN admins a ON a.name=s.name WHERE token IN (?,?) AND active=1 AND start>? AND last>?",
        (token_hash, "senha:" + token_hash, t - 28800, t - 1200),
    ).fetchone()
    if not a:
        raise Denied("Entre novamente para continuar.", 401)
    if not a["mfa"] and login_totp_required(db):
        db.execute("DELETE FROM sessions WHERE id=? AND mfa=0", (a["id"],))
        raise Denied("Entre novamente para continuar.", 401)
    if db.execute("UPDATE sessions SET last=? WHERE id=?", (t, a["id"])).rowcount != 1:
        raise Denied("Entre novamente para continuar.", 401)
    return a


def recent(stamp):
    return bool(stamp) and 0 <= now() - stamp < 300


def identity(a, key, token):
    return dict(
        username=a["name"],
        role=a["role"],
        csrf=hmac.digest(key, ("csrf:" + token).encode(), "sha256").hex(),
        fresh=recent(a["mfa"]) and recent(a["fresh"]),
    )


def handle(db, key, a, token, action, d):
    name = a["name"]
    if action == "auth.me":
        return identity(a, key, token)
    if action == "auth.reauth":
        throttle(db, "reauth:" + name, 8)
        need = not recent(a["mfa"])
        check(db, key, name, d.get("password"), d.get("otp"), need)
        db.execute(
            "UPDATE sessions SET fresh=?,mfa=?,token=? WHERE id=?",
            (now(), now() if need else a["mfa"], digest(token), a["id"]),
        )
        return identity(session(db, token), key, token)
    if action == "auth.logout":
        db.execute("DELETE FROM sessions WHERE id=?", (a["id"],))
        return {"ok": True}
    if action == "auth.audit":
        return {
            "events": [
                dict(at=iso(t), username=n, action=c, result=r)
                for t, n, c, r in db.execute(
                    "SELECT * FROM admin_events ORDER BY rowid DESC LIMIT 500"
                )
            ]
        }
    if action == "auth.sessions":
        owner = a["role"] == "owner"
        rows = db.execute(
            "SELECT id,name,start,last FROM sessions WHERE (? OR name=?) AND start>? AND last>?",
            (owner, name, now() - 28800, now() - 1200),
        )
        users = (
            [
                dict(username=n, role=r, active=bool(b))
                for n, r, b in db.execute(
                    "SELECT name,role,active FROM admins ORDER BY name"
                )
            ]
            if owner
            else []
        )
        return dict(
            sessions=[
                dict(
                    id=i,
                    username=n,
                    created=iso(t),
                    expires=iso(min(t + 28800, last + 1200)),
                    current=i == a["id"],
                )
                for i, n, t, last in rows
            ],
            users=users,
        )
    if action == "auth.revoke":
        if not db.execute(
            "DELETE FROM sessions WHERE id=? AND (? OR name=?)",
            (d.get("id"), a["role"] == "owner", name),
        ).rowcount:
            raise Denied()
        return {"ok": True}
    if a["role"] != "owner":
        raise Denied()
    if action == "auth.add":
        return add(db, key, d)
    if action == "auth.toggle":
        target = d.get("username")
        if name == target or type(d.get("active")) != bool:
            raise Denied()
        if not db.execute(
            "UPDATE admins SET active=? WHERE name=?", (d["active"], target)
        ).rowcount:
            raise Denied()
        db.execute("DELETE FROM sessions WHERE name=?", (target,))
        return {"ok": True}
    raise Denied()
