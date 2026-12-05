"""Ensaio descartável da preparação 0.2.2, sem privilégios ou serviço de sistema."""

import argparse
import contextlib
import hashlib
import json
import os
import shutil
import sqlite3
import struct
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
ORIGINAL = "c89f98f3a3c454332b4c2f3745098cac7f041cfccd0aea2437afb0d384621247"
INDEX = "4dd8ae6df45e8b894ca68ebf5fb7d0323265fbc03b6c00432b73956987548925"
LOCK = "dd8eb08edfa72511c33a7e2b38c1a1025136db9d4445703c462a817443ee26f3"
ACL = "system.posix_acl_access"


def ensure(ok, message):
    if not ok:
        raise ValueError(message)


def sha(data):
    return hashlib.sha256(data).hexdigest()


def index(raw):
    rows = {}
    for line in raw.decode().splitlines():
        digest, name = line.split("  ", 1)
        path = Path(name)
        ensure(
            not path.is_absolute() and ".." not in path.parts and name not in rows,
            "Caminho inesperado no índice.",
        )
        rows[name] = digest
    return rows


def checked_source(folder, digest):
    raw = (folder / "SHA256SUMS").read_bytes()
    ensure(sha(raw) == digest, "Manifesto da transição divergente.")
    files = index(raw)
    found = set()
    for p in folder.rglob("*"):
        ensure(not p.is_symlink(), "Link inesperado na transição.")
        if not p.is_dir():
            ensure(p.is_file(), "Entrada especial inesperada na transição.")
            found.add(p.relative_to(folder).as_posix())
    ensure(
        found == set(files) | {"SHA256SUMS", "SHA256SUMS.sig"},
        "Confira a transição extraída em pasta nova.",
    )
    for name, expected in files.items():
        file = folder / name
        ensure(
            file.resolve() == file and sha(file.read_bytes()) == expected,
            "Arquivo divergente na transição.",
        )


def prepare_files(archive, base):
    ensure(sha(archive.read_bytes()) == ORIGINAL, "Use o cumulativo oficial 0.2.2.")
    refs = ROOT / "releases"
    known = set()
    for source in ("base-030.sha256", "base-transition-031.sha256"):
        known.update(
            (Path(n).name, h) for n, h in index((refs / source).read_bytes()).items()
        )
    missing = []
    counts = {}
    with zipfile.ZipFile(archive) as z:
        raw = z.read("Gestor-XUI/SHA256SUMS")
        ensure(
            sha(raw) == INDEX and raw == (refs / "base-022.sha256").read_bytes(),
            "Índice da origem divergente.",
        )
        files = index(raw)
        ensure(
            len(files) == 590 and len(z.infolist()) == len(files) + 1,
            "Acervo incompleto.",
        )
        for name, expected in sorted(files.items()):
            content = z.read("Gestor-XUI/" + name)
            ensure(sha(content) == expected, "Conteúdo da origem divergente.")
            group = name.split("/")[0]
            if group not in ("backend", "docs", "releases"):
                continue
            counts[group] = counts.get(group, 0) + 1
            file = base / name
            file.parent.mkdir(parents=True, exist_ok=True)
            file.write_bytes(content)
            if (file.name, expected) not in known:
                missing.append(name)
    ensure(
        counts == {"backend": 213, "docs": 81, "releases": 13} and len(missing) == 22,
        "O cenário histórico de 307 arquivos divergiu.",
    )
    return {
        "archive_sha256": ORIGINAL,
        "manifest_sha256": INDEX,
        "archive_files_checked": len(files),
        "selected": counts,
        "prior_rule_matched": sum(counts.values()) - len(missing),
        "prior_rule_unmatched": missing,
    }


# O próprio código 0.2.2 cria as tabelas em uma área distinta. A cópia é feita
# sem outro escritor, após o commit e antes de fechar a conexão do laboratório.
INIT = """
from pathlib import Path
import contextlib, shutil, sys
base = Path(sys.argv[1])
sys.path.insert(0, str(base / 'backend'))
from control import auth, web, portal
assert Path(web.__file__).resolve().is_relative_to(base / 'backend')
db = Path('empty.sqlite')
web.setup(db)
with contextlib.closing(auth.dbopen(db)) as conn:
    assert conn.execute('PRAGMA journal_mode').fetchone()[0] == 'wal'
    conn.execute('PRAGMA wal_autocheckpoint=0')
    portal.init(conn)
    conn.commit()
    assert conn.execute('SELECT count(*) FROM admins').fetchone()[0] == 0
    for suffix in ('', '-wal', '-shm'):
        source = Path(str(db) + suffix)
        assert source.stat().st_size
        shutil.copyfile(source, base / 'state' / ('control.sqlite' + suffix))
"""


