"""Migração aditiva e offline do controle 0.1.1. Não inicia serviços nem lê chaves."""

import argparse
import hashlib
import json
import os
import re
import shutil
import sqlite3
import stat
import struct
import sys
import tempfile
from contextlib import closing
from pathlib import Path

from . import auth, portal, web

# SHA-256 do mapa nome → SQL de sqlite_master da base 0.1.1, sem índices automáticos.
# A estrutura vazia reproduzível está em tests/control_011.sql.
BASE = "34c81b8a58e66fe0504807272159eb1cb93235a966397b4fdda15e529d24f320"


class MigrationError(Exception):
    pass


def need(ok, message):
    if not ok:
        raise MigrationError(message)


def canonical(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":")).encode()


def side(db, suffix):
    return db.with_name(db.name + suffix)


def regular(path):
    st = path.lstat()
    need(
        stat.S_ISREG(st.st_mode) and st.st_nlink == 1,
        "Arquivo indireto ou incompatível.",
    )
    return st


def source_files(db):
    regular(db)
    journal = side(db, "-journal")
    need(
        not os.path.lexists(journal) or regular(journal).st_size == 0,
        "Há um diário de reversão. Recupere a base separadamente antes da migração.",
    )
    for suffix in ("-shm", "-wal"):
        if os.path.lexists(side(db, suffix)):
            regular(side(db, suffix))
    return [db] + ([side(db, "-wal")] if side(db, "-wal").exists() else [])


def read_hash(paths, copy=None):
    digest = hashlib.sha256()
    sizes = []
    for i, path in enumerate(paths):
        before = regular(path)
        with os.fdopen(os.open(path, os.O_RDONLY | os.O_NOFOLLOW), "rb") as stream:
            out = (copy if i == 0 else side(copy, "-wal")).open("xb") if copy else None
            try:
                while chunk := stream.read(1024 * 1024):
                    digest.update(chunk)
                    if out:
                        out.write(chunk)
            finally:
                if out:
                    out.close()
        after = regular(path)
        need(
            (before.st_dev, before.st_ino, before.st_size, before.st_mtime_ns)
            == (after.st_dev, after.st_ino, after.st_size, after.st_mtime_ns),
            "O banco mudou durante a leitura. Pare os serviços e repita o ensaio.",
        )
        sizes.append(after.st_size)
    return digest.hexdigest(), sizes


def fingerprint(db):
    return read_hash(source_files(db))


def ensure_closed(db):
    """Complementa a confirmação do operador. Recusa descritores visíveis e usa trava SQLite ao aplicar."""
    need(
        Path("/proc/self/fd").is_dir(),
        "A aplicação offline requer Linux com /proc acessível.",
    )
    ids = {(p.stat().st_dev, p.stat().st_ino) for p in source_files(db)}
    for proc in Path("/proc").iterdir():
        if not proc.name.isdecimal():
            continue
        try:
            for fd in (proc / "fd").iterdir():
                try:
                    st = fd.stat()
                except (FileNotFoundError, PermissionError):
                    continue
                need(
                    (st.st_dev, st.st_ino) not in ids,
                    "Banco aberto por outro descritor. Pare os serviços e feche as conexões.",
                )
        except (FileNotFoundError, PermissionError, ProcessLookupError):
            continue


