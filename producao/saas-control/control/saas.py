"""Controle comercial do Gestor. A fronteira HTTP autentica e autoriza o administrador.
Os auxiliares do portal recebem o escopo resolvido no servidor e a mesma conexão da transação.
"""

import contextlib
import hashlib
import hmac
import json
import os
import re
import sqlite3
import time
import unicodedata
import uuid
from datetime import UTC, datetime, timedelta
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

SP = ZoneInfo("America/Sao_Paulo")
PROVIDERS = frozenset(
    (
        "evolution",
        "api_football",
        "telegram",
        "gemini",
        "deepseek",
        "openai",
        "elevenlabs",
        "mercado_pago",
        "mercado_pago_webhook",
        "infinity_pay",
        "xui",
        "smtp",
    )
)
WRITES = frozenset(
    (
        "saas.settings",
        "saas.plan",
        "saas.company",
        "saas.license",
        "saas.integration",
        "saas.post",
        "saas.ticket",
    )
)
ACTIONS = WRITES | {"saas.read"}
DEFAULTS = {
    "trial_hours": 24,
    "base_domain": "",
    "prefer_subdomains": False,
    "reserved_subdomains": "",
    "maintenance": False,
    "message": "",
    "verification_channel": "smtp",
}
RESERVED = {
    "www",
    "admin",
    "painel",
    "criarpainel",
    "cadastro",
    "api",
    "app",
    "site",
    "suporte",
    "root",
    "mail",
    "ftp",
    "superadmin",
    "localhost",
}
LABEL = re.compile(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?")
SCHEMA = """
CREATE TABLE IF NOT EXISTS saas_schema(version INTEGER PRIMARY KEY);
INSERT OR IGNORE INTO saas_schema VALUES(1);
CREATE TABLE IF NOT EXISTS saas_settings(id INTEGER PRIMARY KEY CHECK(id=1),data TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS saas_plans(id TEXT PRIMARY KEY,data TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS saas_companies(
 id TEXT PRIMARY KEY,slug TEXT NOT NULL UNIQUE,custom_domain TEXT UNIQUE,
 plan_id TEXT NOT NULL REFERENCES saas_plans(id),email TEXT NOT NULL,data TEXT NOT NULL,
 trial INTEGER NOT NULL CHECK(trial IN(0,1)),suspended INTEGER NOT NULL CHECK(suspended IN(0,1)),
 expires_at INTEGER NOT NULL,generation INTEGER NOT NULL,created_at INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS saas_integrations(
 company_id TEXT NOT NULL,provider TEXT NOT NULL,enabled INTEGER NOT NULL CHECK(enabled IN(0,1)),
 config TEXT NOT NULL,box BLOB NOT NULL,PRIMARY KEY(company_id,provider));
CREATE TABLE IF NOT EXISTS saas_posts(id TEXT PRIMARY KEY,company_id TEXT NOT NULL,kind TEXT NOT NULL,
 title TEXT NOT NULL,body TEXT NOT NULL,active INTEGER NOT NULL CHECK(active IN(0,1)),at INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS saas_tickets(id TEXT PRIMARY KEY,company_id TEXT NOT NULL REFERENCES saas_companies(id),
 title TEXT NOT NULL,status TEXT NOT NULL CHECK(status IN('open','closed')),at INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS saas_messages(seq INTEGER PRIMARY KEY,id TEXT NOT NULL REFERENCES saas_tickets(id),
 actor TEXT NOT NULL,body TEXT NOT NULL,at INTEGER NOT NULL);
CREATE INDEX IF NOT EXISTS saas_message_ticket ON saas_messages(id,seq);
CREATE TABLE IF NOT EXISTS saas_events(seq INTEGER PRIMARY KEY,actor TEXT NOT NULL,action TEXT NOT NULL,
 id TEXT NOT NULL,at INTEGER NOT NULL,reason TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS saas_requests(request_id TEXT PRIMARY KEY,digest TEXT NOT NULL,result TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS saas_fulfilled(order_id TEXT PRIMARY KEY,company_id TEXT NOT NULL,plan_id TEXT NOT NULL,
 days INTEGER NOT NULL,at INTEGER NOT NULL,expires_at INTEGER NOT NULL);
"""


def _now():
    return int(time.time())


def _uid():
    return uuid.uuid4().hex


def _json(value):
    return json.dumps(
        value,
        sort_keys=True,
        ensure_ascii=False,
        allow_nan=False,
        separators=(",", ":"),
    )


def _require(condition, message="Dados inválidos."):
    if not condition:
        raise ValueError(message)


def _rows(db, sql, params=()):
    cur = db.cursor()
    cur.row_factory = sqlite3.Row
    return cur.execute(sql, params)


def _one(db, sql, params=()):
    row = _rows(db, sql, params).fetchone()
    _require(row is not None, "Registro não encontrado.")
    return dict(row)


def init(db):
    _require(not db.in_transaction, "Inicialize fora da transação.")
    db.execute("PRAGMA foreign_keys=ON")
    try:
        db.executescript("BEGIN IMMEDIATE;\n" + SCHEMA)
        _require(
            db.execute("SELECT MAX(version) FROM saas_schema").fetchone()[0] == 1,
            "Versão administrativa incompatível.",
        )
        db.execute(
            "INSERT OR IGNORE INTO saas_settings VALUES(1,?)", (_json(DEFAULTS),)
        )
        db.commit()
    except BaseException:
        db.rollback()
        raise


@contextlib.contextmanager
def _snapshot(db):
    own = not db.in_transaction
    if own:
        db.execute("BEGIN")
    try:
        yield
    finally:
        if own:
            db.rollback()


def _fields(data, allowed):
    _require(
        isinstance(data, dict) and set(data) <= set(allowed), "Campos inesperados."
    )


def _s(value, limit=160, required=True, multiline=False):
    _require(type(value) is str and len(value) <= limit)
    _require(
        not any(
            unicodedata.category(c) in ("Cc", "Cs")
            and not (multiline and c in "\r\n\t")
            for c in value
        )
    )
    result = value.strip()
    _require(not required or result, "Preencha os campos obrigatórios.")
    return result


def _i(value, low, high):
    _require(
        type(value) is int and low <= value <= high,
        "Número fora do intervalo permitido.",
    )
    return value


def _bool(value):
    _require(type(value) is bool, "Informe ligado ou desligado.")
    return value


def _choice(value, options):
    _require(type(value) is str and value in options, "Opção inválida.")
    return value


def _host(value, optional=False):
    host = _s(value, 253, not optional).lower()
    if host:
        parts = host.split(".")
        _require(
            len(parts) >= 2
            and parts[-1].isalpha()
            and len(parts[-1]) >= 2
            and all(LABEL.fullmatch(p) for p in parts),
            "Domínio inválido.",
        )
    return host


def _email(value):
    email = _s(value, 254)
    local, sep, host = email.partition("@")
    _require(
        sep
        and re.fullmatch(r"[A-Za-z0-9.!#$%&'*+/=?^_{}|`{|}~-]{1,64}", local)
        and not local.startswith(".")
        and not local.endswith(".")
        and ".." not in local,
        "E-mail inválido.",
    )
    return local + "@" + _host(host)


def _url(value):
    url = _s(value, 1024, False)
    if url:
        try:
            parsed = urlsplit(url)
            _require(
                parsed.scheme == "https"
                and parsed.username is None
                and parsed.hostname
                and not any(c in url for c in "\\?#")
                and not any(c.isspace() for c in url)
                and (parsed.port is None or parsed.port > 0)
            )
            _host(parsed.hostname)
        except ValueError:
            raise ValueError(
                "Use HTTPS e domínio válido, sem credenciais, consulta ou fragmento."
            ) from None
    return url


def _end(ts):
    return int(
        datetime.fromtimestamp(ts, SP)
        .replace(hour=23, minute=59, second=59)
        .timestamp()
    )


def _event(db, actor, action, ident, reason=""):
    db.execute(
        "INSERT INTO saas_events(actor,action,id,at,reason) VALUES(?,?,?,?,?)",
        (_s(actor, 254), action, ident, _now(), _s(reason, 400, False, True)),
    )


def settings(db):
    return {
        **DEFAULTS,
        **json.loads(_one(db, "SELECT data FROM saas_settings WHERE id=1")["data"]),
    }


def _domains(db, base):
    hosts = set()
    for slug, custom in db.execute("SELECT slug,custom_domain FROM saas_companies"):
        if base:
            generated = _host(slug + "." + base)
            _require(generated not in hosts, "Conflito de domínio.")
            hosts.add(generated)
        if custom:
            _require(
                custom not in hosts
                and not (base and (custom == base or custom.endswith("." + base))),
                "Domínio reservado ou já atribuído.",
            )
            hosts.add(custom)


def _save_settings(db, d):
    _fields(d, DEFAULTS)
    v = {**settings(db), **d}
    v["trial_hours"] = _i(v["trial_hours"], 1, 720)
    v["maintenance"] = _bool(v["maintenance"])
    v["prefer_subdomains"] = _bool(v["prefer_subdomains"])
    reserved = set(_s(v["reserved_subdomains"], 4096, False, True).lower().replace(",", " ").split())
    _require(all(3 <= len(label) <= 30 and LABEL.fullmatch(label) for label in reserved),
             "Informe apenas identificadores de 3 a 30 caracteres para reserva.")
    _require(not any(row[0] in reserved for row in db.execute("SELECT slug FROM saas_companies")),
             "A lista de reservas inclui um endereço atribuído a uma empresa.")
    v["reserved_subdomains"] = "\n".join(sorted(reserved))
    v["message"] = _s(v["message"], 1000, False, True)
    v["base_domain"] = (
        "localhost"
        if v["base_domain"] == "localhost"
        else _host(v["base_domain"], True)
    )
    _choice(v["verification_channel"], ("smtp", "whatsapp", "telegram"))
    if v["prefer_subdomains"]:
        if os.getenv("GESTOR_PATH_MODE") == "YES":
            _require(urlsplit(os.getenv("GESTOR_PORTAL_ORIGIN", "")).hostname == v["base_domain"],
                     "Use o domínio base configurado para este portal.")
        _require(v["base_domain"] and len(v["base_domain"]) <= 222,
                 "Configure o domínio base com espaço para um identificador de até 30 caracteres.")
        _require(not db.execute("SELECT 1 FROM saas_companies WHERE slug LIKE 'xn--%'").fetchone(),
                 "Confira as empresas com identificadores incompatíveis com o domínio público.")
    _domains(db, v["base_domain"])
    db.execute("UPDATE saas_settings SET data=? WHERE id=1", (_json(v),))
    return "global"


def _plan_record(row):
    v = json.loads(row["data"])
    discount = v["discount_percent"] if v["discount_active"] else 0
    return dict(
        v, id=row["id"], final_cents=(v["amount_cents"] * (100 - discount) + 50) // 100
    )


def plan(db, id):
    return _plan_record(_one(db, "SELECT * FROM saas_plans WHERE id=?", (_s(id),)))


def _save_plan(db, d):
    _fields(
        d,
        (
            "id",
            "name",
            "description",
            "amount_cents",
            "duration_days",
            "active",
            "discount_percent",
            "discount_active",
            "ai_limit",
            "client_limit",
            "features",
        ),
    )
    ident = _s(d.get("id", ""), required=False)
    old = plan(db, ident) if ident else {}
    v = {**old, **d}
    features = v.get("features", [])
    _require(type(features) is list and len(features) <= 128)
    clean = {
        "name": _s(v.get("name"), 120),
        "description": _s(v.get("description", ""), 2000, False, True),
        "amount_cents": _i(v.get("amount_cents"), 100, 999_999_999_999),
        "duration_days": _i(v.get("duration_days"), 1, 3660),
        "active": _bool(v.get("active", True)),
        "discount_percent": _i(v.get("discount_percent", 0), 0, 50),
        "discount_active": _bool(v.get("discount_active", False)),
        "features": list(dict.fromkeys(_s(item, 64) for item in features)),
    }
    for field in ("ai_limit", "client_limit"):
        clean[field] = None if v.get(field) is None else _i(v[field], 0, 2_147_483_647)
    ident = ident or _uid()
    db.execute(
        "INSERT INTO saas_plans VALUES(?,?) ON CONFLICT(id) DO UPDATE SET data=excluded.data",
        (ident, _json(clean)),
    )
    return ident


def _company_record(row, base, now):
    v = dict(row)
    v.update(json.loads(v.pop("data")))
    v["trial"] = bool(v["trial"])
    v["suspended"] = bool(v["suspended"])
    v["status"] = (
        "suspended"
        if v["suspended"]
        else "expired"
        if v["expires_at"] <= now
        else "trial"
        if v["trial"]
        else "active"
    )
    v["hostname"] = v["slug"] + "." + base if base else ""
    v["custom_domain"] = v["custom_domain"] or ""
    v["domain_verified"] = False
    return v


def company(db, id):
    with _snapshot(db):
        return _company_record(
            _one(db, "SELECT * FROM saas_companies WHERE id=?", (_s(id),)),
            settings(db)["base_domain"],
            _now(),
        )


def valid_slug(slug, cfg):
    base = cfg["base_domain"]
    return bool(
        3 <= len(slug) <= 30 and LABEL.fullmatch(slug)
        and not slug.startswith("xn--")
        and slug not in RESERVED and slug not in cfg["reserved_subdomains"].split()
        and (not base or len(base) + len(slug) + 1 <= 253)
    )


def free_slug(db, slug, cfg):
    return valid_slug(slug, cfg) and not db.execute(
        "SELECT 1 FROM saas_companies WHERE slug=?", (slug,)
    ).fetchone()


def suggest_slug(db, name, cfg):
    """A atribuição definitiva ocorre na transação de cadastro."""
    plain = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode().lower()
    stem = re.sub("[^a-z0-9]+", "-", plain).strip("-") or "empresa"
    if len(stem) < 3:
        stem += "-empresa"
    limit = min(30, 252 - len(cfg["base_domain"]))
    _require(limit >= 3, "Domínio base muito extenso.")
    for n in range(1, 65):
        suffix = "" if n == 1 else "-" + str(n)
        slug = stem[:limit-len(suffix)].rstrip("-") + suffix
        if free_slug(db, slug, cfg):
            return slug
    for _ in range(4):
        slug = stem[:max(0, limit-11)].rstrip("-") + "-" + _uid()[:10]
        if free_slug(db, slug, cfg):
            return slug
    raise ValueError("Escolha outro identificador para a empresa.")


def _save_company(db, d):
    _fields(
        d,
        (
            "id",
            "name",
            "email",
            "slug",
            "plan_id",
            "trial",
            "custom_domain",
            "brand",
            "logo_url",
            "color",
        ),
    )
    ident = _s(d.get("id", ""), required=False)
    old = company(db, ident) if ident else {}
    _require(not ident or "trial" not in d, "Altere o prazo pela licença.")
    v = {**old, **d}
    cfg = settings(db)
    p = plan(db, v.get("plan_id"))
    _require(p["active"] or p["id"] == old.get("plan_id"), "Plano indisponível.")
    name, email = _s(v.get("name"), 120), _email(v.get("email"))
    slug = _s(v.get("slug", ""), 30, False).lower() or old.get("slug") or suggest_slug(db, name, cfg)
    _require(
        slug == old.get("slug") or valid_slug(slug, cfg),
        "Subdomínio inválido ou reservado.",
    )
    custom = _host(v.get("custom_domain", ""), True) or None
    color = _s(v.get("color", "#047857"), 7)
    _require(re.fullmatch("#[a-fA-F0-9]{6}", color), "Cor inválida.")
    data = _json(
        {
            "name": name,
            "brand": _s(v.get("brand", ""), 120, False),
            "color": color,
            "logo_url": _url(v.get("logo_url", "")),
        }
    )
    if ident:
        if slug != old["slug"] and _table(db, "portal_users"):
            _require(
                not db.execute(
                    "SELECT 1 FROM portal_users WHERE company_id=?", (ident,)
                ).fetchone(),
                "O subdomínio está vinculado a um titular do portal.",
            )
        db.execute(
            """UPDATE saas_companies SET slug=?,custom_domain=?,plan_id=?,email=?,data=?,
                   generation=generation+1 WHERE id=?""",
            (slug, custom, p["id"], email, data, ident),
        )
    else:
        ident, now = _uid(), _now()
        trial = _bool(v.get("trial", True))
        expiry = (
            now + cfg["trial_hours"] * 3600
            if trial
            else _end(now + p["duration_days"] * 86400)
        )
        db.execute(
            "INSERT INTO saas_companies VALUES(?,?,?,?,?,?,?,0,?,1,?)",
            (ident, slug, custom, p["id"], email, data, trial, expiry, now),
        )
    _domains(db, cfg["base_domain"])
    return ident


def register_trial(db, data, actor="signup"):
    """Chamar após verificação do canal e dentro da transação do cadastro público."""
    _require(db.in_transaction, "Cadastro exige transação.")
    _fields(data, ("name", "email", "slug", "plan_id"))
    try:
        ident = _save_company(db, dict(data, trial=True))
    except sqlite3.IntegrityError:
        raise ValueError("Cadastro já existente ou indisponível.") from None
    _event(db, actor, "signup", ident)
    return company(db, ident)


def license_state(db, company_id, generation=None):
    """A geração deve vir da sessão autenticada. Sem geração, consulta o estado para nova sessão."""
    with _snapshot(db):
        cfg = settings(db)
        at = _now()
        c = _company_record(
            _one(db, "SELECT * FROM saas_companies WHERE id=?", (_s(company_id),)),
            cfg["base_domain"],
            at,
        )
        p = plan(db, c["plan_id"])
        # Renovar é permitido após o vencimento, mantendo a suspensão manual.
        renewal = (
            c["status"] in ("active", "trial", "expired")
            and not cfg["maintenance"]
            and (
                generation is None
                or (type(generation) is int and generation == c["generation"])
            )
        )
        return {
            "allowed": renewal and c["status"] in ("active", "trial"),
            "renewal_allowed": renewal,
            "maintenance": cfg["maintenance"],
            "server_time": at,
            "status": c["status"],
            "generation": c["generation"],
            "expires_at": c["expires_at"],
            "features": p["features"],
            "ai_limit": p["ai_limit"],
            "client_limit": p["client_limit"],
        }


def _license(db, d):
    op = _choice(d.get("op"), ("activate", "suspend", "renew", "expire", "revoke"))
    _fields(
        d,
        ["id", "op", "reason"]
        + {"renew": ["days"], "expire": ["expires_at"]}.get(op, []),
    )
    c, now = company(db, d.get("id")), _now()
    expiry, trial, suspended = c["expires_at"], c["trial"], c["suspended"]
    if op == "suspend":
        suspended = True
    elif op == "activate":
        _require(expiry > now, "Licença vencida. Renove antes de ativar.")
        suspended = False
    elif op == "renew":
        days = _i(d.get("days", 30), 1, 3660)
        expiry = _end(max(now, expiry) + days * 86400)
        trial, suspended = False, False
    elif op == "expire":
        expiry = _i(d.get("expires_at"), now + 1, 4_102_444_799)
        if not trial:
            expiry = _end(expiry)
    db.execute(
        "UPDATE saas_companies SET suspended=?,trial=?,expires_at=?,generation=generation+1 WHERE id=?",
        (suspended, trial, expiry, c["id"]),
    )
    return c["id"]


def apply_payment(db, company_id, plan_id, days, order_id):
    """Somente após conferência do pagamento e do snapshot pelo portal. Nunca remove bloqueio manual."""
    _require(db.in_transaction, "Quitação exige transação.")
    c, p = company(db, company_id), plan(db, plan_id)
    days, oid = _i(days, 1, 3660), _s(order_id, 160)
    previous = db.execute(
        "SELECT company_id,plan_id,days FROM saas_fulfilled WHERE order_id=?", (oid,)
    ).fetchone()
    if previous:
        _require(
            tuple(previous) == (company_id, plan_id, days),
            "Pedido já conciliado com dados divergentes.",
        )
        return c
    now = _now()
    expiry = _end(max(now, c["expires_at"]) + days * 86400)
    db.execute(
        "INSERT INTO saas_fulfilled VALUES(?,?,?,?,?,?)",
        (oid, company_id, plan_id, days, now, expiry),
    )
    db.execute(
        "UPDATE saas_companies SET trial=0,plan_id=?,expires_at=?,generation=generation+1 WHERE id=?",
        (p["id"], expiry, company_id),
    )
    _event(db, "portal", "subscription_paid", company_id)
    return company(db, company_id)


def _key(key):
    _require(
        type(key) is bytes and len(key) == 32, "Chave administrativa indisponível."
    )
    return key


def _aad(scope, provider, config):
    return _json(["gestor/saas/integration/v1", scope, provider, config]).encode()


def _decrypt(key, row):
    box = row["box"]
    try:
        return (
            AESGCM(_key(key))
            .decrypt(
                box[:12],
                box[12:],
                _aad(row["company_id"], row["provider"], row["config"]),
            )
            .decode()
        )
    except (InvalidTag, ValueError):
        raise ValueError("Não foi possível abrir a credencial deste escopo.") from None


def _scope(db, d, global_allowed=True):
    ident = _s(d.get("company_id"), required=not global_allowed)
    if ident:
        company(db, ident)
    return ident


def _config(provider, values):
    _fields(
        values,
        (
            "url",
            "model",
            "version",
            "timezone",
            "season",
            "leagues",
            "times",
            "voice",
            "instance",
            "limit",
            "merchant",
            "host",
            "port",
            "user",
            "sender",
        ),
    )
    v = {k: _s(value, 1024, False) for k, value in values.items() if value != ""}
    if "url" in v:
        v["url"] = _url(v["url"])
    if "host" in v:
        v["host"] = _host(v["host"])
    if "port" in v:
        _require(
            v["port"].isdigit()
            and len(v["port"]) <= 5
            and 1 <= int(v["port"]) <= 65535,
            "Porta inválida.",
        )
    if "sender" in v:
        v["sender"] = _email(v["sender"])
    if "timezone" in v:
        try:
            ZoneInfo(v["timezone"])
        except (KeyError, ValueError):
            raise ValueError("Fuso horário inválido.") from None
    if provider == "smtp":
        _require(
            all(v.get(k) for k in ("host", "port", "user", "sender")),
            "Informe servidor, porta, usuário e remetente.",
        )
    return v


def _save_integration(db, key, d):
    _fields(d, ("company_id", "provider", "config", "secret", "enabled"))
    scope, provider = _scope(db, d), _choice(d.get("provider"), PROVIDERS)
    old = _rows(
        db,
        "SELECT * FROM saas_integrations WHERE company_id=? AND provider=?",
        (scope, provider),
    ).fetchone()
    config = _json(
        _config(provider, d.get("config", json.loads(old["config"]) if old else {}))
    )
    secret = d.get("secret", "")
    if secret == "" and old:
        secret = _decrypt(key, old)
    _require(
        type(secret) is str
        and 1 <= len(secret) <= 8192
        and secret.strip()
        and not any(unicodedata.category(c) in ("Cc", "Cs") for c in secret),
        "Informe uma credencial válida.",
    )
    _require(
        all(secret != item for item in json.loads(config).values()),
        "Mantenha a credencial somente no campo protegido.",
    )
    nonce = os.urandom(12)
    box = nonce + AESGCM(_key(key)).encrypt(
        nonce, secret.encode(), _aad(scope, provider, config)
    )
    db.execute(
        """INSERT INTO saas_integrations VALUES(?,?,?,?,?)
                  ON CONFLICT(company_id,provider) DO UPDATE SET enabled=excluded.enabled,
                  config=excluded.config,box=excluded.box""",
        (scope, provider, _bool(d.get("enabled")), config, box),
    )
    return (scope or "global") + "/" + provider


def get_integration(db, key, company_id, provider):
    """Somente backend. O escopo vazio é global explícito. Nunca há herança de credenciais."""
    _s(company_id, required=False)
    _choice(provider, PROVIDERS)
    with _snapshot(db):
        if company_id:
            _require(license_state(db, company_id)["allowed"], "Licença indisponível.")
        row = _one(
            db,
            "SELECT * FROM saas_integrations WHERE company_id=? AND provider=? AND enabled=1",
            (company_id, provider),
        )
        return {"config": json.loads(row["config"]), "secret": _decrypt(key, row)}


def _post(db, d):
    _fields(d, ("id", "company_id", "kind", "title", "body", "active"))
    ident = _s(d.get("id", ""), required=False)
    old = _one(db, "SELECT * FROM saas_posts WHERE id=?", (ident,)) if ident else {}
    v = {**old, **d}
    scope = _scope(db, v)
    _require(
        not old or old["company_id"] == scope, "Crie outra publicação para esse escopo."
    )
    ident = ident or _uid()
    db.execute(
        """INSERT INTO saas_posts VALUES(?,?,?,?,?,?,?) ON CONFLICT(id) DO UPDATE SET
                  kind=excluded.kind,title=excluded.title,body=excluded.body,active=excluded.active,at=excluded.at""",
        (
            ident,
            scope,
            _choice(v.get("kind"), ("notice", "news")),
            _s(v.get("title"), 180),
            _s(v.get("body"), 8000, True, True),
            _bool(d.get("active", bool(old.get("active", True)))),
            _now(),
        ),
    )
    return ident


def _ticket(db, d, actor):
    ident = _s(d.get("id", ""), required=False)
    now = _now()
    if ident:
        _fields(d, ("id", "body", "status"))
        old = _one(db, "SELECT * FROM saas_tickets WHERE id=?", (ident,))
        status = _choice(d.get("status", old["status"]), ("open", "closed"))
        body = _s(d.get("body", ""), 8000, False, True)
        _require(
            body or status != old["status"],
            "Informe uma mensagem ou altere a situação.",
        )
        db.execute(
            "UPDATE saas_tickets SET status=?,at=? WHERE id=?", (status, now, ident)
        )
    else:
        _fields(d, ("id", "company_id", "title", "body"))
        ident = _uid()
        body = _s(d.get("body"), 8000, True, True)
        db.execute(
            "INSERT INTO saas_tickets VALUES(?,?,?,'open',?)",
            (ident, _scope(db, d, False), _s(d.get("title"), 180), now),
        )
    if body:
        db.execute(
            "INSERT INTO saas_messages(id,actor,body,at) VALUES(?,?,?,?)",
            (ident, actor, body, now),
        )
    return ident


def _conversations(db, scope=None):
    args = () if scope is None else (scope,)
    where = "" if scope is None else " WHERE t.company_id=?"
    tickets = {
        r["id"]: dict(r, messages=[])
        for r in _rows(
            db,
            "SELECT t.* FROM saas_tickets t"
            + where
            + " ORDER BY t.at DESC,t.rowid DESC",
            args,
        )
    }
    for row in _rows(
        db,
        "SELECT m.id,m.body,m.at,m.actor FROM saas_messages m JOIN saas_tickets t ON t.id=m.id"
        + where
        + " ORDER BY m.seq",
        args,
    ):
        tickets[row["id"]]["messages"].append(
            {
                "body": row["body"],
                "at": row["at"],
                "author": "empresa"
                if row["actor"].startswith("tenant/")
                else "suporte",
            }
        )
    return list(tickets.values())


def tenant_feed(db, company_id, generation):
    """O portal deve resolver empresa e geração no servidor após autenticar a sessão."""
    with _snapshot(db):
        _require(
            type(generation) is int
            and license_state(db, company_id, generation)["allowed"],
            "Acesso indisponível.",
        )
        posts = [
            dict(r)
            for r in _rows(
                db,
                "SELECT id,kind,title,body,at FROM saas_posts WHERE active=1 AND company_id IN ('',?) ORDER BY at DESC",
                (company_id,),
            )
        ]
        return {"posts": posts, "tickets": _conversations(db, company_id)}


def tenant_ticket(db, company_id, generation, data):
    """Operação dentro da transação idempotente do portal. Nunca aceita escopo do formulário."""
    _require(
        db.in_transaction
        and type(generation) is int
        and license_state(db, company_id, generation)["allowed"],
        "Acesso indisponível.",
    )
    _fields(data, ("id", "title", "body"))
    actor = "tenant/" + company_id
    if data.get("id"):
        _one(
            db,
            "SELECT id FROM saas_tickets WHERE company_id=? AND id=?",
            (company_id, _s(data["id"])),
        )
        ident = _ticket(
            db,
            {
                "id": data["id"],
                "status": "open",
                "body": _s(data.get("body"), 8000, True, True),
            },
            actor,
        )
    else:
        ident = _ticket(db, dict(data, company_id=company_id), actor)
    _event(db, actor, "tenant.ticket", ident)
    return {"id": ident}


def _table(db, name):
    return bool(
        db.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (name,)
        ).fetchone()
    )


