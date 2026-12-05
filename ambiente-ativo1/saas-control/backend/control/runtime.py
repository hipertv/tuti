"""Hospedeiro fixo das duas APIs. Carrega apenas a distribuição assinada selecionada pelo instalador."""

import contextlib
import importlib
import importlib.abc
import importlib.util
import os
import sqlite3
import sys
import threading
import types
import uuid
from pathlib import Path
from urllib.parse import urlsplit

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
from starlette.responses import JSONResponse
from . import upgrade as u, worker, web

KEY_ENV = "GESTOR_RUNTIME_KEY"
_import_lock = threading.RLock()


class Sources(importlib.abc.MetaPathFinder, importlib.abc.SourceLoader):
    """Importa os bytes assinados em um namespace exclusivo. Não consulta caches .pyc."""

    def __init__(self, name, files):
        self.prefix = name + "."
        self.files = {p: files[p] for p in u.RUNTIME if p in files}

    def find_spec(self, fullname, path=None, target=None):
        if (
            fullname == self.prefix + fullname.rsplit(".", 1)[-1]
            and fullname[len(self.prefix) :] in u.MODULES
        ):
            return importlib.util.spec_from_loader(fullname, self)
        return None

    def get_filename(self, fullname):
        return "runtime/" + fullname[len(self.prefix) :] + ".py"

    def get_data(self, path):
        if path not in self.files:
            raise OSError("Módulo não previsto.")
        return self.files[path]

    def is_package(self, fullname):
        return False


def discard(name):
    if name:
        with _import_lock:
            for key in list(sys.modules):
                if key == name or key.startswith(name + "."):
                    sys.modules.pop(key, None)


def application(files, role, args):
    # O transporte para o instalador é fixo. Não há comando ou ponto de entrada escolhido no ZIP.
    name = "_gestor_" + uuid.uuid4().hex
    package = types.ModuleType(name)
    package.__package__ = name
    package.__path__ = []
    package.worker = worker
    sources = Sources(name, files)
    with _import_lock:
        sys.modules[name] = package
        sys.meta_path.insert(0, sources)
        try:
            for mod in sorted(Path(p).stem for p in sources.files):
                importlib.import_module(name + "." + mod)
            entry = getattr(package, role)
            app = entry.app_for(*args)
            u._need(
                callable(app)
                and any(getattr(r, "path", None) == "/api/{action}" for r in app.routes)
            )
            return name, app
        except Exception:
            discard(name)
            raise
        finally:
            sys.meta_path.remove(sources)


class Host:
    """Mantém as requisições em curso na sua geração e troca o aplicativo na próxima leitura do ponteiro."""

    def __init__(self, base, root, public, role, args):
        u._need(role in ("web", "portal") and os.geteuid() != 0)
        self.base, self.root, self.role, self.args = (
            base,
            Path(root).resolve(),
            role,
            args,
        )
        self.authority = urlsplit(args[2]).netloc
        path = Path(public)
        u._outside(path, self.root)
        self.key = serialization.load_pem_public_key(u._read(path))
        u._need(isinstance(self.key, Ed25519PublicKey))
        self.history = u._historical_keys(self.root)
        self.current = None

    def load(self, h):
        path = self.root / "runtime"
        u._need(
            path.is_dir() and not path.is_symlink() and not path.stat().st_mode & 0o027
        )
        raw = u._read(path / (h + ".zip"))
        u._need(u._digest(raw) == h)
        meta, files = u._verify(
            raw, self.history.get(h, self.key), historical=h in self.history
        )
        full = meta["product"] == u.FULL
        module = None
        name = None
        app = self.base
        if full:
            u.compatible_runtime()
            module = u._digest(files["runtime/" + self.role + ".py"])
            name, app = application(files, self.role, self.args)
        elif meta["version"] == "0.2.2":
            # A edição web anterior não transportava Python. A base auditada acompanha o hospedeiro.
            base = Path(__file__).resolve().parents[1] / "compat" / "022"
            previous = {
                "runtime/" + n + ".py": u._read(base / (n + ".py")) for n in u.BASE_022
            }
            u._need(
                u._digest(u._json({p: u._digest(b) for p, b in previous.items()}))
                == "3dd037e155ab20c12cad354aacce222067c58e1f95f390a6398c834a2d88af1f",
                "Base de retorno divergente.",
            )
            name, app = application(previous, self.role, self.args)
        return dict(
            name=name,
            app=app,
            refs=0,
            info=dict(
                ok=True,
                version=meta["version"],
                sha256=h,
                backend=full,
                module_sha256=module,
            ),
        )

    def select(self):
        link = os.readlink(self.root / "current")
        h = u._hash_id(link.rsplit("/", 1)[-1])
        u._need(link == "releases/" + h)
        old = self.current
        if old is None or old["info"]["sha256"] != h:
            self.current = self.load(h)
            if old is not None and not old["refs"]:
                discard(old["name"])
        return self.current

    async def __call__(self, scope, receive, send):
        # Uvicorn usa um único loop por serviço. O sincronizador residente acompanha a vida do processo.
        if scope["type"] != "http":
            try:
                return await self.base(scope, receive, send)
            finally:
                if scope["type"] == "lifespan" and self.current is not None:
                    discard(self.current["name"])
                    self.current = None
        try:
            if scope["method"] not in ("GET", "HEAD") and os.path.lexists(
                self.root / "activating"
            ):
                return await web.protect(
                    JSONResponse(
                        {"error": "Atualização em curso. Aguarde a confirmação."},
                        status_code=503,
                        headers={"Retry-After": "5"},
                    )
                )(scope, receive, send)
            selected = self.select()
            if scope["path"] == "/health/runtime":
                hosts = [v.decode("ascii") for k, v in scope["headers"] if k == b"host"]
                u._need(hosts == [self.authority] and scope["method"] == "GET")
                with contextlib.closing(
                    sqlite3.connect(
                        Path(self.args[0]).resolve().as_uri() + "?mode=ro", uri=True
                    )
                ) as db:
                    db.execute("SELECT version FROM saas_schema LIMIT 1").fetchone()
                    if selected["info"]["backend"]:
                        u._need(
                            db.execute(
                                'SELECT 1 FROM sqlite_master WHERE type="index" AND name=?',
                                (u.ORDER_INDEX,),
                            ).fetchone()
                        )
                return await web.protect(JSONResponse(selected["info"]))(
                    scope, receive, send
                )
        except Exception:
            return await web.protect(
                JSONResponse({"error": "Versão indisponível."}, status_code=503)
            )(scope, receive, send)
        selected["refs"] += 1
        try:
            return await selected["app"](scope, receive, send)
        finally:
            selected["refs"] -= 1
            if selected is not self.current and not selected["refs"]:
                discard(selected["name"])
