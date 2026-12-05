"""Dados efêmeros exclusivos dos testes de contrato. Nenhuma chamada externa."""

import concurrent.futures
import json
import secrets
import sqlite3
import tempfile
import unittest
import uuid
from contextlib import closing
from datetime import datetime
from pathlib import Path
from unittest.mock import patch

from . import saas


class SaaSTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path = Path(self.tmp.name) / "db"
        self.db = sqlite3.connect(self.path, isolation_level=None)
        self.addCleanup(self.db.close)
        saas.init(self.db)
        self.key = secrets.token_bytes(32)
        self.plan = self.write(
            "plan",
            name="Plano",
            amount_cents=1001,
            duration_days=30,
            discount_active=True,
            discount_percent=50,
            features=["crm"],
        )
        self.a = self.add("abc")
        self.b = self.add("xyz")

    def write(self, action, **data):
        return saas.dispatch(
            self.db, self.key, "gestao", "saas." + action, data, str(uuid.uuid4())
        )["id"]

    def read(self):
        return saas.dispatch(self.db, self.key, "gestao", "saas.read", {})

    def add(self, slug, **extra):
        return self.write(
            "company",
            name=slug,
            email=slug + "@example.org",
            slug=slug,
            plan_id=self.plan,
            **extra,
        )

    def test_schema_price_limits(self):
        saas.init(self.db)
        self.assertEqual(saas.plan(self.db, self.plan)["final_cents"], 501)
        self.write("plan", id=self.plan, discount_active=False)
        self.assertEqual(saas.plan(self.db, self.plan)["final_cents"], 1001)
        for invalid in (
            {"amount_cents": 99},
            {"duration_days": 3661},
            {"discount_percent": 51},
            {"client_limit": -1},
            {"active": 1},
            {"amount_cents": 100.0},
            {"ai_limit": True},
        ):
            with self.assertRaises(ValueError):
                self.write("plan", id=self.plan, **invalid)
        self.write("plan", id=self.plan, active=False)
        with self.assertRaises(ValueError):
            self.add("def")
        self.assertTrue(saas.license_state(self.db, self.a)["allowed"])
        self.assertIsNone(self.read()["metrics"]["ai_usage"])
        self.assertIsNone(self.read()["orders"])

    def test_domains(self):
        self.write("settings", base_domain="example.org")
        for slug in ("admin", "ABc", "a", "a.b", "a-", "x" * 31):
            with self.assertRaises(ValueError):
                self.add(slug)
        with self.assertRaises(ValueError):
            self.add("def", custom_domain="abc.example.org")
        self.write("company", id=self.a, custom_domain="custom.example.net")
        with self.assertRaises(ValueError):
            self.write("company", id=self.b, custom_domain="CUSTOM.EXAMPLE.NET")
        with self.assertRaises(ValueError):
            self.write("settings", base_domain="example.net")
        self.assertEqual(saas.company(self.db, self.a)["hostname"], "abc.example.org")
        self.db.execute("CREATE TABLE portal_users(company_id TEXT)")
        self.db.execute("INSERT INTO portal_users VALUES(?)", (self.a,))
        with self.assertRaises(ValueError):
            self.write("company", id=self.a, slug="novo")
        self.assertTrue(
            next(c for c in self.read()["companies"] if c["id"] == self.a)["has_owner"]
        )

    def test_license(self):
        for hours in (0, 721, "1", False):
            with self.assertRaises(ValueError):
                self.write("settings", trial_hours=hours)
        self.write("settings", trial_hours=1)
        start = 1_800_000_000
        with patch.object(saas, "_now", return_value=start):
            tenant = self.add("novo")
            self.assertEqual(saas.company(self.db, tenant)["expires_at"], start + 3600)
        with patch.object(saas, "_now", return_value=start + 3600):
            self.assertEqual(saas.company(self.db, tenant)["status"], "expired")
            with self.assertRaises(ValueError):
                self.write("license", id=tenant, op="activate")
            self.write("license", id=tenant, op="renew", days=30)
            c = saas.company(self.db, tenant)
            due = datetime.fromtimestamp(c["expires_at"], saas.SP)
            self.assertEqual(due.strftime("%H:%M:%S"), "23:59:59")
            self.assertEqual(c["status"], "active")
            self.write("license", id=tenant, op="suspend")
            self.assertFalse(saas.license_state(self.db, tenant)["allowed"])
            self.write("license", id=tenant, op="activate")
            self.assertFalse(
                saas.license_state(self.db, tenant, c["generation"])["allowed"]
            )
            self.write("settings", maintenance=True)
            self.assertFalse(saas.license_state(self.db, tenant)["allowed"])

    def test_concurrent_request(self):
        before = saas.company(self.db, self.a)["generation"]
        rid = str(uuid.uuid4())

        def run(days):
            with closing(sqlite3.connect(self.path, isolation_level=None)) as db:
                return saas.dispatch(
                    db,
                    self.key,
                    "gestao",
                    "saas.license",
                    {"id": self.a, "op": "renew", "days": days},
                    rid,
                )

        with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
            self.assertEqual(list(pool.map(run, [30] * 8)), [{"id": self.a}] * 8)
        self.assertEqual(saas.company(self.db, self.a)["generation"], before + 1)
        with self.assertRaises(ValueError):
            run(60)

    def test_scope_and_cipher(self):
        secret = secrets.token_urlsafe(32)
        for scope in ("", self.a):
            self.write(
                "integration",
                company_id=scope,
                provider="api_football",
                config={"season": "2026"},
                secret=secret,
                enabled=True,
            )
        self.write(
            "integration",
            company_id=self.a,
            provider="api_football",
            config={"season": "2027"},
            enabled=True,
        )
        self.assertNotIn(secret, json.dumps(self.read()))
        self.assertNotIn(secret.encode(), self.path.read_bytes())

        def get(scope, key=self.key):
            return saas.get_integration(self.db, key, scope, "api_football")

        self.assertEqual(get(self.a), {"config": {"season": "2027"}, "secret": secret})
        with self.assertRaises(ValueError):
            get(self.b)
        with self.assertRaises(ValueError):
            get(self.a, secrets.token_bytes(32))
        self.write("license", id=self.a, op="suspend")
        with self.assertRaises(ValueError):
            get(self.a)
        self.write("license", id=self.a, op="activate")
        self.db.execute(
            "UPDATE saas_integrations SET company_id=? WHERE company_id=?",
            (self.b, self.a),
        )
        with self.assertRaises(ValueError):
            get(self.b)

    def test_ticket_and_feed(self):
        for scope, active in (("", True), (self.a, True), (self.b, False)):
            self.write(
                "post",
                company_id=scope,
                kind="news",
                title="Aviso",
                body="Texto",
                active=active,
            )
        self.db.execute("BEGIN IMMEDIATE")
        ticket = saas.tenant_ticket(
            self.db, self.a, 1, {"title": "Suporte", "body": "Pergunta"}
        )["id"]
        with self.assertRaises(ValueError):
            saas.tenant_ticket(self.db, self.b, 1, {"id": ticket, "body": "Outra"})
        self.db.commit()
        self.write("ticket", id=ticket, status="closed", body="Resposta")
        a, b = [saas.tenant_feed(self.db, id, 1) for id in (self.a, self.b)]
        self.assertEqual((len(a["posts"]), len(b["posts"]), b["tickets"]), (2, 1, []))
        self.assertEqual(
            [m["author"] for m in a["tickets"][0]["messages"]], ["empresa", "suporte"]
        )
        self.write("license", id=self.a, op="revoke")
        with self.assertRaises(ValueError):
            saas.tenant_feed(self.db, self.a, 1)

    def test_transactional_signup_and_payment(self):
        self.db.execute("BEGIN IMMEDIATE")
        c = saas.register_trial(
            self.db,
            {
                "name": "Teste",
                "email": "teste@example.org",
                "slug": "teste",
                "plan_id": self.plan,
            },
        )
        self.db.rollback()
        with self.assertRaises(ValueError):
            saas.company(self.db, c["id"])
        self.write("license", id=self.a, op="suspend")
        self.db.execute("BEGIN IMMEDIATE")
        first = saas.apply_payment(self.db, self.a, self.plan, 30, "pedido")
        second = saas.apply_payment(self.db, self.a, self.plan, 30, "pedido")
        self.assertEqual(first, second)
        self.assertEqual(first["status"], "suspended")
        with self.assertRaises(ValueError):
            saas.apply_payment(self.db, self.b, self.plan, 30, "pedido")
        self.db.commit()
