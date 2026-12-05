"""Titular de empresa pré-cadastrada. Convite e confirmação via SMTP em duas etapas."""

import contextlib
import hashlib
import hmac
import json
import os
import re
import secrets
import sqlite3
from urllib.parse import urlsplit

from . import auth, notify, saas

INVALID = "Convite indisponível, expirado ou já utilizado."
CODE = "Código inválido ou expirado."
DELIVERY = "Envio não confirmado. Solicite um novo convite à administração."
CONFLICT = "Dados de titular indisponíveis."
WAIT = "Já há uma confirmação em andamento. Use os mesmos dados ou aguarde a expiração."
LIFETIME = 24 * 3600
OTP_TTL = 600
SCHEMA = """
CREATE TABLE IF NOT EXISTS portal_invites(
 id TEXT PRIMARY KEY, company_id TEXT NOT NULL REFERENCES saas_companies(id),
 actor TEXT NOT NULL, rid TEXT NOT NULL UNIQUE, binding TEXT NOT NULL,
 issued INTEGER NOT NULL,expires INTEGER NOT NULL,
 state TEXT NOT NULL CHECK(state IN ('sending','sent','failed','revoked','used')),
 code TEXT, code_binding TEXT, code_expires INTEGER, attempts INTEGER NOT NULL DEFAULT 0,
 delivery TEXT CHECK(delivery IN ('sending','sent')));
CREATE INDEX IF NOT EXISTS portal_invites_company ON portal_invites(company_id,state);
"""


def init(db):
    if db.in_transaction:
        raise ValueError(INVALID)
    db.executescript(SCHEMA)


@contextlib.contextmanager
def _write(db):
    if db.in_transaction:
        raise ValueError(INVALID)
    db.execute("BEGIN IMMEDIATE")
    try:
        yield
        db.commit()
    except BaseException:
        db.rollback()
        raise


def _mac(key, *fields):
    raw = json.dumps(
        ["gestor/invite/1", *fields], ensure_ascii=False, separators=(",", ":")
    ).encode()
    return hmac.digest(key, raw, "sha256").hex()


def tenant_url(origin, slug, *, subdomains=False):
    if os.getenv("GESTOR_PATH_MODE") == "YES" and not subdomains:
        return origin + "/gestor-saas/empresa/" + slug + "/"
    return origin.replace("://", "://" + slug + ".", 1) + "/"


def _origin(base, slug, *, subdomains=False):
    raw = os.getenv("GESTOR_PORTAL_ORIGIN", "")
    try:
        p = urlsplit(raw)
        if (
            p.hostname != base
            or p.scheme not in ("https", "http")
            or (p.scheme == "http" and base != "localhost")
            or p.username is not None
            or p.password is not None
            or p.path not in ("", "/")
            or p.query
            or p.fragment
            or p.port == 0
        ):
            raise ValueError
        authority = base + (f":{p.port}" if p.port is not None else "")
        if raw not in (
            p.scheme + "://" + authority,
            p.scheme + "://" + authority + "/",
        ):
            raise ValueError
        return tenant_url(p.scheme + "://" + authority, slug, subdomains=subdomains)
    except ValueError:
        raise ValueError(
            "Confira a origem comercial e o domínio base do portal."
        ) from None


def _context(db, key, cid):
    c = saas.company(db, cid)
    cfg = saas.settings(db)
    email = saas._email(c["email"]).lower()
    if (
        not cfg["base_domain"]
        or cfg["maintenance"]
        or c["suspended"]
        or db.execute(
            "SELECT 1 FROM portal_users WHERE company_id=? OR (channel='smtp' AND lower(contact)=?)",
            (cid, email),
        ).fetchone()
    ):
        raise ValueError(INVALID)
    binding = _mac(
        key, "context", cid, email, c["slug"], cfg["base_domain"], c["generation"]
    )
    return c, cfg["base_domain"], email, binding


def _row(db, ident):
    r = saas._rows(db, "SELECT * FROM portal_invites WHERE id=?", (ident,)).fetchone()
    if r is None:
        raise ValueError(INVALID)
    return dict(r)


