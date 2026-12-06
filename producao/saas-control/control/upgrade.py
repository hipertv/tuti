"""Distribuição assinada de interfaces e módulos de aplicação. O instalador permanece local."""

from __future__ import annotations

import argparse
import contextlib
import datetime as dt
import fcntl
import hashlib
import io
import http.client
from urllib.parse import urlsplit
import json
import os
import re
import shutil
import sqlite3
import stat
import tempfile
import time
import uuid
import zipfile
from html.parser import HTMLParser
from pathlib import Path

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import (
    Ed25519PrivateKey,
    Ed25519PublicKey,
)

MAX_ARCHIVE = 32 * 1024 * 1024
MAX_FILE = 12 * 1024 * 1024
MAX_FILES = 512
MAX_MANIFEST = 128 * 1024
PRODUCT = "gestor-superadmin-static-v2"
FORMAT = 2
HISTORY_ENV = "GESTOR_UPGRADE_HISTORY"
INDEX = "history_by_version_v1"
IMPACT = "Substitui a interface do Superadmin. Migrações afetam apenas o catálogo de versões. Sem reinício de serviços ou alteração comercial."
PUBLIC = {"index.html", "app.js", "styles.css"}
EMPTY = "0.0.0"
SUITE = "gestor-web-suite-v2"
SUITE_IMPACT = (
    "Troca a interface administrativa, o portal vinculado a current/portal e a cópia de homologação "
    "do React em current/gestor. Sem promoção do PocketBase, alteração de saldo ou reinício. "
    "Somente migrações locais enumeradas do catálogo."
)
FULL = "gestor-full-suite-v3"
FULL_IMPACT = (
    "Atualiza as interfaces e os módulos Python das APIs administrativa e comercial. "
    "Aplica um índice aditivo de pedidos. Preserva os dados, o instalador, as dependências "
    "e os serviços externos. Exige os dois serviços preparados para o formato 3."
)
BASE_022 = frozenset(
    "ai auth business clients content invites notify payment pb_sync portal profile saas web".split()
)
REQUIRED_MODULES = BASE_022 | {"xui_renewal_dates"}
MODULES = REQUIRED_MODULES | {"reseller_credentials"}
REQUIRED_RUNTIME = frozenset("runtime/" + name + ".py" for name in REQUIRED_MODULES)
RUNTIME = frozenset("runtime/" + name + ".py" for name in MODULES)
ORDER_INDEX = "portal_orders_company_time_v1"
CONTRACT = {"api": 1, "python": "3.12", "schema": 1, "migrations": [ORDER_INDEX]}


def compatible_runtime():
    import sys
    from importlib.metadata import version

    # Contrato 1 do hospedeiro. Alterar dependências requer uma revisão do hospedeiro.
    pins = {
        "cryptography": "50.0.0",
        "fastapi": "0.141.1",
        "uvicorn": "0.52.1",
        "httpx": "0.28.1",
        "Pillow": "13.0.0",
    }
    _need(
        sys.version_info[:2] == (3, 12)
        and all(version(k) == v for k, v in pins.items()),
        "Ambiente Python incompatível com o contrato 1. Confira requirements-control.txt.",
    )


def runtime_files(directory):
    base = Path(directory)
    _need(base.is_dir() and not base.is_symlink())
    return {
        name: _read(base / Path(name).name)
        for name in sorted(RUNTIME)
        if name in REQUIRED_RUNTIME
        or (base / Path(name).name).exists()
        or (base / Path(name).name).is_symlink()
    }


def _member(path):
    return path if path in RUNTIME else "public/" + _name(path)


def suite(files):
    return any("/" in name for name in files)


class UpgradeError(Exception):
    """Apenas mensagens fixas são devolvidas ao painel."""


def _need(ok, msg="Pacote inválido ou incompatível."):
    if not ok:
        raise UpgradeError(msg)


def _digest(data):
    return hashlib.sha256(data).hexdigest()


def _file_hash(p):
    with p.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def _json(obj):
    return json.dumps(
        obj, sort_keys=True, ensure_ascii=False, separators=(",", ":")
    ).encode()


def _version(v):
    _need(
        isinstance(v, str)
        and re.fullmatch(r"(?:0|[1-9][0-9]{0,5})(?:\.(?:0|[1-9][0-9]{0,5})){2}", v)
    )
    return tuple(map(int, v.split(".")))


def _name(path):
    _need(
        path in PUBLIC
        or re.fullmatch(
            r"(?:portal|gestor)/(?:index[.]html|assets/[A-Za-z0-9_-]{1,160}[.](?:js|css|woff2|png|webp))",
            path,
        )
        or path in ("gestor/og-image.png", "gestor/favicon.ico", "gestor/skip.png"),
        "Arquivo fora da distribuição web.",
    )
    return path