def check_wal(copy):
    """O SQLite recupera o WAL na cópia. Recusar uma cauda truncada em vez de aceitar perda silenciosa."""
    wal = side(copy, "-wal")
    if not wal.exists() or not wal.stat().st_size:
        return
    error = (
        "WAL incompleto ou incompatível. Preserve os originais e revise a recuperação."
    )
    with wal.open("rb") as stream:
        header = stream.read(32)
        need(len(header) == 32, error)
        magic, version, page = struct.unpack(">III", header[:12])
        need(
            magic in (0x377F0682, 0x377F0683)
            and version == 3007000
            and 512 <= page <= 65536
            and page & (page - 1) == 0,
            error,
        )
        need((wal.stat().st_size - 32) % (24 + page) == 0, error)
        # Conferir a cadeia de quadros do ciclo ativo. Um WAL reutilizado pode conservar
        # no final quadros do ciclo anterior, identificados por outros sais.
        fmt = "<II" if magic == 0x377F0682 else ">II"
        a = b = 0

        def verify(data, checksum):
            nonlocal a, b
            for x, y in struct.iter_unpack(fmt, data):
                a = (a + x + b) & 0xFFFFFFFF
                b = (b + y + a) & 0xFFFFFFFF
            need(checksum == struct.pack(">II", a, b), error)

        verify(header[:24], header[24:])
        active = committed = age = 0
        while frame := stream.read(24 + page):
            need(int.from_bytes(frame[:4], "big") > 0, error)
            if frame[8:16] != header[16:24]:
                older = (
                    int.from_bytes(header[16:20], "big")
                    - int.from_bytes(frame[8:12], "big")
                ) % 2**32
                need(
                    active > 0
                    and frame[12:16] != header[20:24]
                    and max(age, 1) <= older < 2**31,
                    error,
                )
                age = older
                continue
            need(age == 0, error)
            verify(frame[:8] + frame[24:], frame[16:24])
            active += 1
            if int.from_bytes(frame[4:8], "big"):
                committed = active
        return committed


def integrity(db):
    need(
        [tuple(x) for x in db.execute("PRAGMA integrity_check")] == [("ok",)]
        and db.execute("PRAGMA foreign_key_check").fetchone() is None,
        "Falha na integridade SQLite ou nas referências entre tabelas.",
    )


def objects(db):
    result = {}
    for typ, name, sql in db.execute(
        "SELECT type,name,sql FROM sqlite_master WHERE sql IS NOT NULL AND name NOT GLOB 'sqlite_*' ORDER BY rowid"
    ):
        need(
            name not in result,
            "Há objetos com nome repetido. Estrutura não reconhecida.",
        )
        result[name] = (typ, sql)
    return result


def schema_id(obs):
    return hashlib.sha256(canonical({k: v[1] for k, v in obs.items()})).hexdigest()


def tables(obs):
    return [name for name, (typ, _) in obs.items() if typ == "table"]


def snapshot(db, names):
    """Compara cada linha, inclusive rowid, tipo SQLite, BLOB e ordem. Não exporta valores."""
    result = {}
    for name in names:
        need(re.fullmatch(r"[a-z_][a-z0-9_]*", name), "Nome de tabela incompatível.")
        h = hashlib.sha256()
        n = 0
        for row in db.execute(f'SELECT rowid,* FROM "{name}" ORDER BY rowid'):
            n += 1
            for v in row:
                if v is None:
                    kind, b = b"N", b""
                elif type(v) is bytes:
                    kind, b = b"B", v
                elif type(v) is str:
                    kind, b = b"T", v.encode()
                elif type(v) is float:
                    kind, b = b"F", struct.pack(">d", v)
                else:
                    kind, b = b"I", str(v).encode()
                h.update(kind + len(b).to_bytes(8, "big") + b)
        result[name] = (n, h.digest())
    return result


def setup(copy):
    web.setup(copy)
    with closing(auth.dbopen(copy)) as db:
        portal.init(db)
        integrity(db)
        need(
            db.execute("PRAGMA wal_checkpoint(TRUNCATE)").fetchone()[0] == 0,
            "Não foi possível consolidar o diário da cópia.",
        )
        return objects(db)


def readonly(path):
    # Usado somente nas cópias já fechadas, consolidadas e verificadas.
    need(
        not side(path, "-wal").exists() or side(path, "-wal").stat().st_size == 0,
        "A cópia ainda possui alterações pendentes.",
    )
    return sqlite3.connect(path.as_uri() + "?mode=ro&immutable=1", uri=True)


def sync(path):
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def save_report(folder, report):
    scratch = folder / "manifesto.tmp"
    with scratch.open("x", encoding="utf-8") as f:
        json.dump(report, f, ensure_ascii=False, indent=2)
        f.write("\n")
        f.flush()
        os.fsync(f.fileno())
    os.replace(scratch, folder / "manifesto.json")
    sync(folder)