def _order_boundary(day, *, following=False):
    if day == "":
        return None
    message = "Informe uma data válida no formato AAAA-MM-DD."
    _require(
        type(day) is str and re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", day), message
    )
    try:
        midnight = datetime.fromisoformat(day).replace(tzinfo=SP)
        if following and day == "9999-12-31":
            # O dia seguinte ultrapassa o calendário de datetime.
            return int(midnight.replace(hour=23, minute=59, second=59).timestamp()) + 1
        # Avança pelo calendário local, inclusive em dias de mudança do horário de verão.
        return int((midnight + timedelta(days=int(following))).timestamp())
    except (ValueError, OverflowError, OSError):
        raise ValueError(message) from None


def _order_report(db, data):
    """A visão individual e os totais usam os mesmos limites de data e de empresa."""
    report = _choice(data.get("report"), ("orders", "order_list", "order_queue"))
    queue = report == "order_queue"
    detail = report != "orders"
    common = ("report", "company_id", "mode", "status", "start", "end", "page", "limit")
    fields = common + (("search", "date_field") if detail else ())
    _fields(data, fields + (("direction",) if queue else ()))
    direction = _choice(data.get("direction", "desc"), ("asc", "desc"))
    column = _choice(data.get("date_field", "created_at"), ("created_at", "paid_at"))
    search = _s(data.get("search", ""), 160, required=False)
    modes = ("live", "sandbox", "unknown")
    mode = _choice(data.get("mode", ""), ("", *modes))
    outstanding = ("creating", "uncertain", "pending", "review")
    statuses = ("", *outstanding, "paid")
    status = _choice(
        data.get("status", ""), statuses + (("outstanding",) if queue else ())
    )
    company_id = data.get("company_id", "")
    _require(_s(company_id, required=False) == company_id)
    start = _order_boundary(data.get("start", ""))
    end = _order_boundary(data.get("end", ""), following=True)
    if start is not None and end is not None:
        _require(start < end, "O início precisa ser anterior ou igual ao fim.")
    page = _i(data.get("page", 1), 1, 2_147_483_647)
    limit = _i(data.get("limit", 25), 1, 100)
    result = {
        "available": _table(db, "portal_orders"),
        "page": page,
        "limit": limit,
        "total_groups": 0,
        "companies": 0,
        "count": 0,
        "paid": 0,
        "totals": {m: {"count": 0, "paid": 0, "cents": 0} for m in modes},
        "rows": [],
    }
    if detail:
        result = dict(
            available=result["available"], page=page, limit=limit, count=0, rows=[]
        )
        if queue:
            result.update(groups=[], companies=0)
    if not result["available"]:
        return result

    filters, args = [], []
    if column == "paid_at":
        filters.append("paid_at IS NOT NULL")
    if search:
        filters.append(
            "(instr(lower(id),lower(?))>0 OR instr(lower(plan_name),lower(?))>0)"
        )
        args.extend([search, search])
    if mode == "unknown":
        filters.append("mode NOT IN ('live','sandbox')")
    elif mode:
        filters.append("mode=?")
        args.append(mode)
    if status == "outstanding":
        filters.append("status IN (?,?,?,?)")
        args.extend(outstanding)
        status = ""
    for clause, value in (
        ("company_id=?", company_id or None),
        ("status=?", status or None),
        (column + ">=?", start),
        (column + "<?", end),
    ):
        if value is not None:
            filters.append(clause)
            args.append(value)
    where = " AND ".join(filters) or "1"
    if detail:
        # A seleção, o resumo e a página leem o mesmo snapshot em dispatch.
        # Coluna e direção são limitadas às listas fixas acima.
        if queue:
            result["companies"] = db.execute(
                "SELECT COUNT(DISTINCT company_id) FROM portal_orders WHERE " + where,
                args,
            ).fetchone()[0]
            try:
                for environment, state, count, cents in db.execute(
                    f"""SELECT CASE WHEN mode IN ('live','sandbox') THEN mode ELSE 'unknown' END,
                               status, COUNT(*), SUM(amount_cents)
                          FROM portal_orders WHERE {where}
                         GROUP BY 1,2 ORDER BY 1,2""",
                    args,
                ):
                    _require(
                        type(cents) is int and 0 < cents < 2**52,
                        "Valor fora do intervalo exato deste relatório.",
                    )
                    result["groups"].append(
                        dict(
                            mode=environment,
                            status=_choice(state, (*outstanding, "paid")),
                            count=count,
                            cents=cents,
                        )
                    )
                    result["count"] += count
            except OverflowError:
                raise ValueError(
                    "Valor fora do intervalo exato deste relatório."
                ) from None
            except sqlite3.OperationalError as exc:
                if "integer overflow" in str(exc):
                    raise ValueError(
                        "Valor fora do intervalo exato deste relatório."
                    ) from None
                raise
        else:
            result["count"] = db.execute(
                "SELECT COUNT(*) FROM portal_orders WHERE " + where, args
            ).fetchone()[0]
        for r in _rows(
            db,
            f"""SELECT id,company_id,plan_name,amount_cents,days,status,
                    CASE WHEN mode IN ('live','sandbox') THEN mode ELSE 'unknown' END AS mode,
                    created_at,paid_at FROM portal_orders WHERE {where}
                    ORDER BY {column} {direction},id {direction} LIMIT ? OFFSET ?""",
            (*args, limit, (page - 1) * limit),
        ):
            item = dict(r)
            _require(
                type(item["amount_cents"]) is int and 0 < item["amount_cents"] < 2**52
            )
            for field in ("created_at", "paid_at"):
                if item[field] is not None:
                    try:
                        item[field] = datetime.fromtimestamp(
                            item[field], UTC
                        ).isoformat()
                    except (ValueError, OverflowError, OSError):
                        raise ValueError("Data do pedido fora do intervalo.") from None
            result["rows"].append(item)
        return result
    sql = f"""
        WITH grouped AS (
            SELECT company_id,
                   CASE WHEN mode IN ('live','sandbox') THEN mode ELSE 'unknown' END AS environment,
                   COUNT(*) AS n,
                   SUM(CASE WHEN status='paid' THEN 1 ELSE 0 END) AS paid,
                   SUM(CASE WHEN status='paid' THEN amount_cents ELSE 0 END) AS cents,
                   MAX(created_at) AS latest
              FROM portal_orders WHERE {where}
             GROUP BY company_id,environment
        ), selected AS (
            SELECT * FROM grouped ORDER BY latest DESC,company_id,environment LIMIT ? OFFSET ?
        )
        SELECT 0 AS detail,NULL AS company_id,environment,
               SUM(n) AS n,SUM(paid) AS paid,SUM(cents) AS cents,NULL AS latest,
               COUNT(*) AS groups_count,
               (SELECT COUNT(DISTINCT company_id) FROM grouped) AS companies
          FROM grouped GROUP BY environment
        UNION ALL
        SELECT 1,company_id,environment,n,paid,cents,latest,NULL,NULL FROM selected
        ORDER BY detail,latest DESC,company_id,environment
    """
    try:
        for r in _rows(db, sql, (*args, limit, (page - 1) * limit)):
            # Mantém precisão de centavos também na conversão para reais no navegador.
            _require(
                type(r["cents"]) is int and 0 <= r["cents"] < 2**52,
                "Valor fora do intervalo exato deste relatório.",
            )
            counts = {"count": r["n"], "paid": r["paid"], "cents": r["cents"]}
            if r["detail"]:
                _require(_s(r["company_id"]) == r["company_id"])
                result["rows"].append(
                    dict(
                        counts,
                        company=r["company_id"],
                        mode=r["environment"],
                        latest=datetime.fromtimestamp(r["latest"], UTC).isoformat(),
                    )
                )
            else:
                result["totals"][r["environment"]] = counts
                result["count"] += r["n"]
                result["paid"] += r["paid"]
                result["total_groups"] += r["groups_count"]
                result["companies"] = r["companies"]
    except (OverflowError, OSError):
        raise ValueError("Data de criação fora do intervalo deste relatório.") from None
    return result