class _Build(HTMLParser):
    def __init__(self, prefix, files):
        super().__init__()
        self.prefix, self.files, self.module = prefix, files, False

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        _need(tag not in ("base", "iframe", "object", "embed"))
        if tag in ("link", "script", "img", "source"):
            url = a.get("href" if tag == "link" else "src", "")
            if self.prefix == "portal" and url.startswith(("./assets/", "assets/")):
                url = "/" + url.removeprefix("./")
            _need(
                url.startswith("/") and self.prefix + url in self.files,
                "Dependência do build ausente.",
            )
            if tag == "script":
                _need(a.get("type") == "module" and url.endswith(".js"))
                self.module = True


class _HTML(HTMLParser):
    def __init__(self, files):
        super().__init__()
        self.files, self.head, self.body, self.script = files, False, False, False

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        _need(tag not in ("base", "iframe", "object", "embed"))
        self.head |= tag == "head"
        self.body |= tag == "body"
        self.script |= tag == "script" and a.get("src") in ("app.js", "./app.js")
        if tag in ("link", "script", "img", "source"):
            target = a.get("href" if tag == "link" else "src")
            if target:
                _need(
                    target.removeprefix("./") in self.files,
                    "Dependência local ausente no pacote.",
                )


def _check_html(files):
    if suite(files):
        for prefix in ("gestor", "portal"):
            parser = _Build(prefix, files)
            parser.feed(files[prefix + "/index.html"].decode("utf-8"))
            parser.close()
            _need(parser.module, "Build React incompleto.")
    parser = _HTML(files)
    _need(files["index.html"].count(b"<head>") == 1)
    parser.feed(files["index.html"].decode("utf-8"))
    parser.close()
    _need(
        parser.head and parser.body and parser.script, "Página de entrada incompleta."
    )


def _zip(raw, sig, files):
    # Um único formato canônico sem compressão torna os limites de leitura verificáveis.
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", allowZip64=False) as z:
        for name, content in [("manifest.json", raw), ("manifest.sig", sig)] + [
            ((k if k in RUNTIME else "public/" + k), files[k]) for k in sorted(files)
        ]:
            info = zipfile.ZipInfo(name, (1980, 1, 1, 0, 0, 0))
            info.create_system = 3
            info.external_attr = (stat.S_IFREG | 0o444) << 16
            z.writestr(info, content)
    return out.getvalue()


def _verify(data, key, *, historical=False):
    try:
        _need(isinstance(data, bytes) and 22 <= len(data) <= MAX_ARCHIVE)
        # Rejeitar antes de alocar a lista de entradas de um ZIP grande.
        import struct

        sig, disk, start, n, total, size, off, comment = struct.unpack(
            "<4s4H2LH", data[-22:]
        )
        _need(
            sig == b"PK\x05\x06"
            and disk == start == comment == 0
            and n == total
            and 3 <= n <= MAX_FILES + 2
            and size <= 160000
            and off + size == len(data) - 22
        )
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            entries = z.infolist()
            _need(
                len(entries) == n
                and [i.filename for i in entries[:2]]
                == ["manifest.json", "manifest.sig"]
            )
            _need(entries[0].file_size <= MAX_MANIFEST and entries[1].file_size == 64)
            _need(sum(i.file_size for i in entries) <= MAX_ARCHIVE)
            for item in entries:
                _need(
                    item.filename == item.orig_filename
                    and not item.flag_bits
                    and item.compress_type == zipfile.ZIP_STORED
                    and 0 < item.file_size == item.compress_size <= MAX_FILE
                    and stat.S_ISREG(item.external_attr >> 16)
                )
            raw, signature = z.read(entries[0]), z.read(entries[1])
            key.verify(signature, raw)
            m = json.loads(raw)
            full = m.get("format") == 3
            _need(
                _json(m) == raw
                and set(m)
                == ({"runtime"} if full else set())
                | {
                    "product",
                    "format",
                    "version",
                    "minimum",
                    "notes",
                    "files",
                    "migrations",
                    "impact",
                }
            )
            _need(type(m["format"]) is int)
            if full:
                expected = FULL
                _need(
                    _json(m["runtime"]) == _json(CONTRACT)
                    and REQUIRED_RUNTIME <= set(m["files"]),
                    "Contrato de backend ou conjunto de módulos incompatível.",
                )
            elif historical and m["format"] == 1:
                expected = (
                    "gestor-web-suite-v1"
                    if suite(m["files"])
                    else "gestor-superadmin-static"
                )
            else:
                _need(
                    m["format"] == FORMAT, "O backend exige um pacote no formato atual."
                )
                expected = SUITE if suite(m["files"]) else PRODUCT
            _need(m["product"] == expected)
            _need(
                m["impact"]
                == (
                    FULL_IMPACT
                    if full
                    else SUITE_IMPACT
                    if suite(m["files"])
                    else IMPACT
                )
                and _version(m["version"]) > _version(m["minimum"])
            )
            _need(
                isinstance(m["notes"], str)
                and m["notes"].strip()
                and len(m["notes"]) <= 3000
            )
            _need(m["migrations"] in ([], [INDEX]))
            hashes = m["files"]
            _need(
                isinstance(hashes, dict)
                and "index.html" in hashes
                and len(hashes) == n - 2
            )
            _need(len({p.lower() for p in hashes}) == len(hashes))
            files = {}
            for item, path in zip(entries[2:], sorted(hashes)):
                _need(not path.startswith("runtime/") or path in RUNTIME)
                _need((full or path not in RUNTIME) and item.filename == _member(path))
                content = z.read(item)
                _need(
                    _digest(content) == hashes[path],
                    "Integridade do arquivo não confirmada.",
                )
                if path in RUNTIME:
                    compile(content.decode("utf-8"), path, "exec", dont_inherit=True)
                files[path] = content
            _need(_zip(raw, signature, files) == data)
            _check_html(files)
            return m, files
    except UpgradeError:
        raise
    except Exception:
        raise UpgradeError("Assinatura, estrutura ou conteúdo inválido.") from None


