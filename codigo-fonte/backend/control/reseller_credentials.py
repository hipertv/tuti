"""Credenciais comerciais isoladas por empresa e revenda."""

import hashlib
import hmac
import re
import secrets

SCHEMA = """
CREATE TABLE IF NOT EXISTS business_security_keys (
    name TEXT PRIMARY KEY,
    secret BLOB NOT NULL CHECK(length(secret)=32)
);

CREATE TABLE IF NOT EXISTS business_reseller_credentials (
    company_id TEXT NOT NULL,
    reseller_id TEXT NOT NULL,
    password_hash TEXT NOT NULL,
    force_password_change INTEGER NOT NULL DEFAULT 0
        CHECK(force_password_change IN (0,1)),
    revision INTEGER NOT NULL DEFAULT 1,
    PRIMARY KEY(company_id,reseller_id),
    FOREIGN KEY(company_id,reseller_id)
        REFERENCES business_resellers(company_id,id)
        ON DELETE CASCADE
);
"""


def validate_password(value):
    if not isinstance(value, str):
        raise ValueError("Senha invalida.")

    if not 8 <= len(value) <= 256:
        raise ValueError("Use uma senha de 8 a 256 caracteres.")

    if any(ord(c) < 32 or ord(c) == 127 for c in value):
        raise ValueError("Senha possui caracteres invalidos.")

    return value


def password_hash(value, salt=None):
    value = validate_password(value)
    salt = secrets.token_hex(16) if salt is None else salt

    if not re.fullmatch(r"[0-9a-f]{32}", salt):
        raise ValueError("Salt invalido.")

    derived = hashlib.scrypt(
        value.encode("utf-8"),
        salt=bytes.fromhex(salt),
        n=32768,
        r=8,
        p=3,
        maxmem=64 * 1024 * 1024,
        dklen=32,
    )

    return salt + ":" + derived.hex()


def matches(value, encoded):
    try:
        if not isinstance(encoded, str):
            return False

        if not re.fullmatch(
            r"[0-9a-f]{32}:[0-9a-f]{64}", encoded
        ):
            return False

        salt = encoded.split(":", 1)[0]

        return hmac.compare_digest(
            password_hash(value, salt),
            encoded,
        )

    except (TypeError, ValueError, UnicodeError):
        return False


def save(db, company_id, reseller_id, value, force=False):
    if not db.in_transaction:
        raise ValueError("Transacao obrigatoria.")

    if type(force) is not bool:
        raise ValueError("Opcao de senha invalida.")

    exists = db.execute(
        """SELECT 1 FROM business_resellers
           WHERE company_id=? AND id=?""",
        (company_id, reseller_id),
    ).fetchone()

    if not exists:
        raise ValueError("Revenda indisponivel nesta empresa.")

    encoded = password_hash(value)

    db.execute(
        """INSERT INTO business_reseller_credentials
           (company_id,reseller_id,password_hash,
            force_password_change)
           VALUES(?,?,?,?)
           ON CONFLICT(company_id,reseller_id)
           DO UPDATE SET
               password_hash=excluded.password_hash,
               force_password_change=
                   excluded.force_password_change,
               revision=business_reseller_credentials.revision+1
        """,
        (company_id, reseller_id, encoded, int(force)),
    )


def status(db, company_id, reseller_id):
    row = db.execute(
        """SELECT force_password_change,revision
           FROM business_reseller_credentials
           WHERE company_id=? AND reseller_id=?""",
        (company_id, reseller_id),
    ).fetchone()

    return {
        "has_password": row is not None,
        "force_password_change": bool(row[0]) if row else False,
        "revision": row[1] if row else 0,
    }


def verify(db, company_id, reseller_id, value):
    row = db.execute(
        """SELECT password_hash
           FROM business_reseller_credentials
           WHERE company_id=? AND reseller_id=?""",
        (company_id, reseller_id),
    ).fetchone()

    return bool(row and matches(value, row[0]))



def request_digest(db, payload):
    if not db.in_transaction:
        raise ValueError("Transacao obrigatoria.")

    name = "credential-request-v1"

    row = db.execute(
        "SELECT secret FROM business_security_keys WHERE name=?",
        (name,),
    ).fetchone()

    if row is None:
        key = secrets.token_bytes(32)

        db.execute(
            "INSERT INTO business_security_keys VALUES(?,?)",
            (name, key),
        )
    else:
        key = row[0]

    if not isinstance(key, bytes) or len(key) != 32:
        raise ValueError("Chave de seguranca indisponivel.")

    return "hmac-v1:" + hmac.new(
        key,
        payload.encode("utf-8"),
        hashlib.sha256,
    ).hexdigest()
