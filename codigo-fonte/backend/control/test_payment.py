"""Contratos offline. O transporte é interceptado antes de qualquer comunicação externa."""

import hashlib
import hmac
import json
import os
import secrets
import sqlite3
import time
import unittest
import uuid
from unittest.mock import patch

import httpx

from . import payment, saas


class PaymentTest(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(":memory:", isolation_level=None)
        self.addCleanup(self.db.close)
        self.key = secrets.token_bytes(32)
        self.signing = secrets.token_urlsafe(32)
        self.token = secrets.token_urlsafe(32)
        saas.init(self.db)
        payment.init(self.db)
        self.pid = self.write(
            "plan",
            name="Contrato",
            amount_cents=1051,
            duration_days=31,
            discount_active=True,
            discount_percent=50,
        )
        self.cid = self.write(
            "company", name="Teste", email="local@example.org", plan_id=self.pid
        )
        self.write(
            "integration",
            company_id="",
            provider="mercado_pago",
            enabled=True,
            secret=self.token,
            config={"merchant": "90"},
        )
        self.write(
            "integration",
            company_id="",
            provider="mercado_pago_webhook",
            enabled=True,
            secret=self.signing,
        )
        self.env = patch.dict(
            os.environ, GESTOR_MP_MODE="sandbox", GESTOR_MP_APPROVED=""
        )
        self.env.start()
        self.addCleanup(self.env.stop)
        self.calls = []
        self.pref = {}
        self.payment = {
            "id": 500,
            "collector_id": 90,
            "currency_id": "BRL",
            "transaction_amount": "5.26",
            "live_mode": False,
            "transaction_amount_refunded": 0,
            "status": "approved",
            "order": {"type": "mercadopago", "id": "91"},
        }
        self.extra = {}
        self.delay = False
        self.search = True
        self.origin = "https://portal.example.org"
        self.rid = str(uuid.uuid4())
        self.transport = patch.object(
            httpx.HTTPTransport, "handle_request", side_effect=self.remote
        )
        self.transport.start()
        self.addCleanup(self.transport.stop)

    def write(self, action, **data):
        return saas.dispatch(
            self.db, self.key, "admin", "saas." + action, data, str(uuid.uuid4())
        )["id"]

    def remote(self, req):
        self.assertEqual(req.url.host, "api.mercadopago.com")
        self.assertTrue(req.headers["Authorization"] == "Bearer " + self.token)
        self.calls.append((req.method, req.url.path))
        path = req.url.path
        if req.method == "POST":
            self.assertEqual(path, "/checkout/preferences")
            body = json.loads(req.content)
            self.oid = body["external_reference"]
            self.assertEqual(req.headers["X-Idempotency-Key"], self.oid)
            self.assertEqual(body["items"][0]["unit_price"], 5.26)
            self.assertEqual(
                body["notification_url"],
                self.origin + "/api/payment?source_news=webhooks",
            )
            self.pref = dict(
                body,
                id="pref-1",
                collector_id=90,
                sandbox_init_point="https://sandbox.mercadopago.com.br/checkout/v1/redirect?pref_id=pref-1",
            )
            self.pref.update(self.extra)
            self.payment["external_reference"] = self.oid
            if self.delay:
                raise httpx.ReadTimeout("offline")
            return httpx.Response(201, json=self.pref)
        if path == "/checkout/preferences/search":
            return httpx.Response(
                200,
                json={
                    "total": int(self.search),
                    "elements": [self.pref] if self.search else [],
                },
            )
        if path == "/checkout/preferences/pref-1":
            return httpx.Response(200, json=self.pref)
        if path == "/v1/payments/search":
            return httpx.Response(
                200, json={"paging": {"total": 1}, "results": [self.payment]}
            )
        if path == "/v1/payments/" + str(self.payment["id"]):
            return httpx.Response(200, json=self.payment)
        if path == "/merchant_orders/91":
            return httpx.Response(
                200,
                json={
                    "id": 91,
                    "collector": {"id": 90},
                    "external_reference": self.oid,
                    "preference_id": "pref-1",
                    "payments": [{"id": self.payment["id"], "status": "approved"}],
                },
            )
        self.fail("Rota não prevista.")

    def checkout(self, rid=None):
        return payment.checkout(
            self.db, self.key, self.cid, self.pid, rid or self.rid, self.origin
        )

    def sign(self, ts=None):
        ts = ts or int(time.time())
        pid = str(self.payment["id"])
        req = uuid.uuid4().hex
        manifest = f"id:{pid};request-id:{req};ts:{ts};".encode()
        sig = hmac.new(self.signing.encode(), manifest, hashlib.sha256).hexdigest()
        return (
            {"data.id": pid, "type": "payment"},
            {"x-request-id": req, "x-signature": f"ts={ts},v1={sig}"},
            {"type": "payment", "data": {"id": pid}},
        )

    def hook(self, *args):
        return payment.webhook(self.db, self.key, *(args or self.sign()))["status"]

    def reconcile(self):
        return payment.reconcile(self.db, self.key, self.oid)["status"]

    def company(self):
        return saas.company(self.db, self.cid)

    def test_disabled_by_default_and_separate_opt_in(self):
        for mode in ("", "live", "other"):
            os.environ["GESTOR_MP_MODE"] = mode
            self.assertFalse(payment.enabled(self.db, self.key))
            with self.assertRaises(ValueError):
                self.checkout()
        self.assertEqual(self.calls, [])

    def test_revoked_generation_cannot_reserve_or_reopen_payment(self):
        before = self.company()["generation"]
        self.write("license", id=self.cid, op="revoke")
        args = (self.db, self.key, self.cid, self.pid, self.rid, self.origin)
        with self.assertRaises(ValueError):
            payment.checkout(*args, generation=before)
        self.assertEqual(self.calls, [])
        current = self.company()["generation"]
        payment.checkout(*args, generation=current)
        with self.assertRaises(ValueError):
            payment.checkout(*args, generation=before)
        self.assertEqual(len(self.calls), 1)

    def test_cycle_snapshot_duplicate_and_refund(self):
        c = self.company()
        checkout = self.checkout()
        self.assertEqual(checkout, self.checkout())
        self.assertEqual(checkout, self.checkout(str(uuid.uuid4())))
        self.assertEqual(len(self.calls), 1)
        self.assertEqual(c, self.company())
        self.payment["status"] = "pending"
        self.assertEqual(self.hook(), "pending")
        self.assertEqual(c, self.company())
        self.write(
            "plan", id=self.pid, amount_cents=2500, duration_days=365, active=False
        )
        self.payment["status"] = "approved"
        self.assertEqual(self.hook(*self.sign(int(time.time() * 1000))), "paid")
        paid = self.company()
        self.assertEqual(paid["expires_at"], saas._end(c["expires_at"] + 31 * 86400))
        self.assertEqual(self.hook(), "paid")
        self.assertEqual(self.reconcile(), "paid")
        self.assertEqual(self.company(), paid)
        with self.assertRaises(ValueError):
            self.checkout()
        self.payment["transaction_amount_refunded"] = "1.00"
        self.assertEqual(self.hook(), "review")
        self.assertEqual(self.company(), paid)
        self.assertEqual(
            self.db.execute("SELECT COUNT(*) FROM saas_fulfilled").fetchone()[0], 1
        )
        self.assertEqual(
            self.db.execute("SELECT url FROM portal_orders").fetchone()[0], ""
        )

    def test_timeout_recovery_get_only(self):
        self.delay = True
        with self.assertRaises(OSError):
            self.checkout()
        with self.assertRaises(ValueError):
            self.checkout(str(uuid.uuid4()))
        self.search = False
        with self.assertRaises(OSError):
            self.reconcile()
        self.search = True
        self.assertEqual(self.reconcile(), "paid")
        self.assertEqual(sum(m == "POST" for m, _ in self.calls), 1)

    def test_wrong_amount(self):
        self.checkout()
        self.payment["transaction_amount"] = "5.261"
        self.assertEqual(self.hook(), "review")
        self.assertTrue(self.company()["trial"])

    def test_wrong_account(self):
        self.checkout()
        self.payment["collector_id"] = 91
        self.assertEqual(self.hook(), "review")
        self.assertTrue(self.company()["trial"])

    def test_wrong_mode(self):
        self.checkout()
        self.payment["live_mode"] = True
        self.assertEqual(self.hook(), "review")
        self.assertTrue(self.company()["trial"])

    def test_wrong_currency(self):
        self.checkout()
        self.payment["currency_id"] = "USD"
        self.assertEqual(self.hook(), "review")
        self.assertTrue(self.company()["trial"])

    def test_invalid_notification(self):
        self.checkout()
        mismatched = self.sign()
        mismatched[2]["data"]["id"] = "501"
        unsigned = self.sign()
        unsigned[1].pop("x-signature")
        for args in (mismatched, unsigned, self.sign(int(time.time()) - 3600)):
            with self.assertRaises(ValueError):
                self.hook(*args)
        self.assertEqual(len(self.calls), 1)

    def test_preference_mismatch(self):
        self.extra["collector_id"] = 91
        with self.assertRaises(OSError):
            self.checkout()
        self.assertEqual(
            self.db.execute("SELECT status FROM portal_orders").fetchone()[0],
            "uncertain",
        )
        self.assertTrue(self.company()["trial"])

    def test_different_payment_same_order(self):
        self.checkout()
        self.assertEqual(self.hook(), "paid")
        c = self.company()
        self.payment["id"] = 501
        self.assertEqual(self.hook(), "review")
        self.assertEqual(self.company(), c)

    def test_manual_suspension_survives_settlement(self):
        self.checkout()
        self.write("license", id=self.cid, op="suspend")
        self.assertEqual(self.hook(), "paid")
        self.assertEqual(self.company()["status"], "suspended")

    def test_changed_cycle(self):
        self.checkout()
        self.write("license", id=self.cid, op="renew")
        c = self.company()
        self.assertEqual(self.hook(), "review")
        self.assertEqual(self.company(), c)

    def test_atomic_rollback(self):
        self.checkout()
        c = self.company()
        self.db.execute("""CREATE TRIGGER interrupt_test BEFORE UPDATE OF paid_at ON portal_orders
                           BEGIN SELECT RAISE(ABORT,'interrupt'); END""")
        with self.assertRaises(sqlite3.IntegrityError):
            self.hook()
        self.assertEqual(self.company(), c)
        self.assertEqual(
            self.db.execute("SELECT COUNT(*) FROM saas_fulfilled").fetchone()[0], 0
        )
        self.db.execute("DROP TRIGGER interrupt_test")
        self.assertEqual(self.hook(), "paid")

    def test_lab_amounts_and_modes_are_separate(self):
        self.checkout()
        self.assertEqual(self.hook(), "paid")
        view = saas.dispatch(self.db, self.key, "admin", "saas.read", {})
        self.assertIsNone(view["metrics"]["revenue_cents"])
        self.assertEqual(view["metrics"]["sandbox_cents"], 526)
        self.assertEqual(view["orders"][0]["mode"], "sandbox")
        os.environ.update(GESTOR_MP_MODE="live", GESTOR_MP_APPROVED="YES")
        self.assertFalse(payment.enabled(self.db, self.key))

    def test_missing_notification_can_be_reconciled(self):
        self.checkout()
        self.assertEqual(self.reconcile(), "paid")
        self.assertEqual(self.hook(), "paid")
        self.assertEqual(
            self.db.execute("SELECT COUNT(*) FROM saas_fulfilled").fetchone()[0], 1
        )