def _pending(db, key, cid, ident):
    r = _row(db, ident)
    if r["company_id"] != cid or r["expires"] <= auth.now() or r["state"] != "sent":
        raise ValueError(INVALID)
    c, _, email, binding = _context(db, key, cid)
    if not hmac.compare_digest(binding, r["binding"]):
        raise ValueError(INVALID)
    return r, c, email


def _close(db, ident, state):
    db.execute(
        """UPDATE portal_invites SET state=?,code=NULL,code_binding=NULL,code_expires=NULL,delivery=NULL
                  WHERE id=?""",
        (state, ident),
    )


def _send(db, key, email, message):
    try:
        notify.send(db, key, "smtp", email, message)
        return True
    except Exception:  # noqa: BLE001  SMTP pode incluir remetente ou conteúdo no detalhe do erro.
        return False


def invite(db, key, company_id, actor, rid):
    """Somente administrador autorizado com confirmação recente. Não retorna o segredo."""
    actor = saas._s(actor, 254)
    rid = hashlib.sha256(saas._s(rid, 160).encode()).hexdigest()
    with _write(db):
        c, base, email, binding = _context(db, key, company_id)
        origin = _origin(base, c["slug"], subdomains=saas.settings(db)["prefer_subdomains"])
        existing = saas._rows(
            db, "SELECT * FROM portal_invites WHERE rid=?", (rid,)
        ).fetchone()
        if existing:
            if existing["actor"] != actor:
                raise ValueError(INVALID)
            r, _, _ = _pending(db, key, company_id, existing["id"])
            return {"sent": True, "expires_at": r["expires"]}
        if not notify.enabled(db, key, "smtp"):
            raise ValueError("Configure e autorize o SMTP global.")
        auth.throttle(db, "invite:company:" + company_id, 3, 3600)
        auth.throttle(db, "invite:email:" + email, 3, 3600)
        auth.throttle(db, "invite:actor:" + actor, 50, 3600)
        previous = db.execute(
            "SELECT id FROM portal_invites WHERE company_id=? AND state IN ('sending','sent')",
            (company_id,),
        ).fetchall()
        for row in previous:
            _close(db, row[0], "revoked")
        if previous:
            saas._event(db, actor, "invite.revoked", company_id)
        token = secrets.token_urlsafe(32)
        ident = _mac(key, "link", token)
        now = auth.now()
        expiry = now + LIFETIME
        db.execute(
            """INSERT INTO portal_invites(id,company_id,actor,rid,binding,issued,expires,state)
                      VALUES(?,?,?,?,?,?,?,'sending')""",
            (ident, company_id, actor, rid, binding, now, expiry),
        )
        saas._event(db, actor, "invite.requested", company_id)
    sent = _send(
        db,
        key,
        email,
        f"Você recebeu um convite para assumir a titularidade do painel {c['name']}. "
        "Abra o link em até 24 horas e confirme o código que será enviado a este endereço. "
        "Não encaminhe o convite. Se não reconhece a empresa, ignore a mensagem.\n\n"
        + origin
        + "#convite="
        + token,
    )
    with _write(db):
        r = _row(db, ident)
        if r["state"] != "sending":
            raise ValueError(INVALID)
        try:
            current = _context(db, key, company_id)[3]
        except ValueError:
            current = None
        sent = sent and current == binding and auth.now() < expiry
        _close(db, ident, "sent" if sent else "failed")
        saas._event(
            db, actor, "invite.sent" if sent else "invite.unconfirmed", company_id
        )
    if not sent:
        raise ValueError(DELIVERY)
    return {"sent": True, "expires_at": expiry}


