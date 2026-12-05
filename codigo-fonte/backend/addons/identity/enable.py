"""Ativação opcional, local e aditiva do vínculo entre users e titular do portal."""

import argparse
from contextlib import closing
import os
from pathlib import Path
import secrets
import sqlite3
import stat

SCHEMA = """
CREATE TABLE portal_pb_links (
 company_id TEXT PRIMARY KEY REFERENCES portal_users(company_id),
 principal TEXT NOT NULL UNIQUE, binding TEXT NOT NULL, linked_at INTEGER NOT NULL, active_session TEXT UNIQUE
);
CREATE TABLE portal_pb_challenges (
 challenge TEXT PRIMARY KEY, company_id TEXT NOT NULL REFERENCES portal_users(company_id),
 generation INTEGER NOT NULL, purpose TEXT NOT NULL, expires INTEGER NOT NULL
);
CREATE INDEX portal_pb_expiry ON portal_pb_challenges(expires);
"""


def activate(path, backup):
    path, backup = Path(path).absolute(), Path(backup).absolute()
    key = path.with_name("identity-pb.key")
    info = path.lstat()
    if (
        not stat.S_ISREG(info.st_mode)
        or info.st_nlink != 1
        or info.st_uid != os.geteuid()
        or path.resolve() != path
        or os.path.lexists(key)
        or path.parent.stat().st_mode & 0o022
        or backup.parent.stat().st_mode & 0o077
        or backup.resolve() != backup
        or path.parent in backup.parents
    ):
        raise ValueError(
            "Confira titular, permissões, backup externo e ativação anterior."
        )
    with closing(sqlite3.connect(path.as_uri() + "?mode=rw", uri=True)) as db:
        db.execute("PRAGMA foreign_keys=ON")
        db.execute("SELECT company_id, pw, channel, contact FROM portal_users LIMIT 0")
        db.execute("SELECT id, generation FROM saas_companies LIMIT 0")
        if db.execute(
            "SELECT 1 FROM sqlite_master WHERE name LIKE 'portal_pb_%'"
        ).fetchone():
            raise ValueError("Extensão já presente. Nenhuma alteração aplicada.")
        # Os serviços de controle devem permanecer parados durante a preparação offline.
        fd = os.open(backup, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
        os.close(fd)
        with closing(sqlite3.connect(backup)) as copy:
            db.backup(copy)
            if (
                copy.execute("PRAGMA integrity_check").fetchall() != [("ok",)]
                or copy.execute("PRAGMA foreign_key_check").fetchone()
            ):
                raise ValueError("Falha na verificação da cópia. Não a utilize.")
        db.executescript("BEGIN IMMEDIATE;\n" + SCHEMA)
        fd = os.open(key, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
        try:
            with os.fdopen(fd, "wb") as output:
                output.write(secrets.token_hex(32).encode() + b"\n")
                output.flush()
                os.fsync(output.fileno())
            db.commit()
        except Exception:
            key.unlink(missing_ok=True)
            raise


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", required=True)
    parser.add_argument("--backup", required=True)
    args = parser.parse_args()
    try:
        activate(args.db, args.backup)
    except (OSError, ValueError, sqlite3.Error):
        parser.exit(
            2,
            "Ativação não confirmada. Confira permissões, arquivos e cópia antes de repetir.\n",
        )
    print(
        "Vínculos preparados. Proteja a cópia e a nova chave. Falta ativar o hook autorizado."
    )
