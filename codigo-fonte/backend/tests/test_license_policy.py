"""Política da empresa em HTTP local. Nenhuma cobrança, publicação ou envio real."""

import secrets
import tempfile
import unittest
import uuid
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

from control import auth, business, clients, content, payment, portal, saas, web


class Policy(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.path = Path(temp.name) / "control.sqlite"
        self.key = secrets.token_bytes(32)
        web.setup(self.path)
        self.db = auth.dbopen(self.path)
        self.addCleanup(self.db.close)
        portal.init(self.db)
        self.save("settings", base_domain="example.test", trial_hours=1)
        self.plan = self.save("plan", name="Plano", amount_cents=900, duration_days=30)
        self.cid = self.save(
            "company",
            slug="empresa",
            name="Empresa",
            email="a@example.test",
            plan_id=self.plan,
        )
        self.password = secrets.token_urlsafe(24)
        self.db.execute(
            "INSERT INTO portal_users VALUES(?,?,?,?,?,?)",
            (
                self.cid,
                "titular",
                auth.password(self.password),
                "Titular",
                "smtp",
                "a@example.test",
            ),
        )
        app = portal.app_for(
            self.path, self.key, "https://example.test", self.path.parent
        )
        origin = "https://empresa.example.test"
        self.client = TestClient(app, base_url=origin, headers={"origin": origin})
        self.addCleanup(self.client.close)
        self.login()

    def save(self, action, **data):
        return saas.dispatch(
            self.db, self.key, "teste", "saas." + action, data, str(uuid.uuid4())
        )["id"]

    def login(self):
        response = self.client.post(
            "/api/login", json=dict(username="titular", password=self.password)
        )
        self.assertEqual(response.status_code, 200)
        self.csrf = self.call("me").json()["csrf"]

    def call(self, action, data=None):
        return self.client.post(
            "/api/" + action,
            json=data or {},
            headers={
                "X-CSRF": getattr(self, "csrf", ""),
                "X-Request-ID": str(uuid.uuid4()),
            },
        )

    def deny_operations(self):
        actions = set(business.ACTIONS) | set(clients.ACTIONS) | set(content.ACTIONS)
        actions |= {"profile", "ticket", "server", "server.edit", "chat"}
        for action in sorted(actions):
            with self.subTest(action=action):
                r = self.call(action)
                self.assertEqual(r.status_code, 403)
                self.assertIn("Licença", r.json()["error"])
        overview = self.call("me").json()
        for field in ("servers", "tickets", "posts"):
            self.assertEqual(overview[field], [])
        for field in ("provisioning", "client_metrics", "ai"):
            self.assertIsNone(overview[field])

    def test_expiry_at_exact_second_and_renewal(self):
        expiry = self.call("access").json()["expires_at"]
        with patch.object(saas, "_now", return_value=expiry - 1):
            self.assertTrue(self.call("access").json()["allowed"])
            self.assertEqual(self.call("business.read").status_code, 200)
        with patch.object(saas, "_now", return_value=expiry):
            state = self.call("access").json()
            self.assertFalse(state["allowed"])
            self.assertTrue(state["renewal_allowed"])
            self.assertEqual(state["status"], "expired")
            self.deny_operations()
            with patch.object(payment, "checkout", return_value={"url": ""}) as reserve:
                self.assertEqual(
                    self.call("checkout", dict(plan_id=self.plan)).status_code, 200
                )
                self.assertEqual(
                    reserve.call_args.kwargs["generation"], state["generation"]
                )
            self.save("license", id=self.cid, op="renew", days=30)
            self.assertEqual(self.call("access").status_code, 401)
            self.login()
            self.assertTrue(self.call("access").json()["allowed"])
            self.assertEqual(self.call("business.read").status_code, 200)

    def test_suspension_and_maintenance_preserve_account_only(self):
        self.save("settings", maintenance=True)
        with patch.object(payment, "checkout") as reserve:
            self.assertFalse(self.call("access").json()["renewal_allowed"])
            self.deny_operations()
            self.assertEqual(self.call("checkout").status_code, 403)
            self.save("settings", maintenance=False)
            self.save("license", id=self.cid, op="suspend")
            self.assertEqual(self.call("access").status_code, 401)
            self.login()
            self.assertFalse(self.call("access").json()["renewal_allowed"])
            self.deny_operations()
            self.assertEqual(self.call("checkout").status_code, 403)
            reserve.assert_not_called()
            self.assertEqual(self.call("logout").status_code, 200)
            self.assertEqual(self.call("access").status_code, 401)

    def test_access_only_accepts_authenticated_scope(self):
        self.assertEqual(
            self.call("access", dict(company_id=self.cid)).status_code, 400
        )
        self.assertEqual(
            set(self.call("access").json()),
            {
                "allowed",
                "renewal_allowed",
                "generation",
                "expires_at",
                "session_expires",
                "server_time",
                "maintenance",
                "status",
            },
        )
        self.db.execute("DELETE FROM portal_sessions")
        self.assertEqual(self.call("access").status_code, 401)

    def test_revoke_between_operation_and_response(self):
        original = business.dispatch

        def delayed(*args):
            out = original(*args)
            saas.dispatch(
                args[0],
                self.key,
                "teste",
                "saas.license",
                dict(id=self.cid, op="revoke"),
                str(uuid.uuid4()),
            )
            return out

        with patch.object(business, "dispatch", side_effect=delayed):
            self.assertEqual(self.call("business.read").status_code, 401)

    def test_snapshot_discards_operational_data_when_expiring(self):
        expiry = self.call("access").json()["expires_at"]
        clock = [expiry - 1]
        original = portal._overview

        def delayed(*args):
            out = original(*args)
            clock[0] = expiry
            return out

        with (
            patch.object(saas, "_now", side_effect=lambda: clock[0]),
            patch.object(portal, "_overview", side_effect=delayed),
        ):
            overview = self.call("me").json()
            self.assertEqual(overview["license"]["status"], "expired")
            self.assertIsNone(overview["client_metrics"])

    def test_expiry_during_write_rolls_back_ticket_and_receipt(self):
        expiry = self.call("access").json()["expires_at"]
        clock = [expiry - 1]
        original = saas.tenant_ticket

        def delayed(*args):
            out = original(*args)
            clock[0] = expiry
            return out

        with (
            patch.object(saas, "_now", side_effect=lambda: clock[0]),
            patch.object(saas, "tenant_ticket", side_effect=delayed),
        ):
            r = self.call("ticket", {"title": "Título", "body": "Mensagem"})
            self.assertEqual(r.status_code, 403)
        self.assertEqual(self.call("me").json()["tickets"], [])
        self.assertEqual(
            self.db.execute("SELECT COUNT(*) FROM portal_ops").fetchone()[0], 0
        )
