"""Site comercial e painel de titular com identidade vinculada ao host."""

import hmac, json, re, secrets, sqlite3, uuid, os
from pathlib import Path
from contextlib import closing
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError
import ipaddress
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse, FileResponse
from starlette.concurrency import run_in_threadpool
from . import saas, auth, web, notify, payment, profile
from .auth import Denied, now, digest
from .invites import tenant_url


def init(db):
    db.executescript("""
    CREATE TABLE IF NOT EXISTS portal_schema(version INTEGER PRIMARY KEY);
    INSERT OR IGNORE INTO portal_schema VALUES(1);
    CREATE TABLE IF NOT EXISTS portal_challenges(id TEXT PRIMARY KEY,payload BLOB,proof TEXT,expires INTEGER,tries INTEGER);
    CREATE TABLE IF NOT EXISTS portal_users(company_id TEXT PRIMARY KEY REFERENCES saas_companies(id),username TEXT UNIQUE COLLATE NOCASE,pw TEXT,responsible TEXT,channel TEXT,contact TEXT,UNIQUE(channel,contact));
    CREATE TABLE IF NOT EXISTS portal_sessions(token TEXT PRIMARY KEY,company_id TEXT REFERENCES portal_users(company_id),generation INTEGER,expires INTEGER);
    CREATE TABLE IF NOT EXISTS portal_ops(company_id TEXT,rid TEXT,fp TEXT,result TEXT,PRIMARY KEY(company_id,rid));
    CREATE TABLE IF NOT EXISTS portal_servers(company_id TEXT,id TEXT PRIMARY KEY,name TEXT,url TEXT,box BLOB,UNIQUE(company_id,name));
    """)
    profile.init(db)
    payment.init(db)
    from . import ai

    ai.init(db)
    from . import pb_sync, invites, business, clients

    clients.init(db)
    business.init(db)
    invites.init(db)
    pb_sync.init(db)


def mac(key, s):
    return hmac.digest(key, s.encode(), "sha256").hex()


def opts(obj, *fields):
    return {k: obj[k] for k in fields}


def identify(db, host, base):
    if saas.settings(db)["base_domain"] != base:
        raise Denied("Domínio comercial indisponível.", 503)
    if host == base:
        return None
    suffix = "." + base
    if not host.endswith(suffix):
        raise Denied("Painel indisponível.", 404)
    row = db.execute(
        "SELECT id FROM saas_companies WHERE slug=?", (host[: -len(suffix)],)
    ).fetchone()
    if not row:
        raise Denied("Painel indisponível.", 404)
    return saas.company(db, row[0])


def plans(db):
    items = (saas.plan(db, i) for (i,) in db.execute("SELECT id FROM saas_plans"))
    return [
        opts(
            p,
            "id",
            "name",
            "description",
            "amount_cents",
            "final_cents",
            "duration_days",
            "features",
        )
        for p in items
        if p["active"]
    ]


def catalog(db, key, c, base):
    cfg = saas.settings(db)
    ch = cfg["verification_channel"]
    ps = plans(db)
    return dict(
        plans=ps,
        trial_hours=cfg["trial_hours"],
        channel=ch,
        signup_enabled=bool(
            not c and ps and not cfg["maintenance"] and notify.enabled(db, key, ch)
        ),
        tenant=profile.info(db, c) if c else None,
        base_domain=base,
        prefer_subdomains=cfg["prefer_subdomains"],
        order_history=True,
    )


def _client_ip(req):
    # O proxy autorizado substitui este cabeçalho nos subdomínios diretos.
    # As rotas por caminho continuam usando o contrato do adaptador local.
    values = req.headers.getlist("x-gestor-tenant-ip")
    if not values or os.getenv("GESTOR_PATH_MODE") != "YES" or web.mounted(req):
        return web.client_ip(req)
    from ipaddress import ip_address
    try:
        if (len(values) != 1 or not req.client or not ip_address(req.client.host).is_loopback
                or "%" in values[0]):
            raise ValueError
        return str(ip_address(values[0]))
    except ValueError:
        raise Denied("Origem indisponível.", 403) from None


def address(db, d, ip, origin):
    """Only availability in the local tenant registry, never a DNS assertion."""
    auth.throttle(db, "address:" + ip, 120, 300)
    saas._fields(d, ("name", "slug"))
    cfg = saas.settings(db)
    if cfg["maintenance"]:
        raise Denied("Cadastro em manutenção.", 503)
    name = saas._s(d.get("name", ""), 120, False)
    requested = saas._s(d.get("slug", ""), 30, False).lower()
    if not name and not requested:
        raise Denied("Informe o nome da empresa.", 400)
    if requested and not saas.valid_slug(requested, cfg):
        raise Denied("Subdomínio inválido ou reservado.", 400)
    available = not requested or saas.free_slug(db, requested, cfg)
    slug = requested if requested and available else saas.suggest_slug(db, requested or name, cfg)
    return dict(
        available=available,
        slug=slug,
        url=tenant_url(origin, slug, subdomains=cfg["prefer_subdomains"]),
    )