def _report_month(value):
    _require(
        type(value) is str and re.fullmatch(r"(?!0000)[0-9]{4}-(0[1-9]|1[0-2])", value),
        "Informe um mês válido no formato AAAA-MM.",
    )
    return value


def _ai_history(db, data):
    """Reservas do chat por mês de cota, sem inferir tokens, ambiente ou custo."""
    from . import ai

    _fields(
        data,
        (
            "report",
            "company_id",
            "provider",
            "status",
            "coverage",
            "start",
            "end",
            "page",
            "limit",
        ),
    )
    providers = tuple(sorted(ai.ORIGINS))
    provider = _choice(data.get("provider", ""), ("", *providers, "unknown"))
    statuses = ("reserved", "answered", "uncertain")
    status = _choice(data.get("status", ""), ("", *statuses))
    coverage = _choice(data.get("coverage", ""), ("", "reported", "missing"))
    company_id = data.get("company_id", "")
    _require(_s(company_id, required=False) == company_id)
    start, end = data.get("start", ""), data.get("end", "")
    for value in (start, end):
        if value != "":
            _report_month(value)
    _require(
        not end or start <= end, "O mês inicial deve ser anterior ou igual ao final."
    )
    page = _i(data.get("page", 1), 1, 2_147_483_647)
    limit = _i(data.get("limit", 25), 1, 100)
    result = {
        "available": _table(db, "portal_ai_usage"),
        "page": page,
        "limit": limit,
        "total_groups": 0,
        "companies": 0,
        "months": 0,
        "requests": 0,
        "answered": 0,
        "reserved": 0,
        "uncertain": 0,
        "tokens_reported": 0,
        "tokens": None,
        "monthly": [],
        "rows": [],
    }
    if not result["available"]:
        return result

    filters, args = [], list(providers)
    known = ",".join("?" for _ in providers)
    for clause, value in (
        ("month>=?", start),
        ("month<=?", end),
        ("company_id=?", company_id),
        ("status=?", status),
        ("source=?", provider),
    ):
        if value:
            filters.append(clause)
            args.append(value)
    if coverage:
        filters.append(
            "tokens IS NOT NULL" if coverage == "reported" else "tokens IS NULL"
        )
    where = " AND ".join(filters) or "1"
    # O mês gravado na reserva determina a cota. SUM(NULL) permanece indisponível.
    sql = f"""
        WITH usage AS (
            SELECT month,company_id,status,tokens,
                   CASE WHEN provider IN ({known}) THEN provider ELSE 'unknown' END AS source
              FROM portal_ai_usage
        ), grouped AS (
            SELECT month,company_id,source,status,
                   COUNT(*) AS n,COUNT(tokens) AS measured,SUM(tokens) AS amount
              FROM usage WHERE {where} GROUP BY month,company_id,source,status
        ), monthly AS (
            SELECT month,SUM(n) AS n,SUM(measured) AS measured,SUM(amount) AS amount
              FROM grouped GROUP BY month ORDER BY month DESC LIMIT 12
        ), selected AS (
            SELECT * FROM grouped ORDER BY month DESC,company_id,source,status LIMIT ? OFFSET ?
        )
        SELECT 0 AS kind,NULL AS month,NULL AS company_id,NULL AS source,NULL AS status,
               COALESCE(SUM(n),0) AS n,COALESCE(SUM(measured),0) AS measured,SUM(amount) AS amount,
               COUNT(*) AS groups_count,COUNT(DISTINCT company_id) AS companies,COUNT(DISTINCT month) AS months,
               COALESCE(SUM(n) FILTER (WHERE status='answered'),0) AS answered,
               COALESCE(SUM(n) FILTER (WHERE status='reserved'),0) AS reserved,
               COALESCE(SUM(n) FILTER (WHERE status='uncertain'),0) AS uncertain
          FROM grouped
        UNION ALL
        SELECT 1,month,NULL,NULL,NULL,n,measured,amount,NULL,NULL,NULL,NULL,NULL,NULL FROM monthly
        UNION ALL
        SELECT 2,month,company_id,source,status,n,measured,amount,NULL,NULL,NULL,NULL,NULL,NULL FROM selected
        ORDER BY kind,month DESC,company_id,source,status
    """
    for r in _rows(db, sql, (*args, limit, (page - 1) * limit)):
        tokens = r["amount"]
        _require(
            tokens is None or (type(tokens) is int and 0 <= tokens < 2**53),
            "Contagem de tokens fora do intervalo exato deste relatório.",
        )
        counts = {
            "requests": r["n"],
            "tokens_reported": r["measured"],
            "tokens": tokens,
        }
        if r["kind"] == 0:
            result.update(
                counts,
                total_groups=r["groups_count"],
                companies=r["companies"],
                months=r["months"],
                **{s: r[s] for s in statuses},
            )
        elif r["kind"] == 1:
            result["monthly"].append(dict(counts, month=_report_month(r["month"])))
        else:
            _require(_s(r["company_id"]) == r["company_id"])
            result["rows"].append(
                dict(
                    counts,
                    month=_report_month(r["month"]),
                    company=r["company_id"],
                    provider=r["source"],
                    status=_choice(r["status"], statuses),
                )
            )
    return result