def pack(source, private_key, version, minimum, notes, migrations=(), backend=None):
    """Assinatura offline. A chave PEM fica apenas na estação do responsável pela versão."""
    src = Path(source)
    _need(src.is_dir() and not src.is_symlink())
    key = private_key
    if not isinstance(key, Ed25519PrivateKey):
        keypath = Path(private_key)
        _need(not keypath.resolve().is_relative_to(src.resolve()))
        key = serialization.load_pem_private_key(keypath.read_bytes(), password=None)
    _need(isinstance(key, Ed25519PrivateKey))
    files, total = {}, 0
    for path in sorted(src.rglob("*")):
        _need(not path.is_symlink())
        if path.is_dir():
            continue
        _need(path.is_file() and path.stat().st_size <= MAX_FILE)
        total += path.stat().st_size
        _need(total <= MAX_ARCHIVE and len(files) < MAX_FILES)
        files[_name(path.relative_to(src).as_posix())] = path.read_bytes()
    if backend is not None:
        files.update(runtime_files(backend))
    manifest = dict(
        product=SUITE if suite(files) else PRODUCT,
        format=FORMAT,
        version=version,
        minimum=minimum,
        notes=notes,
        migrations=list(migrations),
        impact=SUITE_IMPACT if suite(files) else IMPACT,
        files={p: _digest(b) for p, b in files.items()},
    )
    if backend is not None:
        manifest.update(product=FULL, format=3, impact=FULL_IMPACT, runtime=CONTRACT)
    raw = _json(manifest)
    data = _zip(raw, key.sign(raw), files)
    _verify(data, key.public_key())
    return data


