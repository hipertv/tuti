"""Contratos locais do convite. O transporte de e-mail é interceptado integralmente."""

import concurrent.futures
import os
import re
import secrets
import tempfile
import unittest
import uuid
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

from . import auth, invites, notify, saas


class InvitesTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.path = Path(self.temp.name) / "portal.db"
        self.db = auth.dbopen(self.path)
        self.addCleanup(self.db.close)
        self.key = secrets.token_bytes(32)
        auth.init(self.db)
        saas.init(self.db)
        # Apenas a tabela de vínculo utilizada por este serviço. O teste HTTP usa portal.init.
        self.db.execute("""CREATE TABLE portal_users(company_id TEXT PRIMARY KEY REFERENCES saas_companies(id),
                         username TEXT UNIQUE COLLATE NOCASE,pw TEXT,responsible TEXT,channel TEXT,contact TEXT,
                         UNIQUE(channel,contact))""")
        invites.init(self.db)
        self.write("settings", base_domain="example.org")
        self.write(
            "integration",
            company_id="",
            provider="smtp",
            enabled=True,
            secret=secrets.token_hex(16),
            config={
                "host": "mail.example.org",
                "port": "465",
                "user": "lab",
                "sender": "sender@example.org",
            },
        )
        self.plan = self.write(
            "plan", name="Assinatura", amount_cents=200, duration_days=90
        )
        self.a, self.b = [
            self.write(
                "company",
                name=name,
                slug=name,
                email=name + "@example.org",
                plan_id=self.plan,
                trial=False,
                brand="Marca",
                color="#123456",
            )
            for name in ("primeira", "segunda")
        ]
        self.env = patch.dict(
            os.environ,
            GESTOR_PORTAL_ORIGIN="https://example.org",
            GESTOR_NOTIFY_HOSTS="mail.example.org",
        )
        self.env.start()
        self.addCleanup(self.env.stop)
        self.mail = patch.object(notify, "send")
        self.send = self.mail.start()
        self.addCleanup(self.mail.stop)
        self.form = {
            "username": "titular",
            "responsible": "Responsável",
            "password": secrets.token_urlsafe(24),
        }
        self.clock = 1_800_000_000
        self.timer = patch.object(auth, "now", side_effect=lambda: self.clock)
        self.timer.start()
        self.addCleanup(self.timer.stop)

    def write(self, action, **d):
        return saas.dispatch(
            self.db, self.key, "gestao", "saas." + action, d, str(uuid.uuid4())
        )["id"]

    def invite(self, rid=None, cid=None):
        result = invites.invite(
            self.db, self.key, cid or self.a, "gestao", rid or str(uuid.uuid4())
        )
        self.assertEqual(result, {"sent": True, "expires_at": self.clock + 86400})
        url = self.send.call_args.args[-1].splitlines()[-1]
        self.form["invite"] = url.split("#convite=")[1]
        return url

    def accept(self, cid=None, db=None, **extra):
        return invites.accept(
            db or self.db, self.key, cid or self.a, {**self.form, **extra}, "127.0.0.1"
        )

    def challenge(self):
        self.assertEqual(
            self.accept(), {"confirm": True, "expires_at": self.clock + 600}
        )
        return re.search(r"digite ([0-9]{6})", self.send.call_args.args[-1]).group(1)

    def test_two_steps_repeat_and_no_plaintext(self):
        old = saas.company(self.db, self.a)
        rid = str(uuid.uuid4())
        url = self.invite(rid)
        self.assertTrue(url.startswith("https://primeira.example.org/#convite="))
        self.assertEqual(
            self.send.call_args.args[2:4], ("smtp", "primeira@example.org")
        )
        self.assertEqual(self.invite(rid), url)
        self.assertEqual(self.send.call_count, 1)
        otp = self.challenge()
        self.assertEqual(self.challenge(), otp)
        self.assertEqual(self.send.call_count, 2)
        self.assertEqual(
            self.db.execute("SELECT count(*) FROM portal_users").fetchone()[0], 0
        )
        self.assertEqual(self.accept(otp=otp), {"ok": True})
        user = self.db.execute("SELECT * FROM portal_users").fetchone()
        self.assertEqual(user["company_id"], self.a)
        self.assertTrue(auth.matches(self.form["password"], user["pw"]))
        new = saas.company(self.db, self.a)
        self.assertEqual(new, {**old, "generation": old["generation"] + 1})
        with self.assertRaises(ValueError):
            self.accept(otp=otp)
        with self.assertRaises(ValueError):
            self.invite()
        dump = "\n".join(self.db.iterdump())
        self.assertFalse(self.form["password"] in dump or self.form["invite"] in dump)
        self.assertIsNone(
            self.db.execute("SELECT code FROM portal_invites").fetchone()[0]
        )

    def test_wrong_company_and_payload(self):
        self.invite()
        with self.assertRaises(ValueError):
            self.accept(cid=self.b)
        with self.assertRaises(ValueError):
            self.accept(company_id=self.b)
        otp = self.challenge()
        with self.assertRaises(ValueError):
            self.accept(otp=otp, username="outro")
        with self.assertRaises(ValueError):
            self.accept(otp=otp, password=secrets.token_urlsafe(20))
        self.assertTrue(self.accept(otp=otp)["ok"])

    def test_expiry(self):
        self.invite()
        otp = self.challenge()
        self.clock += 600
        with self.assertRaises(ValueError):
            self.accept(otp=otp)
        self.challenge()
        self.clock += 86400
        with self.assertRaises(ValueError):
            self.accept()

    def test_reissue_and_generation(self):
        self.invite()
        first = self.form["invite"]
        self.invite()
        with self.assertRaises(ValueError):
            self.accept(invite=first)
        otp = self.challenge()
        self.write("license", id=self.a, op="revoke")
        with self.assertRaises(ValueError):
            self.accept(otp=otp)

    def test_change_email(self):
        self.invite()
        otp = self.challenge()
        self.write("company", id=self.a, email="novo@example.org")
        with self.assertRaises(ValueError):
            self.accept(otp=otp)

    def test_attempt_limit(self):
        self.invite()
        otp = self.challenge()
        wrong = f"{(int(otp) + 1) % 1_000_000:06d}"
        for _ in range(5):
            with self.assertRaises(ValueError):
                self.accept(otp=wrong)
        with self.assertRaises(ValueError):
            self.accept(otp=otp)

    def test_send_limit(self):
        for _ in range(3):
            self.invite()
        with self.assertRaises(auth.Denied):
            self.invite()
        self.assertEqual(self.send.call_count, 3)

    def test_origin_and_suspension(self):
        for origin in (
            "https://outro.example.org",
            "http://example.org",
            "https://example.org/rota",
        ):
            with (
                patch.dict(os.environ, GESTOR_PORTAL_ORIGIN=origin),
                self.assertRaises(ValueError),
            ):
                self.invite()
        self.write("license", id=self.a, op="suspend")
        with self.assertRaises(ValueError):
            self.invite()
        self.assertFalse(self.send.called)

    def test_delivery_unknown(self):
        rid = str(uuid.uuid4())
        self.send.side_effect = TimeoutError("offline")
        with self.assertRaisesRegex(ValueError, "Envio não confirmado"):
            self.invite(rid)
        with self.assertRaises(ValueError):
            self.invite(rid)
        self.assertEqual(self.send.call_count, 1)
        self.assertEqual(
            self.db.execute("SELECT state FROM portal_invites").fetchone()[0], "failed"
        )

    def test_concurrent_accept(self):
        self.invite()
        otp = self.challenge()

        def run(_):
            with closing(auth.dbopen(self.path)) as db:
                try:
                    return bool(self.accept(db=db, otp=otp))
                except ValueError:
                    return False

        with concurrent.futures.ThreadPoolExecutor(max_workers=3) as pool:
            self.assertEqual(sum(pool.map(run, range(3))), 1)
        self.assertEqual(
            self.db.execute("SELECT count(*) FROM portal_users").fetchone()[0], 1
        )