def capture(source, backup, canonical_schema):
    committed = check_wal(source)
    with closing(sqlite3.connect(source)) as db:
        if committed:
            frames = db.execute("PRAGMA wal_checkpoint(PASSIVE)").fetchone()
            need(
                frames == (0, committed, committed),
                "O SQLite não reconheceu todos os registros confirmados no WAL.",
            )
        obs = objects(db)
        need(
            schema_id(obs) == BASE or obs == canonical_schema,
            "Estrutura não reconhecida como controle 0.1.1 ou destino atual. Nenhuma adaptação automática.",
        )
        need(
            all(canonical_schema.get(k) == v for k, v in obs.items()),
            "A revisão requer transformação não aditiva. Migração recusada.",
        )
        for name in ("saas_schema", "portal_schema"):
            need(
                db.execute(f"SELECT version FROM {name}").fetchall() == [(1,)],
                "Versão de origem incompatível.",
            )
        need(
            db.execute("SELECT count(*) FROM saas_settings WHERE id=1").fetchone()[0]
            == 1,
            "Configuração administrativa ausente.",
        )
        integrity(db)
        old = snapshot(db, tables(obs))
        with closing(sqlite3.connect(backup)) as out:
            db.backup(out)
            integrity(out)
    with closing(readonly(backup)) as out:
        integrity(out)
        need(
            objects(out) == obs and snapshot(out, tables(obs)) == old,
            "A cópia de segurança diverge da origem.",
        )
    sync(backup)
    return obs, old


def add_objects(db, stage, before, target):
    # Executa exclusivamente DDL gerado pela inicialização oficial em banco novo.
    # Não executa comandos extraídos do arquivo recebido nem usa executescript em transação.
    for kind in ("table", "index", "view", "trigger"):
        for name, (typ, ddl) in target.items():
            if name in before or typ != kind:
                continue
            db.execute(ddl)
            if typ == "table":
                src = stage.execute(f'SELECT rowid,* FROM "{name}" ORDER BY rowid')
                binds = ",".join("?" for _ in src.description)
                db.executemany(
                    f'INSERT INTO "{name}"(rowid,'
                    + ",".join('"' + x[0] + '"' for x in src.description[1:])
                    + f") VALUES({binds})",
                    src,
                )


def apply_atomic(
    path, stage_path, before, old, target, wanted, source_hash, backup, backup_hash
):
    ensure_closed(path)
    need(fingerprint(path)[0] == source_hash, "A origem mudou depois do ensaio.")
    need(
        read_hash([backup])[0] == backup_hash,
        "O backup foi alterado. Aplicação recusada.",
    )
    with (
        closing(readonly(stage_path)) as stage,
        closing(
            sqlite3.connect(
                path.as_uri() + "?mode=rw", uri=True, timeout=0, isolation_level=None
            )
        ) as db,
    ):
        db.execute("PRAGMA foreign_keys=ON")
        db.execute("PRAGMA synchronous=FULL")
        db.execute("PRAGMA locking_mode=EXCLUSIVE")
        db.execute("BEGIN EXCLUSIVE")
        try:
            need(
                objects(db) == before and snapshot(db, tables(before)) == old,
                "A base aberta diverge da cópia. Alterações canceladas.",
            )
            add_objects(db, stage, before, target)
            integrity(db)
            need(
                objects(db) == target and snapshot(db, tables(target)) == wanted,
                "A transação diverge do ensaio. Alterações canceladas.",
            )
            db.commit()
        except BaseException:
            db.rollback()
            raise
        integrity(db)
        need(
            objects(db) == target and snapshot(db, tables(target)) == wanted,
            "Divergência após confirmação. Não reinicie serviços antes da conferência.",
        )