def signup(db, key, d, ip):
    auth.throttle(db, "signup:" + ip, 30)
    cfg = saas.settings(db)
    if cfg["maintenance"]:
        raise Denied("Cadastro em manutenção.", 503)
    ch = cfg["verification_channel"]
    email = saas._email(d["email"]).lower()
    name = saas._s(d["name"], 120)
    user = saas._s(d["username"], 64)
    if not re.fullmatch(r"[A-Za-z0-9_.-]{3,64}", user):
        raise Denied("Confira o nome de usuário.", 400)
    contact = email if ch == "smtp" else saas._s(d.get("contact"), 20).lstrip("+")
    if ch != "smtp" and not re.fullmatch("[1-9][0-9]{4,14}", contact):
        raise Denied("Confira o contato do canal selecionado.", 400)
    auth.throttle(db, "contact:" + ch + ":" + contact, 4)
    requested = saas._s(d.get("slug", ""), 30, False).lower()
    slug = requested or saas.suggest_slug(db, name, cfg)
    if not saas.valid_slug(slug, cfg):
        raise Denied("Subdomínio inválido ou reservado.", 400)
    if (
        db.execute(
            "SELECT 1 FROM saas_companies WHERE slug=? OR lower(email)=?", (slug, email)
        ).fetchone()
        or db.execute(
            "SELECT 1 FROM portal_users WHERE username=? OR (channel=? AND contact=?)",
            (user, ch, contact),
        ).fetchone()
    ):
        raise Denied("Dados de cadastro indisponíveis.", 409)
    if not saas.plan(db, d["plan_id"])["active"]:
        raise Denied("Plano indisponível.", 409)
    data = dict(
        name=name,
        email=email,
        slug=slug,
        automatic=not requested,
        plan_id=d["plan_id"],
        username=user,
        pw=auth.password(d["password"]),
        responsible=saas._s(d["responsible"], 120),
        channel=ch,
        contact=contact,
        base=cfg["base_domain"],
    )
    challenge = secrets.token_urlsafe(32)
    otp = f"{secrets.randbelow(1000000):06d}"
    db.execute("DELETE FROM portal_challenges WHERE expires<=? OR tries>=5", (now(),))
    db.execute(
        "INSERT INTO portal_challenges VALUES(?,?,?,?,0)",
        (
            challenge,
            auth.seal(key, json.dumps(data).encode(), "signup:" + challenge),
            mac(key, challenge + ":" + otp),
            now() + 900,
        ),
    )
    try:
        notify.send(
            db,
            key,
            ch,
            contact,
            f"Confirme o cadastro de {name} no Gestor com o código {otp}. Validade de 15 minutos. Se não solicitou, ignore.",
        )
    except Exception:
        db.execute("DELETE FROM portal_challenges WHERE id=?", (challenge,))
        raise Denied(
            "Não foi possível confirmar o envio. Confira o canal configurado.", 503
        ) from None
    return dict(challenge=challenge, slug=slug)


def verify(db, key, d, origin):
    challenge = d["challenge"]
    db.execute("BEGIN IMMEDIATE")
    row = db.execute(
        "SELECT * FROM portal_challenges WHERE id=? AND expires>? AND tries<5",
        (challenge, now()),
    ).fetchone()
    if not row or not hmac.compare_digest(
        row["proof"], mac(key, challenge + ":" + str(d.get("otp", "")))
    ):
        db.execute(
            "UPDATE portal_challenges SET tries=tries+1 WHERE id=?", (challenge,)
        )
        db.commit()
        raise Denied("Código inválido ou expirado.", 400)
    v = json.loads(auth.unseal(key, row["payload"], "signup:" + challenge))
    cfg = saas.settings(db)
    if (
        cfg["maintenance"]
        or cfg["base_domain"] != v["base"]
        or cfg["verification_channel"] != v["channel"]
    ):
        raise Denied("Reinicie o cadastro.", 409)
    if db.execute(
        "SELECT 1 FROM saas_companies WHERE lower(email)=?", (v["email"],)
    ).fetchone():
        raise Denied("Cadastro indisponível.", 409)
    if not saas.free_slug(db, v["slug"], cfg):
        if not v.get("automatic"):
            raise Denied("Endereço indisponível. Reinicie o cadastro e escolha outro.", 409)
        v["slug"] = saas.suggest_slug(db, v["name"], cfg)
    if not saas.plan(db, v["plan_id"])["active"]:
        raise Denied("Plano indisponível.", 409)
    c = saas.register_trial(db, opts(v, "name", "email", "slug", "plan_id"))
    db.execute(
        "INSERT INTO portal_users VALUES(?,?,?,?,?,?)",
        (c["id"], v["username"], v["pw"], v["responsible"], v["channel"], v["contact"]),
    )
    db.execute("DELETE FROM portal_challenges WHERE id=?", (challenge,))
    db.commit()
    url = tenant_url(origin, c["slug"], subdomains=cfg["prefer_subdomains"])
    sent = True
    try:
        notify.send(
            db,
            key,
            v["channel"],
            v["contact"],
            f"Seu painel está disponível em {url} . Entre com o usuário e a senha escolhidos no cadastro. O teste termina em {auth.iso(c['expires_at'])}.",
        )
    except Exception:
        sent = False
        auth.audit(db, "portal", "welcome." + c["id"], "envio não confirmado")
    return dict(url=url, notified=sent)


def reset(db, key, c, d, ip):
    if not c:
        raise Denied()
    auth.throttle(db, "reset:" + ip, 20)
    auth.throttle(db, "reset-company:" + c["id"], 4)
    token = secrets.token_urlsafe(32)
    row = db.execute(
        "SELECT channel,contact,pw FROM portal_users WHERE company_id=? AND username=?",
        (c["id"], d.get("username")),
    ).fetchone()
    if row:
        otp = f"{secrets.randbelow(1000000):06d}"
        data = json.dumps(dict(company=c["id"], previous=digest(row["pw"]))).encode()
        db.execute(
            "DELETE FROM portal_challenges WHERE expires<=? OR tries>=5", (now(),)
        )
        db.execute(
            "INSERT INTO portal_challenges VALUES(?,?,?,?,0)",
            (
                token,
                auth.seal(key, data, "reset:" + token),
                mac(key, "reset:" + token + ":" + otp),
                now() + 900,
            ),
        )
        try:
            notify.send(
                db,
                key,
                row["channel"],
                row["contact"],
                f"Código para redefinir sua senha do Gestor: {otp}. Validade de 15 minutos. Se não solicitou, ignore.",
            )
        except Exception:
            db.execute("DELETE FROM portal_challenges WHERE id=?", (token,))
            auth.audit(db, "portal", "reset." + c["id"], "envio não confirmado")
    return {"challenge": token}