def environment(tmp, base, deps):
    lock = deps / "requirements.lock"
    ensure(sha(lock.read_bytes()) == LOCK, "Referência de dependências divergente.")
    env = {
        "HOME": str(tmp),
        "PATH": "/usr/bin:/bin",
        "LANG": "C.UTF-8",
        "PIP_CONFIG_FILE": os.devnull,
        "PIP_DISABLE_PIP_VERSION_CHECK": "1",
        "PIP_NO_INPUT": "1",
    }

    def run(*cmd):
        return subprocess.run(
            cmd,
            check=True,
            cwd=tmp,
            env=env,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            timeout=240,
        ).stdout

    venv = base / ".venv"
    run(sys.executable, "-I", "-B", "-m", "venv", "--copies", venv)
    python = venv / "bin/python"
    pip = (python, "-I", "-B", "-m", "pip", "--isolated", "--disable-pip-version-check")
    run(
        *pip,
        "install",
        "--no-index",
        "--no-cache-dir",
        "--only-binary=:all:",
        "--require-hashes",
        "--find-links",
        deps / "wheels",
        "-r",
        lock,
    )
    run(*pip, "check")
    freeze = run(*pip, "freeze")
    ensure(len(freeze.splitlines()) == 20, "Quantidade diferente no pip freeze.")
    (base / "config").mkdir()
    (base / "config/requirements-locked.txt").write_bytes(freeze)
    (base / "state").mkdir()
    (base / "state/data.key").write_bytes(os.urandom(32))
    run(python, "-I", "-B", "-c", INIT, base)


def sqlite_copy(tmp, folder):
    with tempfile.TemporaryDirectory(dir=tmp) as check:
        db = Path(check) / "control.sqlite"
        for suffix in ("", "-wal", "-shm"):
            name = db.name + suffix
            shutil.copyfile(folder / "state" / name, db.parent / name)
        with contextlib.closing(sqlite3.connect(db)) as conn:
            ensure(
                conn.execute("PRAGMA integrity_check").fetchall() == [("ok",)],
                "Falha na cópia SQLite.",
            )
            ensure(
                conn.execute("SELECT count(*) FROM admins").fetchone() == (0,),
                "Conta inesperada.",
            )
            ensure(
                conn.execute("SELECT count(*) FROM portal_schema").fetchone() == (1,),
                "Catálogo do portal ausente.",
            )


def access_acl():
    return struct.pack("<I", 2) + b"".join(
        struct.pack("<HHI", *entry)
        for entry in [
            (1, 7, 0xFFFFFFFF),
            (2, 1, os.getuid()),
            (4, 0, 0xFFFFFFFF),
            (16, 1, 0xFFFFFFFF),
            (32, 0, 0xFFFFFFFF),
        ]
    )


