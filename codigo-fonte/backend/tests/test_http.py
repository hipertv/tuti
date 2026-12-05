"""Integração local, sem envio de mensagens ou ações financeiras externas."""

import base64, re, secrets, tempfile, unittest, uuid
from pathlib import Path
from unittest.mock import patch
from fastapi.testclient import TestClient
from control import auth, portal, web, saas


class HTTP(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.path = self.root / "control.sqlite"
        self.key = secrets.token_bytes(32)
        self.pw = secrets.token_urlsafe(24)
        web.setup(self.path)
        self.db = auth.dbopen(self.path)
        self.addCleanup(self.db.close)
        portal.init(self.db)
        self.ao = "https://controle.example.test"
        self.po = "https://example.test"
        self.admin = TestClient(
            web.app_for(self.path, self.key, self.ao, self.root, self.root / "sock"),
            base_url=self.ao,
            headers={"origin": self.ao},
        )
        self.portal = portal.app_for(self.path, self.key, self.po, self.root)
        self.site = self.client(self.po)
        self.save("settings", dict(base_domain="example.test", trial_hours=5))
        self.plan = self.save(
            "plan",
            dict(name="Plano de integração local", amount_cents=999, duration_days=30),
        )["id"]

    def client(self, origin):
        return TestClient(self.portal, base_url=origin, headers={"origin": origin})

    def save(self, action, d):
        return saas.dispatch(
            self.db, self.key, "teste", "saas." + action, d, str(uuid.uuid4())
        )

    def enter(self, role):
        seed = secrets.token_bytes(20)
        prev = auth.now() // 30 - 1
        auth.add(
            self.db,
            self.key,
            dict(
                username=role,
                role=role,
                password=self.pw,
                seed=base64.b32encode(seed).decode(),
                otp=auth.totp(seed, prev),
            ),
        )
        payload = dict(username=role, password=self.pw, otp=auth.totp(seed, prev + 1))
        r = self.admin.post("/api/auth.login", json=payload)
        self.assertEqual(r.status_code, 200)
        self.assertIn("HttpOnly", r.headers["set-cookie"])
        self.assertIn("Secure", r.headers["set-cookie"])
        self.assertEqual(
            self.admin.post("/api/auth.login", json=payload).status_code, 401
        )
        return {"X-CSRF": r.json()["csrf"], "X-Request-ID": str(uuid.uuid4())}

    def test_viewer(self):
        h = self.enter("viewer")
        self.assertEqual(
            self.admin.post("/api/saas.read", json={}, headers=h).status_code, 200
        )
        self.assertEqual(
            self.admin.post(
                "/api/saas.settings", json={"trial_hours": 4}, headers=h
            ).status_code,
            403,
        )
        self.assertEqual(
            self.admin.post("/api/upgrade.backup", json={}, headers=h).status_code, 403
        )

    def test_publication_permissions(self):
        for role in ("operator", "viewer"):
            headers = self.enter(role)
            for op in ("status", "preview", "approve", "publish", "rollback"):
                r = self.admin.post(
                    "/api/upgrade.public_" + op, json={}, headers=headers
                )
                self.assertEqual(r.status_code, 403)
            self.admin.post("/api/auth.logout", json={}, headers=headers)

    def test_owner(self):
        h = self.enter("owner")

        def post(headers):
            return self.admin.post(
                "/api/saas.settings", json={"trial_hours": 7}, headers=headers
            )

        self.assertEqual(post({}).status_code, 403)
        self.assertEqual(post(dict(h, origin=self.po)).status_code, 403)
        self.assertEqual(post(h).status_code, 200)
        self.assertEqual(post(h).status_code, 200)
        self.db.execute("UPDATE sessions SET fresh=0")
        self.assertEqual(post(h).status_code, 428)
        self.assertEqual(
            self.admin.post(
                "/api/auth.reauth", json={"password": self.pw}, headers=h
            ).status_code,
            200,
        )
        self.assertEqual(post(h).status_code, 200)
        self.admin.post("/api/auth.logout", json={}, headers=h)
        self.assertEqual(post(h).status_code, 401)

    def signup(self, slug, verify=True, fail_welcome=False):
        data = dict(
            name=slug,
            responsible="Titular",
            username=slug,
            password=self.pw,
            email=slug + "@example.test",
            slug=slug,
            plan_id=self.plan,
        )
        with patch("control.notify.send") as send:
            r = self.site.post("/api/signup", json=data)
            self.assertEqual(r.status_code, 200, r.text)
            # O identificador aleatório pode conter a sequência de letras "otp".
            body = r.json()
            self.assertEqual(set(body), {"challenge", "slug"})
            self.assertEqual(body["slug"], slug)
            self.assertRegex(body["challenge"], r"^[A-Za-z0-9_-]{43}$")
            code = re.search(r"\b[0-9]{6}\b", send.call_args.args[-1])[0]
            proof = dict(challenge=r.json()["challenge"], otp=code)
            if not verify:
                return proof
            if fail_welcome:
                send.side_effect = OSError()
            r = self.site.post("/api/verify", json=proof)
            self.assertEqual(r.status_code, 200, r.text)
            self.assertEqual(r.json()["notified"], not fail_welcome)
            self.assertEqual(self.site.post("/api/verify", json=proof).status_code, 400)
        client = self.client(r.json()["url"].rstrip("/"))
        self.assertEqual(
            client.post(
                "/api/login", json=dict(username=slug, password=self.pw)
            ).status_code,
            200,
        )
        return client

    def test_profile_isolation_and_normalization(self):
        from PIL import Image, PngImagePlugin
        import io

        a, b = self.signup("primeira"), self.signup("segunda")

        def me(c):
            return c.post("/api/me", json={}).json()

        def post(payload):
            return a.post(
                "/api/profile",
                json=payload,
                headers={"X-CSRF": me(a)["csrf"], "X-Request-ID": str(uuid.uuid4())},
            )

        buf = io.BytesIO()
        meta = PngImagePlugin.PngInfo()
        meta.add_text("Comment", "metadata-private-test")
        Image.new("RGB", (240, 180)).save(buf, format="PNG", pnginfo=meta)
        d = dict(
            brand="Marca local",
            color="#ab5322",
            revision=me(a)["company"]["revision"],
            logo=base64.b64encode(buf.getvalue()).decode(),
            remove=False,
        )
        self.assertEqual(post(dict(d, logo="invalido")).status_code, 400)
        self.assertEqual(post(d).status_code, 200)
        self.assertEqual(post(d).status_code, 409)
        v = me(a)["company"]
        self.assertEqual(v["brand"], "Marca local")
        self.assertEqual(me(b)["company"]["logo"], "")
        route = "/marca/" + v["logo"]
        logo = a.get(route)
        self.assertEqual(logo.headers["content-type"], "image/png")
        self.assertNotIn(b"metadata-private-test", logo.content)
        self.assertEqual(b.get(route).status_code, 404)
        self.assertEqual(self.site.get(route).status_code, 404)
        self.assertEqual(
            post(dict(d, revision=v["revision"], remove=True, logo="")).status_code, 200
        )
        self.assertEqual(a.get(route).status_code, 404)

    def test_password_rotation(self):
        a = self.signup("primeira")
        b = self.client(str(a.base_url).rstrip("/"))
        login = dict(username="primeira", password=self.pw)
        self.assertEqual(b.post("/api/login", json=login).status_code, 200)
        csrf = a.post("/api/me", json={}).json()["csrf"]

        def change(d):
            return a.post(
                "/api/password",
                json=d,
                headers={"X-CSRF": csrf, "X-Request-ID": str(uuid.uuid4())},
            )

        new = secrets.token_urlsafe(24)
        d = dict(current=self.pw, password=new, confirmation=new)
        for bad in [
            dict(d, current="invalida"),
            dict(d, confirmation=self.pw),
            dict(d, password=self.pw, confirmation=self.pw),
        ]:
            self.assertEqual(change(bad).status_code, 400)
        self.assertEqual(change(d).status_code, 200)
        for c in [a, b]:
            self.assertEqual(c.post("/api/me", json={}).status_code, 401)
        self.assertEqual(a.post("/api/login", json=login).status_code, 401)
        self.assertEqual(
            a.post("/api/login", json=dict(login, password=new)).status_code, 200
        )

    def test_thread_reopens_and_stays_private(self):
        a, b = self.signup("primeira"), self.signup("segunda")

        def send(c, d):
            return c.post(
                "/api/ticket",
                json=d,
                headers={
                    "X-CSRF": c.post("/api/me", json={}).json()["csrf"],
                    "X-Request-ID": str(uuid.uuid4()),
                },
            )

        tid = send(a, dict(title="Atendimento", body="Abertura")).json()["id"]
        self.save("ticket", dict(id=tid, status="closed", body="Retorno"))
        d = dict(id=tid, body="Nova dúvida")
        self.assertNotEqual(send(b, d).status_code, 200)
        self.assertEqual(send(a, d).status_code, 200)
        t = a.post("/api/me", json={}).json()["tickets"][0]
        self.assertEqual(t["status"], "open")
        self.assertEqual(
            [m["author"] for m in t["messages"]], ["empresa", "suporte", "empresa"]
        )

    def test_server_rotation(self):
        a, b = self.signup("primeira"), self.signup("segunda")

        def post(c, d, k="server.edit"):
            return c.post(
                "/api/" + k,
                json=d,
                headers={
                    "X-CSRF": c.post("/api/me", json={}).json()["csrf"],
                    "X-Request-ID": str(uuid.uuid4()),
                },
            )

        d = dict(
            name="Painel",
            url="https://origem.example.test",
            secret=secrets.token_hex(24),
        )
        self.assertEqual(post(a, d, "server").status_code, 200)

        def record():
            return a.post("/api/me", json={}).json()["servers"][0]

        original = record()
        self.assertNotIn("secret", original)
        self.assertEqual(post(b, original).status_code, 409)
        self.assertEqual(
            post(a, dict(original, url="https://outra.example.test")).status_code, 400
        )
        self.assertEqual(
            post(a, dict(original, secret=secrets.token_hex(24))).status_code, 200
        )
        self.assertNotEqual(original["revision"], record()["revision"])
        self.assertEqual(post(a, original).status_code, 409)
        self.assertEqual(post(a, dict(record(), name="Novo nome")).status_code, 200)
        self.assertEqual(record()["name"], "Novo nome")

    def test_otp_limit(self):
        d = self.signup("primeira", False)
        for i in range(5):
            self.assertEqual(
                self.site.post("/api/verify", json=dict(d, otp="invalido")).status_code,
                400,
            )
        self.assertEqual(self.site.post("/api/verify", json=d).status_code, 400)
        self.assertEqual(
            self.db.execute("SELECT count(*) FROM saas_companies").fetchone()[0], 0
        )

    def test_domain_isolation_and_expiry(self):
        a = self.signup("primeira", fail_welcome=True)
        b = self.signup("segunda")

        def me(client):
            return client.post("/api/me", json={})

        v = me(a).json()
        self.assertTrue(v["license"]["allowed"])
        self.assertAlmostEqual(v["license"]["expires_at"] - auth.now(), 18000, delta=6)
        self.assertFalse(v["checkout_enabled"])
        h = {"X-CSRF": v["csrf"], "X-Request-ID": str(uuid.uuid4())}
        d = dict(title="Suporte local", body="Mensagem privada")
        for _ in range(2):
            self.assertEqual(a.post("/api/ticket", json=d, headers=h).status_code, 200)
        self.assertEqual(len(me(a).json()["tickets"]), 1)
        self.assertEqual(me(b).json()["tickets"], [])
        h["X-Request-ID"] = str(uuid.uuid4())
        secret = secrets.token_urlsafe()
        r = a.post(
            "/api/server",
            json=dict(name="Servidor", url="https://x.example.test", secret=secret),
            headers=h,
        )
        self.assertEqual(r.status_code, 200, r.text)
        self.assertNotIn(secret, me(a).text)
        self.assertEqual(me(b).json()["servers"], [])
        self.assertNotIn(
            secret.encode(),
            self.db.execute("SELECT box FROM portal_servers").fetchone()[0],
        )
        cid = self.db.execute(
            "SELECT id FROM saas_companies WHERE slug='primeira'"
        ).fetchone()[0]
        self.db.execute(
            "UPDATE saas_companies SET expires_at=? WHERE id=?", (auth.now() - 1, cid)
        )
        self.assertFalse(me(a).json()["license"]["allowed"])
        self.assertEqual(me(a).json()["servers"], [])
        self.assertEqual(a.post("/api/ticket", json=d, headers=h).status_code, 403)
        self.save("license", dict(id=cid, op="suspend", reason="Ensaio"))
        self.assertEqual(me(a).status_code, 401)
        self.assertEqual(me(b).status_code, 200)
        self.assertEqual(
            self.client("https://ausente.example.test")
            .post("/api/catalog", json={})
            .status_code,
            404,
        )

    def test_channel_failure(self):
        with patch("control.notify.send", side_effect=OSError()):
            r = self.site.post(
                "/api/signup",
                json=dict(
                    name="Empresa",
                    responsible="Titular",
                    username="empresa",
                    password=self.pw,
                    email="e@example.test",
                    plan_id=self.plan,
                ),
            )
            self.assertEqual(r.status_code, 503)
            self.assertEqual(
                self.db.execute("SELECT count(*) FROM portal_challenges").fetchone()[0],
                0,
            )

    def test_public_without_channel(self):
        r = self.site.post("/api/catalog", json={})
        self.assertFalse(r.json()["signup_enabled"])
        self.assertEqual(r.json()["plans"][0]["final_cents"], 999)

    def test_password_reset(self):
        a = self.signup("primeira")
        with patch("control.notify.send") as send:
            challenge = a.post("/api/reset", json={"username": "primeira"}).json()[
                "challenge"
            ]
            code = re.search(r"\b[0-9]{6}\b", send.call_args.args[-1])[0]
        pw = secrets.token_urlsafe(24)
        d = dict(challenge=challenge, otp=code, password=pw)
        self.assertEqual(a.post("/api/reset_confirm", json=d).status_code, 200)
        self.assertEqual(a.post("/api/reset_confirm", json=d).status_code, 400)
        self.assertEqual(a.post("/api/me", json={}).status_code, 401)
        self.assertEqual(
            a.post(
                "/api/login", json=dict(username="primeira", password=pw)
            ).status_code,
            200,
        )