def _read(db):
    cfg, now = settings(db), _now()
    plans = [
        _plan_record(r)
        for r in _rows(db, "SELECT * FROM saas_plans ORDER BY rowid DESC")
    ]
    companies = [
        _company_record(r, cfg["base_domain"], now)
        for r in _rows(
            db, "SELECT * FROM saas_companies ORDER BY created_at DESC,rowid DESC"
        )
    ]
    owners = (
        {r[0] for r in db.execute("SELECT DISTINCT company_id FROM portal_users")}
        if _table(db, "portal_users")
        else set()
    )
    for c in companies:
        c["has_owner"] = c["id"] in owners
    integrations = [
        {
            "company_id": r["company_id"],
            "provider": r["provider"],
            "enabled": bool(r["enabled"]),
            "config": json.loads(r["config"]),
            "configured": True,
        }
        for r in _rows(
            db,
            "SELECT company_id,provider,enabled,config FROM saas_integrations ORDER BY company_id,provider",
        )
    ]
    posts = [
        dict(r, active=bool(r["active"]))
        for r in _rows(db, "SELECT * FROM saas_posts ORDER BY at DESC,rowid DESC")
    ]
    events = [
        dict(r)
        for r in _rows(
            db,
            "SELECT actor,action,id,at,reason FROM saas_events ORDER BY seq DESC LIMIT 200",
        )
    ]
    tickets = _conversations(db)
    metrics = {
        s: sum(c["status"] == s for c in companies)
        for s in ("active", "trial", "expired", "suspended")
    }
    metrics.update(
        due_7d=sum(
            c["status"] in ("active", "trial") and c["expires_at"] <= now + 7 * 86400
            for c in companies
        ),
        open_tickets=sum(t["status"] == "open" for t in tickets),
        revenue_cents=None,
        sandbox_cents=None,
        ai_usage=None,
    )
    from . import ai

    ai_companies = ai.measurements(db, now)
    if ai_companies:
        metrics["ai_usage"] = sum(row["requests"] for row in ai_companies)
    orders = None
    if _table(db, "portal_orders"):
        orders = [
            dict(
                r,
                created_at=datetime.fromtimestamp(r["created_at"], UTC).isoformat(),
            )
            for r in _rows(
                db,
                """SELECT id,company_id,amount_cents,status,created_at,plan_name,mode
                                    FROM portal_orders ORDER BY created_at DESC,id DESC LIMIT 200""",
            )
        ]
        for mode, amount in db.execute(
            "SELECT mode,SUM(amount_cents) FROM portal_orders WHERE status='paid' AND mode IN ('live','sandbox') GROUP BY mode"
        ):
            metrics["revenue_cents" if mode == "live" else "sandbox_cents"] = amount
    return {
        "settings": cfg,
        "plans": plans,
        "companies": companies,
        "integrations": integrations,
        "posts": posts,
        "tickets": tickets,
        "events": events,
        "metrics": metrics,
        "order_report": True,
        "order_list": True,
        "order_queue": True,
        "orders": orders,
        "ai_history_providers": sorted(ai.ORIGINS),
        "ai_companies": ai_companies,
    }