def exercise(args, tmp, t, Lab):
    ensure(
        sha(args.pocketbase.read_bytes()) == t.backup.PB_SHA256,
        "Use o binário PocketBase 0.40.6 Linux amd64 conferido.",
    )
    lab = Lab(tmp, args.pocketbase)
    t.ROOT = lab.root
    t.profile("prepared")
    base = t.BASE
    base.mkdir()
    source = prepare_files(args.archive, base)
    environment(tmp, base, args.deps)
    for directory in (lab.root, base):
        os.setxattr(directory, ACL, access_acl())
    before = t.identity(base)
    rows, databases, digest = t.inventory(base)
    ensure(databases == ["state/control.sqlite"], "Banco inesperado.")
    sqlite_copy(tmp, base)
    details = t.inspect_preparation(base)
    counts = details["preparation_counts"]
    ensure(
        details["admins"] == 0
        and details["locked_dependencies"] == 20
        and details["legacy_key_reserved"]
        and details["legacy_environment"]
        and counts["official"] == 307
        and counts["dependency_files"] == counts["keys"] == 1
        and counts["database_files"] == 3
        and counts["environment"] > 0
        and sum(counts.values()) == sum(x["type"] == "file" for x in rows.values()),
        "Inventário da preparação divergente.",
    )
    ensure(
        t.inventory(base)[2] == digest == details["prepared_digest"],
        "A inspeção alterou a preparação.",
    )
    copy = tmp / "backup"
    restored = tmp / "restaurada"
    try:
        lab.start()
        lab.calls.clear()
        result = t.backup._backup(lab.root, copy, lab, precopy=True)
        ensure(
            result["backup_verified"]
            and result["isolated_restore_verified"]
            and result["service_active"]
            and lab.calls == ["stop", "start"],
            "Ciclo do backup incompleto.",
        )
        t.matching_backup(copy, result, details)
        check = t.backup.restore_copy(copy, restored, result["manifest_sha256"])
        ensure(check["isolated_restore_verified"], "Restauração incompleta.")
        folder = restored / "payload" / "saas-control"
        links = 0
        for name, row in rows.items():
            if row["type"] == "file":
                f = folder / name
                ensure(
                    not f.is_symlink() and sha(f.read_bytes()) == row["sha256"],
                    "Cópia de arquivo divergente.",
                )
                links += int("inactive_link_target" in row)
        sqlite_copy(tmp, folder)
        ensure(
            t.inspect_preparation(base) == details and t.identity(base) == before,
            "A preparação mudou durante o backup.",
        )
        t.allocate(before)
        saved = t.preserved(before)
        ensure(
            t.inventory(saved)[2] == digest and os.getxattr(saved, ACL) == access_acl(),
            "Reserva divergente.",
        )
        marker = os.urandom(32)
        (base / "estado-local").write_bytes(marker)
        health = t.backup._health

        def local_only(port):
            ensure(port == 19201, "Porta de saúde inesperada.")
            return health(lab.port)

        with patch.object(t.backup, "_health", local_only):
            retired = t.retire(False, before)
        ensure(
            retired["preparation_restored"]
            and (lab.root / retired["retired"] / "estado-local").read_bytes() == marker
            and not t.reserve().exists()
            and t.identity(base) == before
            and os.getxattr(base, ACL) == os.getxattr(lab.root, ACL) == access_acl()
            and t.inventory(base)[2] == digest
            and health(lab.port),
            "Retorno divergente.",
        )
        sqlite_copy(tmp, base)
    finally:
        lab.stop()
    return {
        "source_022": source,
        "installer": {
            "extracted_signed_transition": bool(args.transition),
            "manifest_sha256": args.manifest_sha256,
            "install_py_sha256": sha(Path(t.__file__).read_bytes()),
        },
        "environment": {
            "python": sys.version.split()[0],
            "sqlite": sqlite3.sqlite_version,
            "pocketbase": "0.40.6",
            "offline_lock_sha256": LOCK,
            "pip_freeze_pins": details["locked_dependencies"],
        },
        "preparation": {
            "counts": counts,
            "all_files_including_inactive_links": sum(counts.values()),
            "sqlite_init": "0.2.2 web.setup + portal.init",
            "admins": details["admins"],
            "wal_shm_present": True,
            "unchanged_after_inspection": True,
        },
        "checks": {
            "precopy": True,
            "isolated_restore": True,
            "pocketbase_databases_verified": check["sqlite_verified"],
            "inactive_links_as_text": links,
            "all_preparation_files_verified": True,
            "administrative_database_copy_verified": True,
            "same_directory_identity_after_return": True,
            "original_tree_metadata_contents_and_acl_preserved": True,
            "retired_marker_preserved": True,
            "pocketbase_healthy_after_return": True,
        },
        "scope": {
            "local_process_adapter": True,
            "system_manager_tested": False,
            "auxiliary_service_installed": False,
            "production_accessed": False,
            "vps_inventory_reproduced_exactly": False,
        },
    }


def main():
    p = argparse.ArgumentParser(description=__doc__)
    for name in ("archive", "pocketbase", "deps"):
        p.add_argument("--" + name, type=Path, required=True)
    p.add_argument("--scratch", type=Path, default=Path.cwd())
    p.add_argument("--transition", type=Path)
    p.add_argument("--manifest-sha256")
    args = p.parse_args()
    ensure(
        os.geteuid() != 0 and sys.version_info[:2] == (3, 12),
        "Use Python 3.12 em conta sem privilégios.",
    )
    ensure(
        bool(args.transition) == bool(args.manifest_sha256),
        "Informe transição e hash juntos.",
    )
    args.deps = args.deps.resolve(strict=True)
    args.pocketbase = args.pocketbase.resolve(strict=True)
    source = ROOT
    if args.transition:
        source = args.transition.resolve(strict=True)
        checked_source(source, args.manifest_sha256)
    os.umask(0o077)
    sys.path.insert(0, str(source / "tools/transition"))
    import install as t

    ensure(t.SOURCE == source, "Origem do instalador divergente.")
    if args.transition:
        t.verify_tree(source, args.manifest_sha256)
    sys.path.insert(0, str(ROOT / "tools"))
    from test_transition_backup import Lab

    with tempfile.TemporaryDirectory(
        prefix="ensaio022-", dir=args.scratch.resolve(strict=True)
    ) as d:
        result = exercise(args, Path(d), t, Lab)
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