def reset_confirm(db, key, c, d):
    if not c:
        raise Denied()
    token = d["challenge"]
    db.execute("BEGIN IMMEDIATE")
    row = db.execute(
        "SELECT * FROM portal_challenges WHERE id=? AND expires>? AND tries<5",
        (token, now()),
    ).fetchone()
    if not row or not hmac.compare_digest(
        row["proof"], mac(key, "reset:" + token + ":" + str(d.get("otp", "")))
    ):
        db.execute("UPDATE portal_challenges SET tries=tries+1 WHERE id=?", (token,))
        db.commit()
        raise Denied("Código inválido ou expirado.", 400)
    data = json.loads(auth.unseal(key, row["payload"], "reset:" + token))
    current = db.execute(
        "SELECT pw FROM portal_users WHERE company_id=?", (c["id"],)
    ).fetchone()
    if (
        data["company"] != c["id"]
        or not current
        or data["previous"] != digest(current[0])
    ):
        raise Denied()
    db.execute(
        "UPDATE portal_users SET pw=? WHERE company_id=?",
        (auth.password(d["password"]), c["id"]),
    )
    db.execute("DELETE FROM portal_sessions WHERE company_id=?", (c["id"],))
    db.execute("DELETE FROM portal_challenges WHERE id=?", (token,))
    auth.audit(db, "empresa/" + c["id"], "reset", "ok")
    db.commit()
    return {"ok": True}


def login(db, c, d, ip, origin):
    user = saas._s(d.get("username"), 64)
    auth.throttle(db, "login:" + ip, 100)
    auth.throttle(db, "portal:" + user.lower(), 10)
    row = db.execute("SELECT * FROM portal_users WHERE username=?", (user,)).fetchone()
    if (
        not auth.matches(
            d.get("password"), row["pw"] if row else "00" * 16 + ":" + "00" * 32
        )
        or not row
        or (c and c["id"] != row["company_id"])
    ):
        raise Denied("Confira os dados de acesso.", 401)
    if not c:
        slug = saas.company(db, row["company_id"])["slug"]
        return dict(url=tenant_url(origin, slug, subdomains=saas.settings(db)["prefer_subdomains"])), None
    token = secrets.token_urlsafe(32)
    db.execute("DELETE FROM portal_sessions WHERE expires<=?", (now(),))
    db.execute(
        "INSERT INTO portal_sessions VALUES(?,?,?,?)",
        (digest(token), c["id"], c["generation"], now() + 3600),
    )
    return dict(ok=True), token


# A extensão de identidade é ativada separadamente. Instalações da geração 3
# sem as tabelas opcionais continuam operando o login original.
def has_identity(db):
    return bool(
        db.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='portal_pb_links'"
        ).fetchone()
    )


def identity_key(db):
    import stat

    file = Path(db.execute("PRAGMA database_list").fetchone()[2]).with_name(
        "identity-pb.key"
    )
    try:
        with os.fdopen(
            os.open(file, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK), "rb"
        ) as f:
            st = os.fstat(f.fileno())
            if (
                not stat.S_ISREG(st.st_mode)
                or st.st_nlink != 1
                or st.st_uid != os.geteuid()
                or st.st_mode & 0o077
            ):
                raise Denied()
            raw = f.read(66)
    except OSError:
        raise Denied("Ingresso pelo Gestor indisponível.", 403) from None
    if not re.fullmatch(rb"[0-9a-f]{64}\n?", raw):
        raise Denied()
    return raw.strip()


def identity_owner(db, cid, secret):
    row = db.execute(
        "SELECT u.pw,u.channel,u.contact,c.email FROM portal_users u "
        "JOIN saas_companies c ON c.id=u.company_id WHERE u.company_id=?",
        (cid,),
    ).fetchone()
    if (
        not row
        or row["channel"] != "smtp"
        or not row["contact"].isascii()
        or row["contact"].lower() != row["email"].lower()
    ):
        raise Denied()
    contact = mac(secret, "contact\n" + row["email"].lower())
    return (
        row["pw"],
        contact,
        mac(secret, "owner\n" + cid + "\n" + contact + "\n" + row["pw"]),
    )


def identity_check_session(db, token_id):
    if has_identity(db):
        linked = db.execute(
            "SELECT company_id,binding FROM portal_pb_links WHERE active_session=?",
            (token_id,),
        ).fetchone()
        if linked:
            try:
                binding = identity_owner(db, linked[0], identity_key(db))[2]
                if hmac.compare_digest(binding, linked[1]):
                    return
            except Denied:
                pass
            raise Denied("Entre no painel da empresa.", 401)


