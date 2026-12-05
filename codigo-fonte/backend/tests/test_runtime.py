"""Ensaio de promoção no mesmo processo com mudanças observáveis nas duas APIs."""

import contextlib, os, sqlite3, tempfile, unittest, shutil
from pathlib import Path
from unittest.mock import patch
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from fastapi.testclient import TestClient
from control import portal, web, runtime, upgrade as u


class RuntimeTest(unittest.TestCase):
    def setUp(self):
        ctx = contextlib.ExitStack()
        self.addCleanup(ctx.close)
        self.base = Path(ctx.enter_context(tempfile.TemporaryDirectory()))
        ctx.enter_context(patch.dict(os.environ, {u.HISTORY_ENV: ""}))
        self.db = self.base / "control.sqlite"
        web.setup(self.db)
        with contextlib.closing(sqlite3.connect(self.db, isolation_level=None)) as db:
            portal.init(db)
            db.execute("CREATE TABLE evidence(value INTEGER)")
            db.execute("INSERT INTO evidence VALUES(1)")
        self.key = Ed25519PrivateKey.generate()
        self.pub = self.base / "pub.pem"
        self.pub.write_bytes(
            self.key.public_key().public_bytes(
                serialization.Encoding.PEM,
                serialization.PublicFormat.SubjectPublicKeyInfo,
            )
        )
        self.src = self.base / "src"
        self.src.mkdir()
        for name in u.RUNTIME:
            shutil.copyfile(
                Path(u.__file__).parent / Path(name).name, self.src / Path(name).name
            )
        self.site = self.base / "site"
        self.site.mkdir()
        (self.site / "index.html").write_text(
            '<html><head></head><body><script src="app.js"></script></body></html>'
        )
        (self.site / "app.js").write_text('"use strict"')
        (self.site / "styles.css").write_text("body{}")
        for prefix in ["portal", "gestor"]:
            d = self.site / prefix
            (d / "assets").mkdir(parents=True)
            (d / "index.html").write_text(
                '<script type="module" src="/assets/main.js"></script>'
            )
            (d / "assets/main.js").write_text('"use strict"')
        self.root = self.base / "managed"
        self.up = u.Updater(
            self.root, self.pub, db_path=self.db, backend=True, health=self.health
        )
        self.clients = {}
        for role, fn, tail in [
            ("web", web.app_for, (self.root, self.base / "queue")),
            ("portal", portal.app_for, (self.root / "current" / "portal",)),
        ]:
            args = (self.db, os.urandom(32), "http://localhost", *tail)
            host = runtime.Host(fn(*args), self.root, self.pub, role, args)
            self.clients[role] = ctx.enter_context(
                TestClient(host, base_url="http://localhost")
            )
        self.first = self.package("0.3.0")
        self.install(self.first)

    def health(self, directory):
        return all(
            c.get("/health/runtime").json().get("sha256") == directory.name
            for c in self.clients.values()
        )

    def package(self, v):
        return u.pack(
            self.site, self.key, v, "0.0.0", "Ensaio isolado", backend=self.src
        )

    def install(self, data):
        return self.up.install(data, u._digest(data))

    def test_real_api_changes_and_rollback_preserves_later_data(self):
        for role in self.clients:
            p = self.src / (role + ".py")
            p.write_text(
                p.read_text()
                + """
_previous=app_for
def app_for(*args):
    from starlette.responses import JSONResponse
    original=_previous(*args)
    async def wrapped(scope, receive, send):
        if scope["path"]=="/revision-check":
            return await JSONResponse({"revision":2})(scope,receive,send)
        return await original(scope,receive,send)
    wrapped.routes=original.routes
    return wrapped
"""
            )
        second = self.package("0.3.1")
        self.install(second)
        for role, c in self.clients.items():
            self.assertEqual(c.get("/revision-check").json(), {"revision": 2})
            self.assertEqual(
                c.get("/health/runtime").json()["module_sha256"],
                u._file_hash(self.src / (role + ".py")),
            )
        with contextlib.closing(sqlite3.connect(self.db, isolation_level=None)) as db:
            db.execute("INSERT INTO evidence VALUES(2)")
            self.up.rollback()
            self.assertEqual(
                db.execute("SELECT value FROM evidence ORDER BY value").fetchall(),
                [(1,), (2,)],
            )
        for c in self.clients.values():
            self.assertNotEqual(c.get("/revision-check").status_code, 200)
            self.assertEqual(c.get("/health/runtime").json()["version"], "0.3.0")

    def test_load_failure_returns_both_services_to_previous_code(self):
        p = self.src / "portal.py"
        p.write_text(
            p.read_text()
            + '\ndef app_for(*args):\n    raise ValueError("incompatible")\n'
        )
        before = self.up.status()
        with self.assertRaisesRegex(u.UpgradeError, "anterior recuperado"):
            self.install(self.package("0.3.1"))
        after = self.up.status()
        self.assertEqual(before["sha256"], after["sha256"])
        self.assertFalse(after["pending"])
        self.assertFalse(self.up.pause.exists())
        self.assertEqual(len(after["backups"]), len(before["backups"]) + 1)
        self.assertTrue(self.health(self.up.current.resolve()))

    def test_private_sources_and_busy_response(self):
        self.assertFalse((self.up.current / "runtime").exists())
        self.assertFalse(list(self.up.current.rglob("*.py")))
        self.up._pause()
        for c in self.clients.values():
            self.assertEqual(c.post("/api/catalog", json={}).status_code, 503)
            self.assertEqual(c.get("/health/runtime").status_code, 200)
        self.up._resume()

    def test_reject_unsupported_contract_even_with_signature(self):
        meta, files = u._verify(self.first, self.key.public_key())
        meta["runtime"]["migrations"] = ["unknown"]
        raw = u._json(meta)
        with self.assertRaises(u.UpgradeError):
            u._verify(u._zip(raw, self.key.sign(raw), files), self.key.public_key())

    def test_static_only_server_and_downgrade_are_refused(self):
        other = u.Updater(self.base / "other", self.pub, db_path=self.db)
        with self.assertRaises(u.UpgradeError):
            other.preview(self.first)
        with self.assertRaises(u.UpgradeError):
            self.up.preview(u.pack(self.site, self.key, "0.3.1", "0.0.0", "Web"))

    def test_changed_module_requires_new_signature_and_compilable_source(self):
        with self.assertRaises(u.UpgradeError):
            u._verify(self.first, Ed25519PrivateKey.generate().public_key())
        (self.src / "web.py").write_text("def broken(")
        with self.assertRaises(u.UpgradeError):
            self.package("0.3.1")

    def test_schema_and_dependencies_checked_before_promotion(self):
        candidate = self.package("0.3.1")
        with patch("importlib.metadata.version", return_value="incompatible"):
            with self.assertRaises(u.UpgradeError):
                self.up.preview(candidate)
        with contextlib.closing(sqlite3.connect(self.db, isolation_level=None)) as db:
            db.execute("UPDATE saas_schema SET version=2")
            with self.assertRaises(u.UpgradeError):
                self.up.preview(candidate)
        self.assertEqual(self.up.status()["version"], "0.3.0")

    def test_recovery_after_interruption_with_unconfirmed_pointer(self):
        second = self.package("0.3.1")
        old = self.up.status()["sha256"]
        h = self.up._stage(second)
        with self.up._lock() as c, c:
            c.execute("UPDATE state SET pending=?", (h,))
        self.up._pause()
        self.up._switch(h)
        self.assertTrue(self.health(self.up.current.resolve()))
        self.assertEqual(self.up.recover()["sha256"], old)
        self.assertFalse(self.up.pause.exists())
        self.assertTrue(self.health(self.up.current.resolve()))
