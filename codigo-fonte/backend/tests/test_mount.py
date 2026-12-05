"""Adaptador ASGI com serviços locais, contas e banco descartáveis."""

import base64
import os
import secrets
import shutil
import socket
import tempfile
import threading
import time
import unittest
import uuid
from contextlib import ExitStack, closing, contextmanager
from pathlib import Path
from unittest.mock import patch

import uvicorn
from control import auth, invites, mount, payment, portal, saas, web
from starlette.testclient import TestClient

ROOT = Path(__file__).resolve().parents[2]
ORIGIN = "https://painel.example.test"
SLUG = "time-um"
BASE = "/gestor-saas/empresa/" + SLUG + "/"


@contextmanager
def server(app, sock=None):
    with ExitStack() as stack:
        if sock is None:
            sock = stack.enter_context(closing(socket.socket()))
            sock.bind(("127.0.0.1", 0))
        service = uvicorn.Server(
            uvicorn.Config(
                app,
                access_log=False,
                log_level="error",
                proxy_headers=False,
                lifespan="off",
            )
        )
        thread = threading.Thread(
            target=service.run, kwargs={"sockets": [sock]}, daemon=True
        )
        thread.start()
        try:
            for _ in range(200):
                if service.started:
                    break
                time.sleep(0.02)
            assert service.started
            yield sock.getsockname()[1]
        finally:
            service.should_exit = True
            thread.join(10)
            assert not thread.is_alive()


