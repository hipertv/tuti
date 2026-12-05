"""Projeção opcional do portal no PocketBase existente. A autorização continua no portal."""

import contextlib
import hashlib
import hmac
import http.client
import json
import logging
import os
import re
import secrets
import sqlite3
import time
from pathlib import Path

ROUTE = "/api/gestor-internal/v1/portal-sync"
INACTIVE = "Integração local não configurada."
UNAVAILABLE = "Confirmação indisponível. A fila tentará novamente."
CONFLICT = (
    "Vínculo ou revisão divergente. Confira os dois registros antes de reconciliar."
)
REFUSED = (
    "Integração recusada. Confira a configuração local e a revisão do complemento."
)


def _now():
    return int(time.time())


def _config():
    port = os.environ.get("GESTOR_PB_PORT", "")
    file = os.environ.get("GESTOR_PB_SYNC_KEY_FILE", "")
    if not port and not file:
        return None, INACTIVE
    try:
        p = Path(file)
        if (
            not p.is_absolute()
            or p.is_symlink()
            or not p.is_file()
            or p.stat().st_mode & 0o027
            or p.stat().st_size > 128
            or not 1 <= int(port) <= 65535
        ):
            raise ValueError()
        key = p.read_bytes().strip()
        if not re.fullmatch(b"[0-9a-f]{64}", key):
            raise ValueError()
        return (int(port), key), ""
    except (OSError, ValueError):
        return (
            None,
            "Confira a porta local, a chave dedicada e as permissões do arquivo.",
        )


def _ready(db):
    return bool(
        db.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='pb_outbox'"
        ).fetchone()
    )


def init(db):
    if db.in_transaction:
        raise ValueError("Inicialize a sincronização fora da transação.")
    bump = """INSERT INTO pb_outbox(company_id,revision,state,updated_at)
              VALUES({id},1,'pending',unixepoch())
              ON CONFLICT(company_id) DO UPDATE SET
                revision=pb_outbox.revision+1,state='pending',attempts=0,next_at=0,
                lease='',lease_until=0,error='',updated_at=unixepoch();"""
    try:
        db.executescript(
            """
        BEGIN IMMEDIATE;
        CREATE TABLE IF NOT EXISTS pb_sync_service(id INTEGER PRIMARY KEY CHECK(id=1),until_epoch INTEGER NOT NULL);
        CREATE TABLE IF NOT EXISTS pb_outbox(
            company_id TEXT PRIMARY KEY,revision INTEGER NOT NULL,state TEXT NOT NULL,
            attempts INTEGER NOT NULL DEFAULT 0,next_at INTEGER NOT NULL DEFAULT 0,
            lease TEXT NOT NULL DEFAULT '',lease_until INTEGER NOT NULL DEFAULT 0,
            error TEXT NOT NULL DEFAULT '',updated_at INTEGER NOT NULL);
        CREATE INDEX IF NOT EXISTS pb_due ON pb_outbox(state,next_at,lease_until);
        CREATE TRIGGER IF NOT EXISTS pb_holder_insert AFTER INSERT ON portal_users
        BEGIN """
            + bump.format(id="NEW.company_id")
            + """ END;
        CREATE TRIGGER IF NOT EXISTS pb_holder_update AFTER UPDATE OF username ON portal_users
        WHEN OLD.username<>NEW.username
        BEGIN """
            + bump.format(id="NEW.company_id")
            + """ END;
        CREATE TRIGGER IF NOT EXISTS pb_license_update AFTER UPDATE OF
            slug,data,plan_id,trial,suspended,expires_at,generation ON saas_companies
        WHEN EXISTS(SELECT 1 FROM portal_users WHERE company_id=NEW.id)
        BEGIN """
            + bump.format(id="NEW.id")
            + """ END;
        INSERT OR IGNORE INTO pb_outbox(company_id,revision,state,updated_at)
          SELECT company_id,1,'pending',unixepoch() FROM portal_users;
        COMMIT;"""
        )
    except BaseException:
        db.rollback()
        raise


def status(db):
    config, error = _config()
    ready = _ready(db)
    result = dict(
        enabled=bool(config and ready),
        config_error=error if ready else "Fila ainda não inicializada.",
        counts=dict(pending=0, synced=0, error=0),
        items=[],
    )
    if ready:
        cur = db.execute("""SELECT q.company_id,c.generation,q.state,q.attempts,q.updated_at,q.error,q.revision
            FROM pb_outbox q JOIN portal_users u ON u.company_id=q.company_id
            JOIN saas_companies c ON c.id=q.company_id ORDER BY q.updated_at DESC,q.company_id""")
        for row in cur:
            item = dict(zip((d[0] for d in cur.description), row))
            result["counts"][item["state"]] += 1
            result["items"].append(item)
    return result


def tenant_status(db, cid):
    if not _ready(db):
        return {"status": "disabled"}
    active = db.execute(
        "SELECT 1 FROM pb_sync_service WHERE id=1 AND until_epoch>?", (_now(),)
    ).fetchone()
    if not active:
        return {"status": "disabled"}
    row = db.execute(
        """SELECT q.state FROM pb_outbox q JOIN portal_users u ON u.company_id=q.company_id
                        WHERE q.company_id=?""",
        (cid,),
    ).fetchone()
    return {"status": row[0] if row else "disabled"}