def migrate(path, output, *, apply=False, stopped=False, expected=None):
    path = Path(path).absolute()
    folder = Path(output).absolute()
    need(path.resolve(strict=True) == path, "Use o caminho real do banco, sem links.")
    need(
        not apply or (stopped and expected and re.fullmatch("[0-9a-f]{64}", expected)),
        "Aplicar exige --stopped e --expect-sha256 com o hash do ensaio.",
    )
    need(
        apply or (not stopped and not expected),
        "Para simular, omita os parâmetros de aplicação.",
    )
    if apply:
        ensure_closed(path)
    source_hash, sizes = fingerprint(path)
    need(
        not apply or source_hash == expected,
        "O hash de origem não coincide com o ensaio.",
    )
    need(
        folder.parent.resolve(strict=True) == folder.parent
        and folder not in [side(path, x) for x in ("-wal", "-shm", "-journal")],
        "Escolha uma pasta nova em diretório privado existente.",
    )
    need(
        shutil.disk_usage(folder.parent).free >= sum(sizes) * 5 + 8 * 1024**2,
        "Espaço insuficiente para ensaio e backup.",
    )
    try:
        folder.mkdir(mode=0o700)
    except FileExistsError:
        raise MigrationError(
            "Escolha uma pasta nova. Cópias existentes são preservadas."
        ) from None
    sync(folder.parent)
    backup = folder / "antes.sqlite"
    prepared = folder / "ensaiado.sqlite"
    with tempfile.TemporaryDirectory(dir=folder) as tmp:
        ref = setup(Path(tmp) / "referencia.sqlite")
        raw = Path(tmp) / "origem.sqlite"
        need(
            read_hash(source_files(path), raw)
            == (source_hash, sizes)
            == fingerprint(path),
            "A origem mudou durante a captura. Repita o ensaio.",
        )
        before, old = capture(raw, backup, ref)
    backup.chmod(0o600)
    shutil.copyfile(backup, prepared)
    prepared.chmod(0o600)
    target = setup(prepared)
    need(target == ref, "Estrutura da cópia incompatível com a versão instalada.")
    with closing(readonly(prepared)) as db:
        integrity(db)
        wanted = snapshot(db, tables(target))
        need(
            all(wanted[k] == v for k, v in old.items()),
            "O ensaio modificaria registros existentes. Aplicação bloqueada.",
        )
    sync(prepared)
    need(
        fingerprint(path) == (source_hash, sizes),
        "A origem mudou durante o ensaio. Repita em uma base parada.",
    )
    report = {
        "status": "ensaio_verificado",
        "origem_sha256": source_hash,
        "banco_bytes": sizes[0],
        "wal_bytes": sum(sizes[1:]),
        "backup_sha256": read_hash([backup])[0],
        "ensaio_sha256": read_hash([prepared])[0],
        "tabelas_preservadas": len(old),
        "linhas_preservadas": sum(v[0] for v in old.values()),
        "tabelas_adicionais": sorted(set(wanted) - set(old)),
        "fila_pb_apos_ensaio": wanted.get("pb_outbox", (0,))[0],
    }
    save_report(folder, report)
    if apply:
        report["status"] = "aplicacao_sem_confirmacao_final"
        save_report(folder, report)
        apply_atomic(
            path,
            prepared,
            before,
            old,
            target,
            wanted,
            source_hash,
            backup,
            report["backup_sha256"],
        )
        report["status"] = (
            "aplicado_e_verificado" if before != target else "ja_atual_verificado"
        )
        report["resultado_sha256"] = fingerprint(path)[0]
        save_report(folder, report)
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", required=True, type=Path)
    parser.add_argument(
        "--output",
        required=True,
        type=Path,
        help="Pasta privada nova para o ensaio e o backup.",
    )
    parser.add_argument(
        "--apply", action="store_true", help="Aplicar a migração local além de ensaiar."
    )
    parser.add_argument(
        "--stopped",
        action="store_true",
        help="Confirmo que todos os serviços que usam a base estão parados.",
    )
    parser.add_argument(
        "--expect-sha256", help="origem_sha256 mostrado pelo ensaio offline."
    )
    args = parser.parse_args()
    os.umask(0o077)
    try:
        need(
            os.geteuid() != 0,
            "Use a conta do serviço, sem privilégios administrativos.",
        )
        result = migrate(
            args.db,
            args.output,
            apply=args.apply,
            stopped=args.stopped,
            expected=args.expect_sha256,
        )
    except MigrationError as exc:
        print(str(exc), file=sys.stderr)
        return 2
    except (OSError, sqlite3.Error, ValueError, TypeError, RuntimeError, KeyError):
        print(
            "Não houve confirmação final. Mantenha os serviços parados e confira a origem e o manifesto antes de prosseguir.",
            file=sys.stderr,
        )
        return 2
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