def federate(db, key, c, action, d, req, origin, cookie, secure):
    if not c or not has_identity(db):
        raise Denied()
    cid = c["id"]
    ip = _client_ip(req)
    token = req.cookies.get(cookie, "")
    if action == "identity.status":
        authorize(db, c, token)
        row = db.execute(
            "SELECT linked_at FROM portal_pb_links WHERE company_id=?", (cid,)
        ).fetchone()
        return {"linked": bool(row), "csrf": mac(key, "portal:" + token)}
    auth.throttle(db, "identity-ip:" + ip, 100)
    purpose = d.get("purpose")
    if action == "identity.unlink" or purpose == "link":
        if not hmac.compare_digest(
            mac(key, "portal:" + token), req.headers.get("x-csrf", "")
        ):
            raise Denied()
        authorize(db, c, token)
        if action != "identity.begin":
            auth.throttle(db, "identity-confirm:" + cid, 8)
    db.execute("BEGIN IMMEDIATE")
    if action == "identity.unlink":
        authorize(db, c, token)
        current = db.execute(
            "SELECT pw FROM portal_users WHERE company_id=?", (cid,)
        ).fetchone()
        if not current or not auth.matches(d.get("password"), current[0]):
            raise Denied()
        db.execute("DELETE FROM portal_pb_links WHERE company_id=?", (cid,))
        db.execute("DELETE FROM portal_pb_challenges WHERE company_id=?", (cid,))
        db.execute("DELETE FROM portal_sessions WHERE company_id=?", (cid,))
        auth.audit(db, "empresa/" + cid, "identity.unlink", "ok")
        db.commit()
        r = JSONResponse({"ok": True})
        r.delete_cookie(cookie, secure=secure, httponly=True, samesite="strict")
        return r
    if (
        not web.mounted(req)
        or purpose not in ("login", "link")
        or action not in ("identity.begin", "identity.finish")
    ):
        raise Denied()
    current = saas.company(db, cid)
    if current["slug"] != c["slug"] or not saas.license_state(db, cid)["allowed"]:
        raise Denied()
    if purpose == "link":
        authorize(db, current, token)
    secret = identity_key(db)
    db.execute("DELETE FROM portal_pb_challenges WHERE expires<=?", (now(),))
    generation = current["generation"]
    if action == "identity.begin":
        challenge = secrets.token_hex(32)
        db.execute(
            "INSERT INTO portal_pb_challenges VALUES(?,?,?,?,?)",
            (digest(challenge), cid, generation, purpose, now() + 60),
        )
        db.commit()
        return {"challenge": challenge}
    challenge = d.get("challenge", "")
    if not re.fullmatch("[a-f0-9]{64}", challenge):
        raise Denied()
    if not db.execute(
        "DELETE FROM portal_pb_challenges WHERE challenge=? AND company_id=? "
        "AND generation=? AND purpose=? AND expires>?",
        (digest(challenge), cid, generation, purpose, now()),
    ).rowcount:
        raise Denied()
    # O desafio é consumido inclusive se a prova ou a confirmação falhar.
    db.execute("SAVEPOINT completion")
    try:
        pw, contact, binding = identity_owner(db, cid, secret)
        collection, subject = d.get("collection", ""), d.get("subject", "")
        if not all(
            isinstance(v, str) and re.fullmatch("[a-zA-Z0-9_-]{1,64}", v)
            for v in (collection, subject)
        ):
            raise Denied()
        proof = d.get("proof", "")
        message = "\n".join(
            (
                "gestor-portal-v1",
                origin,
                current["slug"],
                purpose,
                challenge,
                collection,
                subject,
                contact,
            )
        )
        if (
            not isinstance(proof, str)
            or not re.fullmatch("[0-9a-f]{64}", proof)
            or not hmac.compare_digest(mac(secret, message), proof)
        ):
            raise Denied()
        principal = digest(collection + "\n" + subject)
        if purpose == "link":
            if not auth.matches(d.get("password"), pw):
                raise Denied()
            db.execute(
                "INSERT INTO portal_pb_links VALUES(?,?,?,?,NULL)",
                (cid, principal, binding, now()),
            )
            db.execute("DELETE FROM portal_pb_challenges WHERE company_id=?", (cid,))
            response = JSONResponse({"ok": True})
        else:
            linked = db.execute(
                "SELECT active_session FROM portal_pb_links WHERE company_id=? AND principal=? AND binding=?",
                (cid, principal, binding),
            ).fetchone()
            if not linked:
                raise Denied()
            fresh = secrets.token_urlsafe(32)
            db.execute(
                "DELETE FROM portal_sessions WHERE company_id=? AND token IN (?,?)",
                (cid, linked[0], digest(token)),
            )
            db.execute(
                "INSERT INTO portal_sessions VALUES(?,?,?,?)",
                (digest(fresh), cid, generation, now() + 600),
            )
            db.execute(
                "UPDATE portal_pb_links SET active_session=? WHERE company_id=?",
                (digest(fresh), cid),
            )
            response = JSONResponse({"ok": True})
            # O adaptador v3 aceita somente o Max-Age de uma hora. A validade real
            # é sempre conferida no servidor e termina em até dez minutos.
            response.set_cookie(
                cookie,
                fresh,
                httponly=True,
                secure=secure,
                samesite="strict",
                max_age=3600,
            )
    except (Denied, sqlite3.IntegrityError):
        db.execute("ROLLBACK TO completion")
        auth.audit(db, "empresa/" + cid, "identity." + purpose, "negado")
        db.commit()
        raise Denied() from None
    auth.audit(db, "empresa/" + cid, "identity." + purpose, "ok")
    db.commit()
    return response


def authorize(db, c, token):
    if not c:
        raise Denied()
    s = db.execute(
        "SELECT s.*,u.username FROM portal_sessions s JOIN portal_users u ON u.company_id=s.company_id WHERE token=? AND s.company_id=? AND expires>?",
        (digest(token), c["id"], now()),
    ).fetchone()
    if not s:
        raise Denied("Entre no painel da empresa.", 401)
    identity_check_session(db, s["token"])
    state = saas.license_state(db, c["id"], s["generation"])
    if state["generation"] != s["generation"]:
        raise Denied("Licença ou cadastro alterado. Entre novamente.", 401)
    return s, state


def server_view(key, row):
    fields = opts(row, "id", "name", "url")
    return dict(
        fields,
        revision=mac(key, "server:" + json.dumps(fields) + bytes(row["box"]).hex()),
    )


# Metadados locais: nao autoriza conexao nem modifica o motor XUI.
_SERVER_SETTINGS_DEFAULT = dict(
    primary_dns="", alternate_dns="", timezone="America/Sao_Paulo",
    display_order=0, template_language="pt-BR", trial_template="",
)