def _sync(directory):
    fd = os.open(directory, os.O_RDONLY | os.O_DIRECTORY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def _write(path, content, mode=0o600):
    with path.open("xb") as f:
        os.fchmod(f.fileno(), mode)
        f.write(content)
        f.flush()
        os.fsync(f.fileno())


def _regular(p):
    _need(p.is_file() and not p.is_symlink(), "Arquivo local indisponível.")


def _read(p):
    _regular(p)
    _need(p.stat().st_size <= MAX_ARCHIVE)
    return p.read_bytes()


def _check_db(con):
    _need(
        con.execute("PRAGMA integrity_check").fetchall() == [("ok",)],
        "Banco inconsistente.",
    )


def _snapshot(src, dest):
    _regular(src)
    until = time.monotonic() + 30

    def progress(status, remaining, total):
        _need(time.monotonic() < until, "Tempo de backup excedido.")

    with (
        contextlib.closing(
            sqlite3.connect(src.as_uri() + "?mode=ro", uri=True)
        ) as original,
        contextlib.closing(sqlite3.connect(dest)) as copy,
    ):
        original.backup(copy, pages=256, progress=progress, sleep=0.05)
        _check_db(copy)
        copy.execute("PRAGMA journal_mode=DELETE")
    os.chmod(dest, 0o600)
    with dest.open("rb") as f:
        os.fsync(f.fileno())


def _now():
    return dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")


def _space(root, size):
    _need(
        shutil.disk_usage(root).free >= size + 16 * 1024 * 1024,
        "Espaço insuficiente para cópia e instalação.",
    )


def _hash_id(value):
    _need(isinstance(value, str) and re.fullmatch("[0-9a-f]{64}", value))
    return value


def _outside(path, *areas):
    _regular(path)
    _need(
        not path.stat().st_mode & 0o022
        and all(not path.resolve().is_relative_to(area.resolve()) for area in areas),
        "Referência de confiança fora das condições permitidas.",
    )


def _history_path(*areas):
    configured = os.environ.get(HISTORY_ENV, "")
    if not configured:
        return None
    path = Path(configured)
    _need(
        path.is_absolute() and path.resolve() == path,
        "Informe um caminho absoluto direto para a confiança histórica.",
    )
    _outside(path, *areas)
    _need(path.stat().st_size <= 262144, "Mapa de confiança histórica excessivo.")
    return path


def _historical_keys(*areas):
    """Configuração externa do operador. Não usa arquivos do pacote ou da cópia."""
    path = _history_path(*areas)
    if path is None:
        return {}

    def unique(items):
        result = dict(items)
        _need(len(result) == len(items), "Identificador histórico repetido.")
        return result

    try:
        entries = json.loads(_read(path), object_pairs_hook=unique)
        _need(isinstance(entries, dict) and len(entries) <= 512)
        trusted = {}
        for digest, pem in entries.items():
            _hash_id(digest)
            _need(isinstance(pem, str))
            public = serialization.load_pem_public_key(pem.encode("ascii"))
            _need(isinstance(public, Ed25519PublicKey))
            canonical = public.public_bytes(
                serialization.Encoding.PEM,
                serialization.PublicFormat.SubjectPublicKeyInfo,
            ).decode("ascii")
            _need(pem.strip().replace("\r\n", "\n") == canonical.strip())
            trusted[digest] = public
        return trusted
    except UpgradeError:
        raise
    except Exception:
        raise UpgradeError("Mapa de confiança histórica inválido.") from None


def _copy_verified(src, dst):
    _regular(src)
    shutil.copyfile(src, dst)
    os.chmod(dst, 0o600)
    with dst.open("rb") as f:
        os.fsync(f.fileno())
    _need(_file_hash(src) == _file_hash(dst), "Cópia inconsistente.")


class Updater:
    """Um único diretório privado por instalação. Apenas o serviço atualizador tem escrita."""

    def __init__(self, root, public_key, health=None, db_path=None, *, backend=False):
        self.root = Path(root).resolve()
        self.health = health
        self.backend = backend
        self.runtime = self.root / "runtime"
        self.pause = self.root / "activating"
        self.db = Path(db_path).absolute() if db_path is not None else None
        self.catalog = self.root / "catalog.sqlite"
        self.current = self.root / "current"
        self.releases = self.root / "releases"
        self.archives = self.root / "packages"
        self.snapshots = self.root / "backups"
        try:
            keyfile = Path(public_key)
            _outside(keyfile, self.root)
            self._history_keys = _historical_keys(self.root)
            pem = keyfile.read_bytes()
            self.key_sha256 = _digest(pem)
            self.key = serialization.load_pem_public_key(pem)
            _need(isinstance(self.key, Ed25519PublicKey))
            self.root.mkdir(mode=0o750, parents=True, exist_ok=True)
            _need(
                not self.root.stat().st_mode & 0o022,
                "Diretório do atualizador exige escrita exclusiva.",
            )
            for d, mode in [
                (self.releases, 0o755),
                (self.archives, 0o700),
                (self.snapshots, 0o700),
            ]:
                d.mkdir(mode=mode, exist_ok=True)
                _need(not d.is_symlink() and not d.stat().st_mode & 0o022)
            if backend:
                self.runtime.mkdir(mode=0o750, exist_ok=True)
                _need(
                    not self.runtime.is_symlink()
                    and not self.runtime.stat().st_mode & 0o027
                )
            with self._lock() as c:
                c.executescript("""
                    CREATE TABLE IF NOT EXISTS state (
                        id INTEGER PRIMARY KEY CHECK(id=1), active TEXT, previous TEXT,
                        pending TEXT, version TEXT NOT NULL, previous_version TEXT);
                    INSERT OR IGNORE INTO state VALUES(1,NULL,NULL,NULL,'0.0.0',NULL);
                    CREATE TABLE IF NOT EXISTS history (
                        id INTEGER PRIMARY KEY, at TEXT, action TEXT, version TEXT, result TEXT, detail TEXT);
                    CREATE TABLE IF NOT EXISTS snapshots (
                        name TEXT PRIMARY KEY, digest TEXT NOT NULL);
                """)
                os.chmod(self.catalog, 0o600)
                if backend:
                    for h in self._state(c)[:2]:
                        if h:
                            self._share(h)
        except UpgradeError:
            raise
        except Exception:
            raise UpgradeError("Falha ao abrir a chave ou o catálogo local.") from None

    @contextlib.contextmanager
    def _lock(self):
        with (self.root / "worker.lock").open("ab") as f:
            fcntl.flock(f.fileno(), fcntl.LOCK_EX)
            with contextlib.closing(sqlite3.connect(self.catalog)) as c:
                c.execute("PRAGMA synchronous=FULL")
                yield c

    @staticmethod
    def _event(c, action, v, result, detail):
        c.execute(
            "INSERT INTO history(at,action,version,result,detail) VALUES(?,?,?,?,?)",
            (_now(), action, v, result, detail),
        )

    @staticmethod
    def _state(c):
        return c.execute(
            "SELECT active,previous,pending,version,previous_version FROM state WHERE id=1"
        ).fetchone()

    def _status(self, c):
        active, previous, pending, v, pv = self._state(c)
        history = [
            dict(zip(("at", "action", "version", "result", "detail"), row))
            for row in c.execute(
                "SELECT at,action,version,result,detail FROM history ORDER BY id DESC LIMIT 100"
            )
        ]
        copies = [
            r[0]
            for r in c.execute(
                "SELECT name FROM snapshots ORDER BY rowid DESC LIMIT 100"
            )
        ]
        return dict(
            version=v,
            sha256=active,
            history=history,
            backups=copies,
            previous=pv,
            pending=pending is not None,
            control_backup=self.db is not None,
            backend_enabled=self.backend,
            key_sha256=self.key_sha256,
            backend_active=bool(active and self._load(active)[0]["product"] == FULL),
        )

    def status(self):
        try:
            with contextlib.closing(
                sqlite3.connect(self.catalog.as_uri() + "?mode=ro", uri=True)
            ) as c:
                return self._status(c)
        except Exception:
            raise UpgradeError("Histórico indisponível.") from None

    def _run(self, action, fn):
        try:
            with self._lock() as c:
                try:
                    return fn(c)
                except Exception:
                    c.rollback()
                    with c:
                        self._event(
                            c,
                            action,
                            self._state(c)[3],
                            "erro",
                            "Operação não concluída. Consulte a versão e a recuperação pendente.",
                        )
                    raise
        except UpgradeError:
            raise
        except Exception:
            raise UpgradeError(
                "Operação interrompida. Confira o histórico e o armazenamento."
            ) from None

    def _archive(self, h):
        return self.archives / (_hash_id(h) + ".zip")

    def _verify_existing(self, raw, h):
        # Exclusivo do catálogo ou do manifesto de recuperação conferido pelo operador.
        _need(_digest(raw) == _hash_id(h), "Distribuição armazenada divergente.")
        pinned = self._history_keys.get(h)
        if pinned is not None:
            return _verify(raw, pinned, historical=True)
        return _verify(raw, self.key)

    def _load(self, h):
        raw = _read(self._archive(h))
        return self._verify_existing(raw, h)

    def _share(self, h):
        # Os serviços podem ler apenas uma cópia do pacote assinado. Nunca o catálogo ou backups.
        raw = _read(self._archive(h))
        self._verify_existing(raw, h)
        target = self.runtime / (h + ".zip")
        if target.exists():
            _need(_read(target) == raw)
            return
        with tempfile.TemporaryDirectory(dir=self.runtime) as tmp:
            p = Path(tmp) / "suite"
            _write(p, raw, 0o440)
            os.replace(p, target)
            _sync(self.runtime)

    def _assert_release(self, h):
        m, files = self._load(h)
        files = {n: b for n, b in files.items() if n not in RUNTIME}
        d = self.releases / h
        _need(d.is_dir() and not d.is_symlink())
        actual = set()
        for p in d.rglob("*"):
            _need(not p.is_symlink())
            if not p.is_dir():
                name = p.relative_to(d).as_posix()
                _need(
                    name in files and _read(p) == files[name],
                    "Distribuição local inconsistente.",
                )
                actual.add(name)
        _need(actual == set(files))
        return m

    def _stage(self, raw):
        # A instalação sempre verifica a chave atual e o formato atual, mesmo com hash fixado.
        _, files = _verify(raw, self.key)
        return self._materialize(raw, _digest(raw), files)

    def _restore_stage(self, raw, h):
        _, files = self._verify_existing(raw, h)
        return self._materialize(raw, h, files)

    def _materialize(self, raw, h, files):
        dst = self.releases / h
        with tempfile.TemporaryDirectory(dir=self.root) as tmp:
            base = Path(tmp)
            archive = self._archive(h)
            if not archive.exists():
                _write(base / "package", raw)
                os.replace(base / "package", archive)
                _sync(self.archives)
            if not dst.exists():
                d = base / "public"
                d.mkdir()
                for name, data in files.items():
                    if name in RUNTIME:
                        continue
                    p = d / name
                    p.parent.mkdir(parents=True, exist_ok=True)
                    _write(p, data, 0o444)
                for sub in reversed([d] + [p for p in d.rglob("*") if p.is_dir()]):
                    _sync(sub)
                    if sub != d:
                        sub.chmod(0o555)
                os.replace(d, dst)
                dst.chmod(0o555)
                _sync(self.releases)
        self._assert_release(h)
        if self.backend:
            self._share(h)
        return h

    def _link(self, h):
        if h:
            _need(
                self.current.is_symlink()
                and os.readlink(self.current) == "releases/" + h,
                "Ponteiro ativo inconsistente. Verifique a recuperação.",
            )
        else:
            _need(
                not os.path.lexists(self.current),
                "Já existe uma distribuição externa nesta raiz.",
            )

    def _switch(self, h):
        if h:
            tmp = self.root / (".switch-" + uuid.uuid4().hex)
            tmp.symlink_to("releases/" + _hash_id(h))
            os.replace(tmp, self.current)
        elif self.current.is_symlink():
            self.current.unlink()
        _sync(self.root)
        self._link(h)

    def _ready(self, c):
        active, prev, pending, v, pv = self._state(c)
        _need(pending is None, "Resolva a recuperação pendente antes de continuar.")
        self._link(active)
        if active:
            _need(self._assert_release(active)["version"] == v)
        return active, prev, v, pv

    def _preview(self, c, data):
        active, prev, v, pv = self._ready(c)
        m, files = _verify(data, self.key)
        _need(
            _version(m["minimum"]) <= _version(v) < _version(m["version"]),
            "Versão incompatível, repetida ou inferior à ativa.",
        )
        if active:
            _need(
                not suite(self._assert_release(active)["files"]) or suite(files),
                "A versão deve incluir os dois builds React.",
            )
        full = m["product"] == FULL
        if full:
            import sys

            _need(
                self.backend and sys.version_info[:2] == (3, 12),
                "Prepare a central para o formato 3 com Python 3.12 antes da importação.",
            )
            compatible_runtime()
            if self.db is not None:
                self._orders(False)
        elif active:
            _need(
                self._load(active)[0]["product"] != FULL,
                "Uma atualização web isolada retiraria o backend ativo.",
            )
        return dict(
            m,
            sha256=_digest(data),
            files=sorted(files),
            size=sum(map(len, files.values())),
            backend_files=len(set(files) & RUNTIME) if full else 0,
            backend_migrations=[ORDER_INDEX] if full else [],
        )

    def _orders(self, apply):
        _need(
            self.db is not None, "O backend exige o banco administrativo inicializado."
        )
        _regular(self.db)
        with (
            contextlib.closing(
                sqlite3.connect(self.db.as_uri() + "?mode=rw", uri=True, timeout=6)
            ) as db,
            db,
        ):
            _need(
                db.execute("SELECT version FROM saas_schema").fetchall() == [(1,)],
                "Esquema comercial incompatível.",
            )
            db.execute(
                "SELECT company_id,created_at,id,mode,status,amount_cents FROM portal_orders LIMIT 0"
            )
            sql = (
                "CREATE INDEX "
                + ORDER_INDEX
                + " ON portal_orders(company_id,created_at DESC,id DESC)"
            )
            existing = db.execute(
                "SELECT sql FROM sqlite_master WHERE name=?", (ORDER_INDEX,)
            ).fetchone()
            _need(
                existing is None or existing == (sql,),
                "Índice de pedidos incompatível.",
            )
            if apply and not existing:
                db.execute("BEGIN IMMEDIATE")
                db.execute(sql)
                _check_db(db)

    def _pause(self):
        if self.backend and not self.pause.exists():
            _write(self.pause, b"1", 0o440)
            _sync(self.root)

    def _resume(self):
        if self.backend:
            self.pause.unlink(missing_ok=True)
            _sync(self.root)

    def preview(self, data):
        return self._run("preview", lambda c: self._preview(c, data))

    def _backup(self, c, extra=0):
        active, prev, v, pv = self._ready(c)
        sources = {"catalog.sqlite": self.catalog}
        if self.db:
            sources["control.sqlite"] = self.db
        if (self.root / "jobs.sqlite").exists():
            sources["jobs.sqlite"] = self.root / "jobs.sqlite"
        packages = {h + ".zip": self._archive(h) for h in (active, prev) if h}
        size = sum(p.stat().st_size for p in packages.values())
        for p in sources.values():
            _regular(p)
            size += p.stat().st_size
            wal = Path(str(p) + "-wal")
            if wal.exists():
                size += wal.stat().st_size
        _space(self.root, 2 * size + extra)
        name = (
            dt.datetime.now(dt.timezone.utc).strftime("%Y%m%dT%H%M%SZ-")
            + uuid.uuid4().hex[:16]
        )
        with tempfile.TemporaryDirectory(dir=self.snapshots) as tmp:
            d = Path(tmp) / "copy"
            d.mkdir(mode=0o700)
            for n, p in sources.items():
                _snapshot(p, d / n)
            for n, p in packages.items():
                self._load(n[:-4])
                _copy_verified(p, d / n)
            hashes = {p.name: _file_hash(p) for p in d.iterdir()}
            raw = _json(hashes)
            _write(d / "checksums.json", raw)
            _sync(d)
            os.replace(d, self.snapshots / name)
            _sync(self.snapshots)
        with c:
            c.execute("INSERT INTO snapshots VALUES(?,?)", (name, _digest(raw)))
            self._event(c, "backup", v, "ok", name)
        return name

    def backup(self):
        def run(c):
            self._backup(c)
            return self._status(c)

        return self._run("backup", run)

    def _health(self, h):
        self._link(h)
        if h:
            self._assert_release(h)
            if self.health is not None:
                _need(
                    self.health(self.releases / h), "Verificação da aplicação falhou."
                )

    @staticmethod
    def _migrate(c, migrations):
        # Conjunto desejado da versão. Nenhuma instrução SQL vem do pacote.
        if migrations == [INDEX]:
            c.execute(
                "CREATE INDEX IF NOT EXISTS history_by_version_v1 ON history(version,id)"
            )
        else:
            c.execute("DROP INDEX IF EXISTS history_by_version_v1")
        _check_db(c)

    def _recover(self, c):
        active, prev, pending, v, pv = self._state(c)
        _need(pending is not None, "Não há operação pendente.")
        if active:
            self._assert_release(active)
        self._switch(active)
        self._health(active)
        with c:
            c.execute("UPDATE state SET pending=NULL WHERE id=1")
            self._event(
                c,
                "recover",
                v,
                "ok",
                "Estado confirmado anterior recuperado. Dados comerciais preservados.",
            )
        self._resume()

    def recover(self):
        def run(c):
            self._recover(c)
            return self._status(c)

        return self._run("recover", run)

    def _promote(self, c, h, action):
        old, prev, v, pv = self._ready(c)
        target = self._assert_release(h)
        version = target["version"]
        with c:
            c.execute("UPDATE state SET pending=? WHERE id=1", (h,))
            self._event(
                c, action, version, "iniciado", "Cópia verificada. Troca em andamento."
            )
        try:
            self._pause()
            if target["product"] == FULL:
                _need(self.backend)
                self._orders(True)
            with c:
                c.execute("BEGIN IMMEDIATE")
                self._migrate(c, target["migrations"])
                self._switch(h)
                self._health(h)
                retain = old if action == "install" else None
                c.execute(
                    "UPDATE state SET active=?,previous=?,pending=NULL,version=?,previous_version=? WHERE id=1",
                    (h, retain, version, v if retain else None),
                )
                self._event(
                    c,
                    action,
                    version,
                    "ok",
                    "Arquivos e catálogo verificados."
                    + (
                        " Verificação adicional aprovada."
                        if self.health
                        else " Sem verificação HTTP configurada."
                    ),
                )
        except Exception:
            c.rollback()
            try:
                self._recover(c)
            except Exception:
                raise UpgradeError(
                    "Falha na promoção e na confirmação da recuperação. Instalações bloqueadas."
                ) from None
            raise UpgradeError(
                "Promoção interrompida. Estado anterior recuperado."
            ) from None
        self._resume()
        return self._status(c)

    def install(self, data, expected_sha256):
        def run(c):
            _need(
                _digest(data) == expected_sha256,
                "O arquivo difere da prévia confirmada.",
            )
            self._preview(c, data)
            self._backup(c, (5 if self.backend else 3) * len(data))
            return self._promote(c, self._stage(data), "install")

        return self._run("install", run)

    def rollback(self):
        def run(c):
            active, prev, v, pv = self._ready(c)
            _need(
                prev and self._assert_release(prev)["version"] == pv,
                "Sem versão anterior verificada.",
            )
            self._backup(c)
            return self._promote(c, prev, "rollback")

        return self._run("rollback", run)

    def restore_copy(self, name, destination):
        """Somente operação local. Materializa uma cópia em diretório novo, sem substituir dados."""

        def run(c):
            _need(re.fullmatch(r"[0-9]{8}T[0-9]{6}Z-[a-f0-9]{16}", name))
            row = c.execute(
                "SELECT digest FROM snapshots WHERE name=?", (name,)
            ).fetchone()
            _need(row, "Cópia não registrada.")
            return _restore(self.snapshots / name, row[0], Path(destination), self.key)

        return self._run("restore_copy", run)


def _restore(source, checksum, destination, key):
    """Também aceita catálogo perdido se o operador tiver guardado o digest fora da máquina."""
    _need(
        source.is_dir() and not source.is_symlink() and not os.path.lexists(destination)
    )
    _history_path(source, destination)
    raw = _read(source / "checksums.json")
    _need(_digest(raw) == checksum, "Manifesto de backup divergente.")
    hashes = json.loads(raw)
    _need(isinstance(hashes, dict) and "catalog.sqlite" in hashes and len(hashes) <= 5)
    for name, digest in hashes.items():
        _need(
            name in ("control.sqlite", "catalog.sqlite", "jobs.sqlite")
            or re.fullmatch("[0-9a-f]{64}\\.zip", name)
        )
        _regular(source / name)
        _need(_file_hash(source / name) == digest, "Cópia de segurança divergente.")
    with tempfile.TemporaryDirectory(dir=destination.parent) as tmp:
        d = Path(tmp) / "recovered"
        d.mkdir(mode=0o700)
        for n in ("control.sqlite", "catalog.sqlite", "jobs.sqlite"):
            if n in hashes:
                _copy_verified(source / n, d / n)
                with contextlib.closing(sqlite3.connect(d / n)) as c:
                    _check_db(c)
                    if n == "catalog.sqlite":
                        active, prev, pending, v, pv = Updater._state(c)
                        _need(pending is None)
                        # O histórico permanece, mas os backups mais antigos não acompanham a cópia.
                        with c:
                            c.execute("DELETE FROM snapshots")
        pub = Path(tmp) / "verify.pem"
        _write(
            pub,
            key.public_bytes(
                serialization.Encoding.PEM,
                serialization.PublicFormat.SubjectPublicKeyInfo,
            ),
        )
        restored = Updater(d, pub)
        for h, version in [(active, v), (prev, pv)]:
            if h:
                n = _hash_id(h) + ".zip"
                _need(
                    n in hashes
                    and hashes[n] == h
                    and restored._restore_stage(_read(source / n), h) == h
                )
                _need(restored._assert_release(h)["version"] == version)
        restored._switch(active)
        restored._health(active)
        _sync(d)
        _need(not os.path.lexists(destination))
        os.rename(d, destination)
        _sync(destination.parent)
    return dict(version=v, control_copy="control.sqlite" in hashes, isolated=True)


def health_http(origin, port):
    """Sonda exclusiva do serviço local. O Host é fixado na inicialização do worker."""
    p = urlsplit(origin)
    _need(
        p.scheme in ("http", "https")
        and p.hostname
        and not p.username
        and not p.password
        and not p.path
        and not p.query
        and not p.fragment
        and re.fullmatch(r"[A-Za-z0-9.-]+(?::[0-9]{1,5})?", p.netloc)
        and type(port) is int
        and 0 < port < 65536,
        "Origem local inválida.",
    )

    def get(path):
        # HTTPConnection não usa proxies do ambiente e não acompanha redirecionamentos.
        conn = http.client.HTTPConnection("127.0.0.1", port, timeout=4)
        try:
            conn.request(
                "GET", path, headers={"Host": p.netloc, "Accept-Encoding": "identity"}
            )
            response = conn.getresponse()
            _need(response.status == 200)
            return response.read(MAX_FILE + 1024)
        finally:
            conn.close()

    def check(directory):
        try:
            prefix = "/releases/" + _hash_id(directory.name) + "/"
            expected = (
                (directory / "index.html")
                .read_text()
                .replace("<head>", f'<head><base href="{prefix}">', 1)
                .encode()
            )
            if json.loads(get("/health")).get("ok") is not True or get("/") != expected:
                return False
            return all(
                get(prefix + f.name) == f.read_bytes()
                for f in directory.iterdir()
                if f.is_file() and f.name != "index.html"
            )
        except Exception:
            return False

    return check


def main():
    p = argparse.ArgumentParser(description=__doc__)
    commands = p.add_subparsers(dest="action", required=True)
    a = commands.add_parser("pack")
    for flag in ("source", "key", "version", "minimum", "notes", "out"):
        a.add_argument("--" + flag, required=True)
    a.add_argument("--migration", action="append", choices=[INDEX], default=[])
    for name in (
        "install",
        "preview",
        "status",
        "backup",
        "recover",
        "rollback",
        "restore-copy",
    ):
        a = commands.add_parser(name)
        a.add_argument("--key", required=True)
        a.add_argument("--root", required=True)
        a.add_argument("--db")
        if name in ("install", "preview"):
            a.add_argument("--package", required=True)
        if name == "install":
            a.add_argument("--sha256", required=True)
        if name == "restore-copy":
            a.add_argument("--backup", required=True)
            a.add_argument("--destination", required=True)
    a = commands.add_parser("restore-external")
    for flag in ("key", "source", "sha256", "destination"):
        a.add_argument("--" + flag, required=True)
    args = p.parse_args()
    try:
        if args.action == "pack":
            raw = pack(
                args.source,
                args.key,
                args.version,
                args.minimum,
                args.notes,
                args.migration,
            )
            _write(Path(args.out), raw)
            result = dict(sha256=_digest(raw), size=len(raw))
        elif args.action == "restore-external":
            _outside(Path(args.key), Path(args.source), Path(args.destination))
            key = serialization.load_pem_public_key(Path(args.key).read_bytes())
            _need(isinstance(key, Ed25519PublicKey))
            result = _restore(
                Path(args.source), args.sha256, Path(args.destination), key
            )
        else:
            u = Updater(args.root, args.key, db_path=args.db)
            if args.action == "install":
                result = u.install(_read(Path(args.package)), args.sha256)
            elif args.action == "preview":
                result = u.preview(_read(Path(args.package)))
            elif args.action == "restore-copy":
                result = u.restore_copy(args.backup, args.destination)
            else:
                result = {
                    "status": u.status,
                    "backup": u.backup,
                    "recover": u.recover,
                    "rollback": u.rollback,
                }[args.action]()
        print(json.dumps(result, ensure_ascii=False, indent=2))
    except UpgradeError as e:
        p.exit(2, str(e) + "\n")
    except Exception:
        p.exit(
            2,
            "Não foi possível concluir a operação local. Confira entradas e permissões.\n",
        )


if __name__ == "__main__":
    main()