def setup(root, base):
    dbpath = root / "control.sqlite"
    web.setup(dbpath)
    secret = secrets.token_bytes(32)
    password = secrets.token_urlsafe(24)
    seed = secrets.token_bytes(20)
    build = "a" * 64
    shutil.copytree(ROOT / "frontend/superadmin", root / "releases" / build)
    (root / "current").symlink_to("releases/" + build)
    with closing(auth.dbopen(dbpath)) as db:
        portal.init(db)
        auth.add(
            db,
            secret,
            {
                "username": "operador",
                "role": "owner",
                "password": password,
                "seed": base64.b32encode(seed).decode(),
                "otp": auth.totp(seed, auth.now() // 30 - 1),
            },
        )

        def save(action, **data):
            return saas.dispatch(
                db, secret, "operador", "saas." + action, data, str(uuid.uuid4())
            )

        save("settings", base_domain=base)
        plan = save("plan", name="Plano local", amount_cents=100, duration_days=30)[
            "id"
        ]
        for slug in (SLUG, "time-dois"):
            cid = save(
                "company",
                name="Empresa " + slug,
                slug=slug,
                email=slug + "@example.test",
                plan_id=plan,
            )["id"]
            db.execute(
                "INSERT INTO portal_users VALUES(?,?,?,?,?,?)",
                (
                    cid,
                    slug,
                    auth.password(password),
                    "Titular",
                    "smtp",
                    slug + "@example.test",
                ),
            )
    return dbpath, secret, password, seed


class Mounted(unittest.TestCase):
    def setUp(self):
        stack = ExitStack()
        self.addCleanup(stack.close)
        stack.enter_context(
            patch.dict(os.environ, GESTOR_PATH_MODE="YES", GESTOR_PORTAL_ORIGIN=ORIGIN)
        )
        root = self.root = Path(stack.enter_context(tempfile.TemporaryDirectory()))
        self.path, self.key, self.password, self.seed = setup(
            root, "painel.example.test"
        )
        self.last = {}

        def record(app):
            async def capture(scope, receive, send):
                if scope["type"] == "http":
                    self.last = dict(scope["headers"])
                await app(scope, receive, send)

            return capture

        self.admin = stack.enter_context(
            server(
                record(web.app_for(self.path, self.key, ORIGIN, root, root / "queue"))
            )
        )
        self.portal = stack.enter_context(
            server(
                record(portal.app_for(self.path, self.key, ORIGIN, root / "current"))
            )
        )
        app = mount.app_for(ORIGIN, self.admin, self.portal)
        self.client = stack.enter_context(
            TestClient(
                app, base_url=ORIGIN, client=("127.0.0.1", 8000), follow_redirects=False
            )
        )

    def post(self, path, data=None, **headers):
        return self.client.post(
            path, json=data or {}, headers={"origin": ORIGIN, **headers}
        )

    def test_paths_assets_and_limits(self):
        c = self.client
        for prefix in ("/gestor-admin/", "/gestor-saas/", BASE):
            r = c.get(prefix[:-1] + "?x=1")
            self.assertEqual(
                (r.status_code, r.headers["location"]), (308, prefix + "?x=1")
            )
            self.assertEqual(c.get(prefix).status_code, 200)
        for path in (
            "/",
            "/api/health",
            "/gestor-admin/health",
            "/gestor-saas/health/runtime",
            "/gestor-saas/empresa/inexistente/",
            "/gestor-admin/../",
            "/gestor-admin//",
            "/gestor-saas/empresa/time%2Dum/",
            "/gestor-admin/release/other",
        ):
            self.assertEqual(c.get(path).status_code, 404)
        path = "/gestor-admin/releases/" + "a" * 64 + "/"
        self.assertIn('<base href="' + path + '">', c.get("/gestor-admin/").text)
        self.assertTrue(
            c.get(path + "app.js").content
            == (self.root / "current/app.js").read_bytes()
        )
        with TestClient(
            web.app_for(self.path, self.key, ORIGIN, self.root, self.root / "queue"),
            base_url=ORIGIN,
        ) as direct:
            self.assertIn('<base href="/releases/', direct.get("/").text)
            self.assertEqual(direct.get("/health").status_code, 200)
        self.assertEqual(
            c.get("/gestor-admin/", headers={"host": "other.example.test"}).status_code,
            403,
        )
        self.assertEqual(c.post(BASE + "api/catalog", json={}).status_code, 403)
        self.assertEqual(
            self.post(
                BASE + "api/catalog", origin="https://other.example.test"
            ).status_code,
            403,
        )
        self.assertEqual(
            self.post(BASE + "api/catalog", {"x": "x" * 65536}).status_code, 413
        )
        self.assertEqual(
            c.post(
                BASE + "api/login", content=b"x", headers={"origin": ORIGIN}
            ).status_code,
            415,
        )
        with patch.dict(os.environ, GESTOR_PATH_MODE=""):
            self.assertEqual(c.get("/gestor-admin/").status_code, 403)

    def test_admin_session_and_headers(self):
        ip = "192.0.2.7"
        payload = {
            "username": "operador",
            "password": self.password,
            "otp": auth.totp(self.seed, auth.now() // 30),
        }
        r = self.post(
            "/gestor-admin/api/auth.login",
            payload,
            **{
                "x-gestor-client-ip": ip,
                "authorization": "unused",
                "cookie": "pb=unused",
                "x-forwarded-for": "192.0.2.8",
            },
        )
        self.assertEqual(r.status_code, 200)
        for attr in (
            "__Secure-gestor_m_admin=",
            "Path=/gestor-admin/",
            "HttpOnly",
            "Secure",
            "SameSite=strict",
        ):
            self.assertTrue(attr in r.headers["set-cookie"])
        self.assertFalse(
            {b"authorization", b"cookie", b"x-forwarded-for"} & self.last.keys()
        )
        with closing(auth.dbopen(self.path)) as db:
            self.assertIsNotNone(
                db.execute(
                    "SELECT 1 FROM attempts WHERE bucket=?",
                    (auth.digest("auth-ip:" + ip),),
                ).fetchone()
            )
        self.assertEqual(self.post("/gestor-admin/api/auth.me").status_code, 200)
        self.assertTrue(self.last[b"cookie"].startswith(b"__Host-gestor_admin="))
        self.assertEqual(self.post("/gestor-admin/api/saas.read").status_code, 403)
        headers = {"x-csrf": r.json()["csrf"], "x-request-id": str(uuid.uuid4())}
        self.assertEqual(
            self.post("/gestor-admin/api/saas.read", **headers).status_code, 200
        )
        self.assertEqual(
            self.post("/gestor-admin/api/auth.logout", **headers).status_code, 200
        )
        self.assertEqual(self.post("/gestor-admin/api/auth.me").status_code, 401)

    def test_tenant_and_invite(self):
        self.assertEqual(invites._origin("painel.example.test", SLUG), ORIGIN + BASE)
        data = {"username": SLUG, "password": self.password}
        self.assertEqual(
            self.post("/gestor-saas/api/login", data).json()["url"], ORIGIN + BASE
        )
        r = self.post(BASE + "api/login", data)
        self.assertEqual(r.status_code, 200)
        self.assertTrue(("Path=" + BASE) in r.headers["set-cookie"])
        self.assertTrue(self.last[b"host"] == b"time-um.painel.example.test")
        self.assertTrue(self.last[b"origin"] == b"https://time-um.painel.example.test")
        self.assertEqual(self.post(BASE + "api/me").status_code, 200)
        self.assertTrue(self.last[b"cookie"].startswith(b"__Host-gestor_panel="))
        other = "/gestor-saas/empresa/time-dois/"
        self.assertEqual(self.post(other + "api/me").status_code, 401)
        self.assertFalse(b"cookie" in self.last)
        self.assertEqual(self.post(other + "api/login", data).status_code, 401)
        os.environ["GESTOR_PATH_MODE"] = "NO"
        self.assertEqual(
            invites._origin("painel.example.test", SLUG),
            "https://time-um.painel.example.test/",
        )

    def test_payment_paths_only_offline(self):
        path = "/gestor-saas/api/payment?data.id=17&type=payment"
        headers = {
            "x-signature": "test",
            "x-request-id": "local",
            "cookie": "pb=unused",
        }
        with patch.object(payment, "webhook") as hook:
            self.assertEqual(
                self.client.post(path, json={}, headers=headers).status_code, 200
            )
            self.assertEqual(
                hook.call_args.args[2], {"data.id": "17", "type": "payment"}
            )
            self.assertTrue(b"x-signature" in self.last and b"cookie" not in self.last)
            self.assertEqual(
                self.client.post(
                    BASE + "api/payment", json={}, headers=headers
                ).status_code,
                404,
            )
            hook.assert_called_once()
        order = {"id": "local", "plan_name": "Plano", "amount_cents": 100}
        with (
            patch.object(payment, "_config", return_value={}),
            patch.object(payment, "_reserve", return_value=(order, True)),
            patch.object(payment, "_request") as request,
            patch.object(
                payment,
                "_preference",
                return_value={"status": "pending", "url": "offline"},
            ),
        ):
            payment.checkout(None, None, "company", "plan", "rid", ORIGIN)
            payload = request.call_args.args[2]
            self.assertEqual(
                payload["notification_url"],
                ORIGIN + "/gestor-saas/api/payment?source_news=webhooks",
            )
            self.assertEqual(
                set(payload["back_urls"].values()), {ORIGIN + "/gestor-saas/"}
            )


if __name__ == "__main__":
    unittest.main()