def _challenge(db, key, cid, ident, proof, user):
    with _write(db):
        r, c, email = _pending(db, key, cid, ident)
        if db.execute(
            "SELECT 1 FROM portal_users WHERE username=?", (user,)
        ).fetchone():
            raise ValueError(CONFLICT)
        now = auth.now()
        if r["code_expires"] and r["code_expires"] > now:
            if r["delivery"] == "sent" and hmac.compare_digest(
                proof, r["code_binding"]
            ):
                return {"confirm": True, "expires_at": r["code_expires"]}
            raise ValueError(WAIT)
        auth.throttle(db, "invite:codes:" + cid, 4, 3600)
        otp = f"{secrets.randbelow(1_000_000):06d}"
        expires = min(r["expires"], now + OTP_TTL)
        code = _mac(key, "otp", ident, proof, otp)
        db.execute(
            """UPDATE portal_invites SET code=?,code_binding=?,code_expires=?,attempts=0,
                      delivery='sending' WHERE id=?""",
            (code, proof, expires, ident),
        )
    sent = _send(
        db,
        key,
        email,
        f"Para confirmar o titular {user} no painel {c['name']}, digite {otp} na tela do convite. "
        "O código vale por até 10 minutos e expira junto com o convite. "
        "Se não iniciou este cadastro, não compartilhe o código e avise a administração.",
    )
    with _write(db):
        r, _, _ = _pending(db, key, cid, ident)
        if r["code"] != code or r["delivery"] != "sending":
            raise ValueError(INVALID)
        sent = sent and auth.now() < expires
        if sent:
            db.execute("UPDATE portal_invites SET delivery='sent' WHERE id=?", (ident,))
        else:
            _close(db, ident, "failed")
        saas._event(
            db, "portal", "invite.code_sent" if sent else "invite.unconfirmed", cid
        )
    if not sent:
        raise ValueError(DELIVERY)
    return {"confirm": True, "expires_at": expires}


def _confirm(db, key, cid, ident, proof, user, responsible, password, otp):
    with _write(db):
        r, _, email = _pending(db, key, cid, ident)
        if r["delivery"] != "sent" or r["code_expires"] <= auth.now():
            raise ValueError(CODE)
        valid = (
            type(otp) is str
            and re.fullmatch("[0-9]{6}", otp)
            and hmac.compare_digest(r["code_binding"], proof)
            and hmac.compare_digest(r["code"], _mac(key, "otp", ident, proof, otp))
        )
        if not valid:
            db.execute(
                "UPDATE portal_invites SET attempts=attempts+1 WHERE id=?", (ident,)
            )
            if r["attempts"] + 1 >= 5:
                _close(db, ident, "revoked")
                saas._event(db, "portal", "invite.revoked", cid)
            else:
                saas._event(db, "portal", "invite.invalid_code", cid)
        else:
            encoded = auth.password(password)
            try:
                db.execute(
                    """INSERT INTO portal_users(company_id,username,pw,responsible,channel,contact)
                              VALUES(?,?,?,?,'smtp',?)""",
                    (cid, user, encoded, responsible, email),
                )
            except sqlite3.IntegrityError:
                raise ValueError(CONFLICT) from None
            _close(db, ident, "used")
            db.execute(
                "UPDATE saas_companies SET generation=generation+1 WHERE id=?", (cid,)
            )
            saas._event(db, "portal", "invite.accepted", cid)
    if not valid:
        raise ValueError(CODE)
    return {"ok": True}


def accept(db, key, company_id, data, ip):
    """O host resolvido pelo portal define company_id. Só o segundo POST cria o titular."""
    saas._fields(data, ("invite", "username", "responsible", "password", "otp"))
    token = data.get("invite")
    if type(token) is not str or not re.fullmatch("[A-Za-z0-9_-]{43}", token):
        raise ValueError(INVALID)
    user = saas._s(data.get("username"), 64)
    responsible = saas._s(data.get("responsible"), 120)
    password = data.get("password")
    if not re.fullmatch(r"[A-Za-z0-9_.-]{3,64}", user):
        raise ValueError("Confira o nome de usuário.")
    if (
        not isinstance(password, str)
        or not 12 <= len(password) <= 256
        or not password.strip()
    ):
        raise ValueError("Use uma senha de 12 a 256 caracteres.")
    ident = _mac(key, "link", token)
    proof = _mac(key, "form", ident, user, responsible, password)
    with _write(db):
        auth.throttle(db, "invite:ip:" + str(ip), 40)
    if "otp" not in data:
        return _challenge(db, key, company_id, ident, proof, user)
    return _confirm(
        db, key, company_id, ident, proof, user, responsible, password, data["otp"]
    )