def dispatch(db, key, actor, action, data, request_id=None):
    """Exclusivo do administrador global autorizado pelo servidor. Recebe JSON já decodificado."""
    actor = _s(actor, 254)
    _choice(action, ACTIONS)
    _require(type(data) is dict)
    if action == "saas.read":
        with _snapshot(db):
            if data.get("report") == "ai_history":
                return _ai_history(db, data)
            return _order_report(db, data) if data else _read(db)
    rid = _s(request_id, 160)
    _require(not db.in_transaction, "Use conexão fora de transação.")
    try:
        digest = hmac.new(
            _key(key),
            b"gestor/saas/request/v1\0" + _json([actor, action, data]).encode(),
            hashlib.sha256,
        ).hexdigest()
    except (TypeError, UnicodeError, ValueError):
        raise ValueError("Solicitação ou configuração inválida.") from None
    db.execute("BEGIN IMMEDIATE")
    try:
        prev = _rows(
            db, "SELECT digest,result FROM saas_requests WHERE request_id=?", (rid,)
        ).fetchone()
        if prev:
            _require(
                hmac.compare_digest(digest, prev["digest"]),
                "Identificador já usado em outra solicitação.",
            )
            db.rollback()
            return json.loads(prev["result"])
        operations = {
            "saas.settings": lambda: _save_settings(db, data),
            "saas.plan": lambda: _save_plan(db, data),
            "saas.company": lambda: _save_company(db, data),
            "saas.license": lambda: _license(db, data),
            "saas.integration": lambda: _save_integration(db, key, data),
            "saas.post": lambda: _post(db, data),
            "saas.ticket": lambda: _ticket(db, data, actor),
        }
        ident = operations[action]()
        label = action + "." + data["op"] if action == "saas.license" else action
        reason = _s(data.get("reason", ""), 400, False, True)
        if action in ("saas.license", "saas.company"):
            current = company(db, ident)
            expiry = datetime.fromtimestamp(current["expires_at"], SP).isoformat()
            summary = f"{current['status']} · {expiry} · sessão {current['generation']}"
            reason = (summary + (" · " + reason if reason else ""))[:400]
        _event(db, actor, label, ident, reason)
        result = {"id": ident}
        db.execute(
            "INSERT INTO saas_requests VALUES(?,?,?)", (rid, digest, _json(result))
        )
        db.commit()
        return result
    except sqlite3.IntegrityError:
        db.rollback()
        raise ValueError("Registro duplicado ou referência incompatível.") from None
    except BaseException:
        db.rollback()
        raise