def _server_dns(value):
    value = saas._s(value, 500, False)
    if not value:
        return ""
    # DNS de reproducao, nao endereco da API. Nao faz consultas de rede.
    url = value if "://" in value else "http://" + value
    try:
        parsed = urlsplit(url)
        host = parsed.hostname
        if (parsed.scheme not in ("http", "https") or not host
                or parsed.username is not None or parsed.password is not None
                or parsed.path not in ("", "/") or parsed.query or parsed.fragment
                or any(c.isspace() or c in "\\?#%" for c in url)
                or (parsed.port is not None and not 1 <= parsed.port <= 65535)):
            raise ValueError()
        try:
            address = ipaddress.ip_address(host)
            host = f"[{address}]" if address.version == 6 else str(address)
        except ValueError:
            host = host.lower()
            if (len(host) > 253 or not all(re.fullmatch(
                    r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?", label)
                    for label in host.split("."))):
                raise ValueError()
        return parsed.scheme + "://" + host + (f":{parsed.port}" if parsed.port else "")
    except ValueError:
        raise ValueError("DNS inválido: informe somente domínio ou origem HTTP/HTTPS.") from None


def _validate_server_settings(data):
    if type(data) is not dict or set(data) != set(_SERVER_SETTINGS_DEFAULT):
        raise ValueError("Confira os campos de configuração do servidor.")
    dns = saas._s(data["alternate_dns"], 8000, False, multiline=True)
    lines = [line for line in dns.splitlines() if line.strip()]
    if len(lines) > 30:
        raise ValueError("Informe até 30 DNS alternativos.")
    tz = saas._s(data["timezone"], 100)
    try:
        ZoneInfo(tz)
    except (ValueError, ZoneInfoNotFoundError):
        raise ValueError("Informe um fuso horário IANA válido.") from None
    lang = saas._s(data["template_language"], 30)
    if not re.fullmatch(r"[a-zA-Z]{2,3}(?:-[a-zA-Z0-9]{2,8})*", lang):
        raise ValueError("Idioma do modelo inválido.")
    return dict(
        primary_dns=_server_dns(data["primary_dns"]),
        alternate_dns="\n".join(dict.fromkeys(_server_dns(line) for line in lines)),
        timezone=tz, display_order=saas._i(data["display_order"], 0, 1000000),
        template_language=lang,
        trial_template=saas._s(data["trial_template"], 20000, False, multiline=True),
    )


def _server_settings_view(db, key, cid, row):
    # Compatibilidade com bases anteriores: leitura nao cria tabelas.
    exists = db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='portal_server_settings'").fetchone()
    saved = db.execute(
        "SELECT box,revision FROM portal_server_settings WHERE company_id=? AND server_id=?",
        (cid, row["id"]),
    ).fetchone() if exists else None
    aad = "server-settings:" + cid + ":" + row["id"]
    if saved:
        values = _validate_server_settings(json.loads(auth.unseal(key, saved[0], aad)))
        rev = saved[1]
    else:
        values, rev = dict(_SERVER_SETTINGS_DEFAULT), 0
    revision = mac(key, aad + ":" + str(rev) + ":" + server_view(key, row)["revision"])
    return dict(values, revision=revision)


def save_server_settings(db, key, cid, d):
    # Chamado exclusivamente por change(), dentro da transacao autenticada.
    if not db.in_transaction:
        raise RuntimeError("Configuração exige transação.")
    if type(d) is not dict or set(d) != {"id", "revision", "settings"}:
        raise Denied("Confira os campos de configuração.", 400)
    ident = saas._s(d["id"], 100)
    revision = saas._s(d["revision"], 64)
    row = db.execute("SELECT * FROM portal_servers WHERE company_id=? AND id=?", (cid, ident)).fetchone()
    if not row:
        raise Denied("Servidor indisponível.", 404)
    current = _server_settings_view(db, key, cid, row)
    if not hmac.compare_digest(current["revision"], revision):
        raise Denied("Configuração alterada. Atualize a página.", 409)
    values = _validate_server_settings(d["settings"])
    # DDL aditiva, transacional, apenas no primeiro salvamento autorizado.
    db.execute("""CREATE TABLE IF NOT EXISTS portal_server_settings(
        company_id TEXT NOT NULL, server_id TEXT PRIMARY KEY REFERENCES portal_servers(id) ON DELETE CASCADE,
        box BLOB NOT NULL, revision INTEGER NOT NULL CHECK(revision>0))""")
    aad = "server-settings:" + cid + ":" + ident
    box = auth.seal(key, json.dumps(values, ensure_ascii=False).encode(), aad)
    updated = db.execute("""INSERT INTO portal_server_settings(company_id,server_id,box,revision) VALUES(?,?,?,1)
        ON CONFLICT(server_id) DO UPDATE SET box=excluded.box,revision=portal_server_settings.revision+1
        WHERE portal_server_settings.company_id=excluded.company_id""", (cid, ident, box))
    if updated.rowcount != 1:
        raise Denied("Configuração indisponível.", 409)
    return {"id": ident}


def edit_server(db, key, cid, d):
    saas._fields(d, ("id", "revision", "name", "url", "secret"))
    row = db.execute(
        "SELECT * FROM portal_servers WHERE id=? AND company_id=?", (d["id"], cid)
    ).fetchone()
    if not row or server_view(key, row)["revision"] != d["revision"]:
        raise Denied("Atualize o cadastro do servidor.", 409)
    name = saas._s(d["name"], 100)
    url = saas._url(d["url"])
    if not url:
        raise Denied("Informe o endereço HTTPS.", 400)
    if url != row["url"]:
        if not d.get("secret"):
            raise Denied("Informe uma nova chave ao mudar o endereço.", 400)
        if db.execute(
            "SELECT 1 FROM panel_plans WHERE company_id=? AND server_id=?",
            (cid, row["id"]),
        ).fetchone():
            raise Denied(
                "Há planos vinculados. Cadastre outro servidor para mudar o destino.",
                409,
            )
    box = (
        auth.seal(
            key, saas._s(d["secret"], 8192).encode(), "server:" + cid + ":" + row["id"]
        )
        if d.get("secret")
        else row["box"]
    )
    db.execute(
        "UPDATE portal_servers SET name=?,url=?,box=? WHERE company_id=? AND id=?",
        (name, url, box, cid, row["id"]),
    )
    return {"id": row["id"]}


def me(db, key, c, token):
    # Uma única fotografia evita combinar métricas de antes e depois de uma
    # suspensão. Se a licença mudar durante a leitura, refaz sem o conteúdo antigo.
    for _ in range(2):
        with saas._snapshot(db):
            s, state = authorize(db, c, token)
            try:
                out = _overview(db, key, saas.company(db, c["id"]), token, s, state)
            except ValueError:
                # Um módulo pode detectar o vencimento antes da última leitura.
                if state["allowed"] and not saas.license_state(
                    db, c["id"], s["generation"]
                )["allowed"]:
                    continue
                raise
        _, fresh = authorize(db, c, token)
        if dict(state, server_time=fresh["server_time"]) == fresh:
            out["license"] = fresh
            return out
    raise Denied("Licença alterada durante a consulta. Atualize a página.", 409)


def _overview(db, key, c, token, s, state):
    from . import ai, pb_sync, clients

    cid = c["id"]
    history = payment.customer_orders(db, key, cid, state, legacy=True)
    orders, checkout_ok = history["orders"], history["checkout_enabled"]
    feed = (
        saas.tenant_feed(db, cid, s["generation"])
        if state["allowed"]
        else dict(posts=[], tickets=[])
    )
    tickets = [
        dict(
            id=t["id"],
            messages=t["messages"],
            title=t["title"],
            status=t["status"],
            body=t["messages"][0]["body"],
            response="\n".join(m["body"] for m in t["messages"][1:]),
        )
        for t in feed["tickets"]
    ]
    server_settings = {}
    servers = (
        [
            server_view(key, r)
            for r in db.execute(
                "SELECT id,name,url,box FROM portal_servers WHERE company_id=?", (cid,)
            )
        ]
        if state["allowed"]
        else []
    )
    if state["allowed"]:
        server_settings = {
            r["id"]: _server_settings_view(db, key, cid, r)
            for r in db.execute("SELECT id,name,url,box FROM portal_servers WHERE company_id=?", (cid,))
        }
    return dict(
        identity_linked=has_identity(db) and bool(db.execute(
            "SELECT 1 FROM portal_pb_links WHERE company_id=?", (cid,)
        ).fetchone()),
        username=s["username"],
        session_expires=s["expires"],
        company=profile.info(db, c),
        provisioning=pb_sync.tenant_status(db, cid) if state["allowed"] else None,
        client_metrics=clients.metrics(db, cid) if state["allowed"] else None,
        license=state,
        orders=orders,
        checkout_enabled=checkout_ok,
        ai=ai.summary(db, cid, s["generation"]) if state["allowed"] else None,
        posts=feed["posts"],
        tickets=tickets,
        servers=sorted(servers, key=lambda r: (server_settings[r["id"]]["display_order"], r["name"].casefold(), r["id"])),
        server_settings=server_settings,
        csrf=mac(key, "portal:" + token),
    )


def change(db, key, c, token, action, d, rid, origin):
    def session_check():
        if not authorize(db, c, token)[1]["allowed"]:
            raise Denied("Licença indisponível.")

    db.execute("BEGIN IMMEDIATE")
    s, state = authorize(db, c, token)
    cid = c["id"]
    if action == "password":
        return profile.change_password(db, cid, d)
    if action == "checkout":
        if not state["renewal_allowed"]:
            raise Denied()
        db.commit()
        return payment.checkout(
            db, key, cid, d["plan_id"], rid, origin, generation=s["generation"]
        )
    if not state["allowed"]:
        raise Denied("Licença indisponível.")
    if action.startswith(("business.", "clients.", "content.")):
        from . import business, clients, content

        db.commit()
        try:
            if action in business.ACTIONS:
                return business.dispatch(
                    db, cid, s["generation"], s["username"], action, d, rid, session_check
                )
            if action in clients.ACTIONS:
                return clients.dispatch(
                    db, key, cid, s["generation"], s["username"], action, d, rid, session_check
                )
            if action in content.ACTIONS:
                if set(d) & {"company_id", "generation"}:
                    raise Denied()
                return content.dispatch(
                    db,
                    key,
                    "tenant/" + cid,
                    action,
                    dict(d, company_id=cid, generation=s["generation"]),
                    rid,
                )
            raise Denied()
        except ValueError as e:
            raise Denied(str(e), 400) from None
    if action == "chat":
        from . import ai

        saas._fields(d, ("provider", "message"))
        db.commit()
        try:
            return ai.chat(
                db, key, cid, s["generation"], d["provider"], d["message"], rid
            )
        except ValueError as e:
            raise Denied(str(e), 400) from None
    fp = mac(key, action + json.dumps(d, sort_keys=True))
    prev = db.execute(
        "SELECT fp,result FROM portal_ops WHERE company_id=? AND rid=?", (cid, rid)
    ).fetchone()
    if prev:
        if prev[0] != fp:
            raise Denied()
        db.commit()
        return json.loads(prev[1])
    if action == "profile":
        out = profile.save(db, cid, d)
    elif action == "ticket":
        out = saas.tenant_ticket(db, cid, s["generation"], d)
    elif action == "server.settings":
        out = save_server_settings(db, key, cid, d)
    elif action == "server.edit":
        out = edit_server(db, key, cid, d)
    elif action == "server":
        saas._fields(d, ("name", "url", "secret"))
        name = saas._s(d["name"], 100)
        url = saas._url(d["url"])
        if not url:
            raise Denied()
        ident = uuid.uuid4().hex
        box = auth.seal(
            key, saas._s(d["secret"], 8192).encode(), "server:" + cid + ":" + ident
        )
        db.execute(
            "INSERT INTO portal_servers VALUES(?,?,?,?,?)", (cid, ident, name, url, box)
        )
        out = {"id": ident}
    else:
        raise Denied()
    db.execute(
        "INSERT INTO portal_ops VALUES(?,?,?,?)", (cid, rid, fp, json.dumps(out))
    )
    auth.audit(db, "empresa/" + cid, "portal." + action, "ok")
    session_check()
    db.commit()
    return out


def _pb_license_decision(path, base, packet):
    """Autorização pontual. A instalação de titular único é fixada dos dois lados."""
    import stat
    from . import pb_sync

    deny = Denied()
    if set(packet) != {"payload", "mac"} or not all(
        type(v) is str and v.isascii() for v in packet.values()
    ):
        raise deny
    pin = Path(path).with_name("gx-license-company")
    with os.fdopen(
        os.open(pin, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK), "rb"
    ) as f:
        info = os.fstat(f.fileno())
        raw = f.read(34)
        if (
            not stat.S_ISREG(info.st_mode)
            or info.st_nlink != 1
            or info.st_uid != os.geteuid()
            or info.st_mode & 0o077
            or not re.fullmatch(rb"[0-9a-f]{32}\n?", raw)
        ):
            raise deny
    company = raw.decode().strip()
    with closing(
        sqlite3.connect(Path(path).resolve().as_uri() + "?mode=ro", uri=True, timeout=1)
    ) as db:
        db.row_factory = sqlite3.Row
        db.execute("BEGIN")
        key = identity_key(db)
        payload = packet["payload"]
        if not hmac.compare_digest(packet["mac"], mac(key, "gx032.check\n" + payload)):
            raise deny
        fields = json.loads(payload)
        if (
            type(fields) is not list
            or len(fields) != 12
            or type(fields[0]) is not int
            or abs(now() - fields[0]) > 5
            or not re.fullmatch("[0-9a-f]{64}", fields[1])
            or fields[2] != company
            or saas.settings(db)["base_domain"] != base
        ):
            raise deny
        link = db.execute(
            "SELECT principal,binding FROM portal_pb_links WHERE company_id=?",
            (company,),
        ).fetchone()
        _, contact, binding = identity_owner(db, company, key)
        if (
            not link
            or not hmac.compare_digest(link["binding"], binding)
            or not hmac.compare_digest(link["principal"], fields[3])
            or not hmac.compare_digest(contact, fields[4])
        ):
            raise deny
        row = db.execute(
            """SELECT c.id,q.revision,q.attempts,c.slug,c.data,c.plan_id,c.generation,
                      c.expires_at,c.trial,c.suspended,u.username
               FROM saas_companies c JOIN portal_users u ON u.company_id=c.id
               JOIN pb_outbox q ON q.company_id=c.id
               WHERE c.id=? AND q.state='synced'""",
            (company,),
        ).fetchone()
        if not row:
            raise deny
        current = pb_sync._payload(row)
        values = json.loads(current)
        expected = fields[:5] + [
            values["revision"],
            digest(current),
            values["generation"],
            values["expires"],
            values["plan"],
            values["trial"],
            values["subject"],
        ]
        if json.dumps(expected, separators=(",", ":")) != payload:
            raise deny
        policy = saas.license_state(db, company, values["generation"])
        if not policy["allowed"] or now() >= values["expires"]:
            raise deny
        return {"receipt": mac(key, "gx032.allow\n" + packet["mac"])}


def _pb_license_decision_v2(path, base, packet):
    """Consulta de licença por identidade vinculada; não autoriza objetos XUI.

    Protocolo independente do perfil de titular único. A origem PocketBase
    continua sendo confiável e deve autenticar o usuário antes de assinar.
    """
    from . import pb_sync

    deny = Denied()
    if type(packet) is not dict or set(packet) != {"payload", "mac"}:
        raise deny
    payload, signature = packet["payload"], packet["mac"]
    if (type(payload) is not str or not payload.isascii() or len(payload) > 1800
            or type(signature) is not str
            or not re.fullmatch("[0-9a-f]{64}", signature)):
        raise deny
    with closing(sqlite3.connect(Path(path).resolve().as_uri() + "?mode=ro",
                                 uri=True, timeout=1)) as db:
        db.row_factory = sqlite3.Row
        db.execute("BEGIN")
        key = identity_key(db)
        if not hmac.compare_digest(signature, mac(key, "gx036.check\n" + payload)):
            raise deny
        try:
            fields = json.loads(payload)
        except ValueError:
            raise deny from None
        if (type(fields) is not list or len(fields) != 12
                or type(fields[0]) is not int or abs(now() - fields[0]) > 5
                or any(type(fields[i]) is not str or not re.fullmatch("[0-9a-f]{64}", fields[i])
                       for i in (1, 3, 4, 6, 11))
                or type(fields[2]) is not str or not re.fullmatch("[0-9a-f]{32}", fields[2])
                or any(type(fields[i]) is not int for i in (5, 7, 8))
                or type(fields[9]) is not str or type(fields[10]) is not bool
                or saas.settings(db)["base_domain"] != base
                or not has_identity(db)):
            raise deny
        company = fields[2]
        # O principal autenticado determina a empresa; o ID declarado não concede acesso.
        link = db.execute(
            "SELECT company_id,binding FROM portal_pb_links WHERE principal=?",
            (fields[3],),
        ).fetchone()
        if not link or link["company_id"] != company:
            raise deny
        _, contact, binding = identity_owner(db, company, key)
        if (not hmac.compare_digest(link["binding"], binding)
                or not hmac.compare_digest(contact, fields[4])):
            raise deny
        row = db.execute(
            """SELECT c.id,q.revision,q.attempts,c.slug,c.data,c.plan_id,c.generation,
                      c.expires_at,c.trial,c.suspended,u.username
               FROM saas_companies c JOIN portal_users u ON u.company_id=c.id
               JOIN pb_outbox q ON q.company_id=c.id
               WHERE c.id=? AND q.state='synced'""", (company,),
        ).fetchone()
        if not row:
            raise deny
        current = pb_sync._payload(row)
        values = json.loads(current)
        expected = fields[:5] + [values["revision"], digest(current), values["generation"],
                                 values["expires"], values["plan"], values["trial"],
                                 values["subject"]]
        if json.dumps(expected, separators=(",", ":")) != payload:
            raise deny
        policy = saas.license_state(db, company, values["generation"])
        if not policy["allowed"] or now() >= values["expires"] or abs(now() - fields[0]) > 5:
            raise deny
        return {"receipt": mac(key, "gx036.allow\n" + signature)}


async def _pb_license_local(req, path, base, version=1):
    # Esta rota não encaminha a requisição ao roteador público.
    try:
        host = req.headers.getlist("host")
        if (
            req.method != "POST"
            or not req.client
            or req.client.host != "127.0.0.1"
            or req.scope.get("query_string")
            or len(host) != 1
            or not re.fullmatch(r"127\.0\.0\.1:[1-9][0-9]{0,4}", host[0])
            or any(
                name
                in (
                    "origin",
                    "referer",
                    "cookie",
                    "authorization",
                    "forwarded",
                    "x-real-ip",
                )
                or name.startswith(("x-forwarded-", "x-gestor-", "sec-fetch-"))
                for name in req.headers
            )
        ):
            raise Denied()
        packet = await web.payload(req, limit=2048)
        decision = _pb_license_decision_v2 if version == 2 else _pb_license_decision
        result = await run_in_threadpool(decision, path, base, packet)
        return web.protect(JSONResponse(result))
    except Exception:
        # Não revelar existência de empresa, credencial, autorização ou licença.
        return web.protect(web.error("Autorização local indisponível.", 403))


def app_for(path, key, origin, root):
    p = web.origin_check(origin)
    base = p.hostname
    secure = p.scheme == "https"
    suffix = (":" + str(p.port)) if p.port else ""
    cookie = "__Host-gestor_panel" if secure else "gestor_panel_local"
    root = Path(root)
    app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)

    @app.middleware("http")
    async def guard(req, call_next):
        if req.scope["path"] == "/internal/gx-license-v1":
            return await _pb_license_local(req, path, base)
        if req.scope["path"] == "/internal/gx-license-v2":
            return await _pb_license_local(req, path, base, version=2)
        try:
            mounted = web.mounted(req)
            host = req.headers.get("host", "")
            if len(req.headers.getlist("host")) != 1 or not host.endswith(suffix):
                raise Denied()
            h = host.removesuffix(suffix)
            with closing(auth.dbopen(path)) as db:
                identify(db, h, base)
                if (h != base and not mounted and os.getenv("GESTOR_PATH_MODE") == "YES"
                        and not saas.settings(db)["prefer_subdomains"]):
                    raise Denied("Painel indisponível.", 404)
            req.state.host = h
            if (
                req.method == "POST"
                and req.url.path != "/api/payment"
                and req.headers.get("origin") != p.scheme + "://" + host
            ):
                raise Denied()
            r = await call_next(req)
        except Denied as e:
            r = web.error(e.msg, e.status)
        except (TypeError, ValueError, KeyError, sqlite3.IntegrityError):
            r = web.error("Confira os dados e a disponibilidade da operação.", 400)
        except Exception:
            r = web.error(
                "Operação não confirmada. Consulte o estado antes de repetir.", 503
            )
        return web.protect(r)

    @app.get("/")
    def index():
        return FileResponse(root / "index.html")

    @app.get("/marca/{version}")
    def mark(version: str, request: Request):
        from fastapi.responses import Response

        with closing(auth.dbopen(path)) as db:
            c = identify(db, request.state.host, base)
            return Response(
                profile.image(db, c, version),
                media_type="image/png",
                headers={"Cross-Origin-Resource-Policy": "same-origin"},
            )

    @app.get("/assets/{file}")
    def asset(file: str):
        if not re.fullmatch(r"[A-Za-z0-9_.-]+\.(js|css|woff2|svg|png|webp)", file):
            raise Denied()
        # O Vite usa nomes com hash. Uma aba antiga pode terminar de carregar a versão anterior.
        current = root.resolve()
        f = current / "assets" / file
        if (
            not f.is_file()
            and current.name == "portal"
            and current.parent.parent.name == "releases"
            and re.fullmatch(
                r"[A-Za-z0-9_-]+-[A-Za-z0-9_-]{8,}[.](js|css|woff2|png|webp)", file
            )
        ):
            for candidate in current.parent.parent.iterdir():
                old = candidate / "portal" / "assets" / file
                if re.fullmatch("[a-f0-9]{64}", candidate.name) and old.is_file():
                    return FileResponse(old)
        if not f.is_file():
            raise Denied("Arquivo indisponível.", 404)
        return FileResponse(f)

    @app.post("/api/{action}")
    async def api(action: str, request: Request):
        d = await web.payload(
            request, limit=2097152 if action in ("content.render", "profile") else 65536
        )
        return await run_in_threadpool(dispatch, action, d, request)

    def dispatch(action, d, req):
        with closing(auth.dbopen(path)) as db:
            c = identify(db, req.state.host, base)
            if action == "payment":
                if (
                    c
                    or len(req.query_params.getlist("data.id")) != 1
                    or any(
                        len(req.headers.getlist(k)) != 1
                        for k in ("x-signature", "x-request-id")
                    )
                ):
                    raise Denied()
                payment.webhook(db, key, dict(req.query_params), dict(req.headers), d)
                return {"ok": True}
            if action == "catalog":
                return catalog(db, key, c, base)
            if action == "address" and not c:
                return address(db, d, _client_ip(req), origin)
            if action == "signup" and not c:
                return signup(db, key, d, _client_ip(req))
            if action == "verify" and not c:
                return verify(db, key, d, origin)
            if action == "accept" and c:
                from . import invites

                try:
                    return invites.accept(db, key, c["id"], d, _client_ip(req))
                except ValueError as e:
                    raise Denied(str(e), 400) from None
            if action == "reset":
                return reset(db, key, c, d, _client_ip(req))
            if action == "reset_confirm":
                return reset_confirm(db, key, c, d)
            if action.startswith("identity."):
                return federate(db, key, c, action, d, req, origin, cookie, secure)
            if action == "login":
                out, t = login(db, c, d, _client_ip(req), origin)
                r = JSONResponse(out)
                if t:
                    r.set_cookie(
                        cookie,
                        t,
                        httponly=True,
                        secure=secure,
                        samesite="strict",
                        max_age=3600,
                    )
                return r
            token = req.cookies.get(cookie, "")
            if action == "me":
                return me(db, key, c, token)
            if action == "access":
                saas._fields(d, ())
                s, state = authorize(db, c, token)
                return dict(
                    opts(state, "allowed", "renewal_allowed", "status", "maintenance",
                         "generation", "expires_at", "server_time"),
                    session_expires=s["expires"],
                )
            if not hmac.compare_digest(
                mac(key, "portal:" + token), req.headers.get("x-csrf", "")
            ):
                raise Denied()
            if action == "orders":
                saas._fields(d, ("page", "status"))
                with saas._snapshot(db):
                    _, state = authorize(db, c, token)
                    history = payment.customer_orders(
                        db, key, c["id"], state, page=d.get("page", 1), status=d.get("status", "")
                    )
                _, fresh = authorize(db, c, token)
                if dict(state, server_time=fresh["server_time"]) != fresh:
                    raise Denied("A licença mudou. Atualize o histórico.", 409)
                return history
            if action == "logout":
                db.execute(
                    "DELETE FROM portal_sessions WHERE token=?", (digest(token),)
                )
                r = JSONResponse({"ok": True})
                r.delete_cookie(cookie, secure=secure, httponly=True, samesite="strict")
                return r
            rid = str(uuid.UUID(req.headers.get("x-request-id", "")))
            out = change(db, key, c, token, action, d, rid, origin)
            if action == "password":
                r = JSONResponse(out)
                r.delete_cookie(cookie, secure=secure, httponly=True, samesite="strict")
                return r
            # Nunca devolver dados de uma operação demorada à sessão revogada.
            # Um efeito já registrado continua sujeito à conciliação pelo mesmo rid.
            _, fresh = authorize(db, c, token)
            if not fresh["renewal_allowed" if action == "checkout" else "allowed"]:
                raise Denied("Acesso alterado. Consulte o estado antes de repetir.")
            return out

    return app