def reconcile(db, company_id=None):
    """Agenda confirmação do estado atual, sem elevar revisão ou sobrescrever divergências."""
    if not _ready(db):
        raise ValueError("Fila ainda não inicializada.")
    own = not db.in_transaction
    try:
        if own:
            db.execute("BEGIN IMMEDIATE")
        cur = db.execute(
            """UPDATE pb_outbox SET state='pending',attempts=0,next_at=0,error='',updated_at=?
              WHERE (? IS NULL OR company_id=?) AND company_id IN (SELECT company_id FROM portal_users)""",
            (_now(), company_id, company_id),
        )
        if company_id is not None and cur.rowcount != 1:
            raise ValueError("Empresa sem vínculo no portal.")
        if own:
            db.commit()
        return status(db)
    except BaseException:
        if own:
            db.rollback()
        raise


def _claim(db):
    now = _now()
    db.execute("BEGIN IMMEDIATE")
    try:
        row = db.execute(
            """SELECT q.company_id,q.revision,q.attempts,c.slug,c.data,c.plan_id,
                         c.generation,c.expires_at,c.trial,c.suspended,u.username
            FROM pb_outbox q JOIN portal_users u ON u.company_id=q.company_id
            JOIN saas_companies c ON c.id=q.company_id
            WHERE q.state<>'synced' AND q.next_at<=? AND q.lease_until<=?
            ORDER BY q.next_at,q.updated_at,q.company_id LIMIT 1""",
            (now, now),
        ).fetchone()
        if not row:
            db.commit()
            return None
        lease = secrets.token_hex(16)
        db.execute(
            "UPDATE pb_outbox SET lease=?,lease_until=?,attempts=attempts+1 WHERE company_id=?",
            (lease, now + 60, row[0]),
        )
        db.commit()
        return tuple(row), lease
    except BaseException:
        db.rollback()
        raise


def _payload(row):
    cid, rev, _, slug, data, plan, generation, expires, trial, suspended, user = row
    subject = hashlib.sha256(
        ("gx212.holder\n" + cid + "\n" + user.lower()).encode()
    ).hexdigest()
    return json.dumps(
        dict(
            company=cid,
            revision=rev,
            slug=slug,
            name=json.loads(data)["name"],
            plan=plan,
            generation=generation,
            expires=expires,
            trial=bool(trial),
            suspended=bool(suspended),
            username=user,
            subject=subject,
        ),
        ensure_ascii=True,
        sort_keys=True,
        separators=(",", ":"),
    )


def _mac(key, value):
    return hmac.digest(key, value.encode(), "sha256").hex()


def _send(config, payload):
    port, key = config
    now = _now()
    mac = _mac(key, f"gx212.request\n{now}\n{payload}")
    req = json.dumps(dict(payload=payload, at=now, mac=mac)).encode()
    with contextlib.closing(
        http.client.HTTPConnection("127.0.0.1", port, timeout=4)
    ) as conn:
        conn.request(
            "POST",
            ROUTE,
            req,
            {"Content-Type": "application/json", "Cache-Control": "no-store"},
        )
        response = conn.getresponse()
        if response.status == 409:
            return CONFLICT
        if response.status in (400, 401, 403, 404, 405, 422):
            return REFUSED
        if response.status != 200:
            return UNAVAILABLE
        body = json.loads(response.read(4096))
        if (
            body.get("ok") is True
            and isinstance(body.get("receipt"), str)
            and hmac.compare_digest(
                body["receipt"], _mac(key, "gx212.confirmed\n" + mac)
            )
        ):
            return ""
        return UNAVAILABLE


def _finish(db, row, lease, error):
    now = _now()
    due = 0
    if error:
        due = (
            253402300799
            if error == CONFLICT
            else now + min(3600, 10 * (2 ** min(row[2], 9)))
        )
    with db:
        db.execute(
            """UPDATE pb_outbox SET state=?,error=?,updated_at=?,next_at=?,lease='',lease_until=0
                      WHERE company_id=? AND revision=? AND lease=?""",
            ("error" if error else "synced", error, now, due, row[0], row[1], lease),
        )


def flush(db, limit=10):
    """Nenhuma transação SQLite permanece aberta durante a chamada local."""
    if db.in_transaction or type(limit) is not int or not 1 <= limit <= 100:
        raise ValueError("A fila exige conexão livre e lote de 1 a 100.")
    config, _ = _config()
    if _ready(db):
        with db:
            db.execute(
                """INSERT INTO pb_sync_service VALUES(1,?)
                          ON CONFLICT(id) DO UPDATE SET until_epoch=excluded.until_epoch""",
                (_now() + 120 if config else 0,),
            )
    if config and _ready(db):
        for _ in range(limit):
            claimed = _claim(db)
            if not claimed:
                break
            row, lease = claimed
            try:
                error = _send(config, _payload(row))
            except Exception:
                error = UNAVAILABLE
            _finish(db, row, lease, error)
    return status(db)


def run(path, stop_event):
    """Executar apenas no serviço administrativo, com uma conexão própria por ciclo."""
    while not stop_event.is_set():
        try:
            uri = Path(path).resolve().as_uri() + "?mode=rw"
            with contextlib.closing(
                sqlite3.connect(uri, uri=True, isolation_level=None, timeout=5)
            ) as db:
                if _ready(db) and (
                    _config()[0]
                    or db.execute(
                        "SELECT 1 FROM pb_sync_service WHERE until_epoch>0"
                    ).fetchone()
                ):
                    flush(db)
        except Exception:
            logging.getLogger(__name__).warning(
                "Ciclo de sincronização local interrompido."
            )
        stop_event.wait(10)
