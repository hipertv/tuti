"""Testes locais da comparação de datas, sem servidores externos ou cobranças."""

import datetime as dt
import json
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from . import clients, saas, test_clients


def epoch(date):
    return int(dt.datetime.fromisoformat(date).replace(tzinfo=saas.SP).timestamp())


def clock(date):
    return patch.object(clients, "time", SimpleNamespace(time=lambda: epoch(date)))


class RenewalPreview(unittest.TestCase):
    # Reutiliza somente a montagem local de duas empresas e os adaptadores de chamada.
    setUp = test_clients.Clientes.setUp
    admin = test_clients.Clientes.admin
    company = test_clients.Clientes.company
    business = test_clients.Clientes.business
    op = test_clients.Clientes.op

    def new_plan(self, name, **fields):
        return self.op("plan", self.plan_data | {"name": name} | fields)["id"]

    def record(self, expires, source=None, target=None, **fields):
        ident = self.op(
            "save",
            self.base
            | {"plan_id": source or self.plan, "expires_at": epoch(expires)}
            | fields,
        )["id"]
        return {
            "id": ident,
            "revision": 1,
            "plan_id": target or self.plan,
            "plan_revision": 1,
        }

    def preview(self, q, **context):
        return self.op("renew_preview", q, **context)

    def test_engine_bytes(self):
        original = (
            Path(__file__).resolve().parents[1] / "xui-engine" / "xui_renewal_dates.py"
        )
        self.assertEqual(
            Path(clients.xui_renewal_dates.__file__).read_bytes(), original.read_bytes()
        )

    def test_end_of_month_read_only_no_contact(self):
        q = self.record("2028-01-31T18:19:20")
        writes = self.db.total_changes
        with clock("2028-01-01T15:40:00"):
            result = self.preview(q)
        self.assertEqual(self.db.total_changes, writes)
        self.assertEqual(result["timezone"], "America/Sao_Paulo")
        self.assertEqual(result["local"]["expires_at"], epoch("2028-02-29T18:19:20"))
        self.assertEqual(result["engine"]["strategy"], "active_extension")
        self.assertEqual(result["difference_seconds"], 0)
        response = json.dumps(result)
        for field in [
            self.password,
            self.base["username"],
            self.base["email"],
            "box",
            "secret",
            "notes",
        ]:
            self.assertNotIn(field, response)

    def test_expired_rechecked_at_confirmation(self):
        q = self.record("2027-12-10")
        with clock("2028-03-01T10:00:00"):
            result = self.preview(q)
        self.assertEqual(result["engine"]["strategy"], "expired_extension")
        self.assertEqual(result["engine"]["base"], result["as_of"])
        self.assertEqual(result["difference_seconds"], 0)
        with clock("2028-03-01T10:00:45"):
            saved = self.op("renew", q | {"confirm": True})
        self.assertEqual(saved["expires_at"], result["local"]["expires_at"] + 45)

    def test_trial_conversion_keeps_local_rule(self):
        trial = self.new_plan("Teste", trial=True)
        q = self.record("2028-04-06", source=trial)
        with clock("2028-04-01"):
            result = self.preview(q)
            self.assertTrue(result["converting_trial"])
            self.assertEqual(result["engine"]["strategy"], "trial_conversion")
            self.assertEqual(result["engine"]["expires_at"], epoch("2028-05-01"))
            self.assertEqual(result["difference_seconds"], -5 * 86400)
            same = self.preview(q | {"plan_id": trial})
            self.assertFalse(same["converting_trial"])
            self.assertEqual(same["difference_seconds"], 0)
            saved = self.op("renew", q | {"confirm": True})
        self.assertEqual(saved["expires_at"], epoch("2028-05-06"))
        self.assertEqual(self.op("read")["items"][0]["trial"], 0)

    def test_engine_refuses_to_shorten_trial(self):
        q = self.record("2028-05-20", source=self.new_plan("Teste", trial=True))
        with clock("2028-04-01"):
            result = self.preview(q)
        self.assertIsNone(result["engine"])
        self.assertIsNone(result["difference_seconds"])
        self.assertIn("encurtamento", result["engine_reason"])
        self.assertEqual(result["local"]["expires_at"], epoch("2028-06-20"))

    def test_duration_contracts_are_distinct(self):
        q = self.record("2028-03-01")
        with clock("2028-01-01"):
            for unit, n in [
                ("hours", 8761),
                ("days", 367),
                ("months", 13),
                ("years", 2),
            ]:
                with self.subTest(unit=unit):
                    plan = self.new_plan(unit, amount=n, unit=unit)
                    result = self.preview(q | {"plan_id": plan})
                    self.assertIsNone(result["engine"])
                    self.assertIn("duração", result["engine_reason"])
                    self.assertGreater(
                        result["local"]["expires_at"], result["previous"]
                    )
            saved = self.op("renew", q | {"plan_id": plan, "confirm": True})
        self.assertEqual(saved["expires_at"], epoch("2030-03-01"))

    def test_overflow_unavailable(self):
        q = self.record("2099-12-25")
        result = self.preview(q)
        self.assertIsNone(result["engine"])
        self.assertIsNone(result["local"]["expires_at"])
        self.assertIsNone(result["difference_seconds"])
        self.assertRaises(ValueError, self.op, "renew", q | {"confirm": True})

    def test_clock_transition(self):
        q = self.record(
            "2018-11-03T23:30", target=self.new_plan("Horas", unit="hours", amount=2)
        )
        gap = self.record(
            "2018-11-03T00:30",
            target=self.new_plan("Dias", unit="days"),
            username="outra01",
        )
        with clock("2018-11-02"):
            self.assertEqual(self.preview(q)["difference_seconds"], 3600)
            result = self.preview(gap)
            self.assertIsNone(result["engine"])
            self.assertIn("hora", result["engine_reason"])

    def test_tenant_and_authorization(self):
        q = self.record("2028-01-01")
        self.assertRaises(ValueError, self.preview, q, company=self.b)
        self.assertRaises(ValueError, self.preview, q, actor=self.b)
        self.assertRaises(ValueError, self.preview, q, generation=2)
        self.assertRaises(ValueError, self.preview, q | {"company_id": self.a})
        self.assertRaises(ValueError, self.preview, q | {"confirm": True})
        self.assertRaises(ValueError, self.preview, q | {"now": 1})
        self.assertRaises(ValueError, self.preview, q | {"converting_trial": True})
        self.admin("license", id=self.a, op="suspend")
        self.assertRaises(ValueError, self.preview, q, generation=2)

    def test_mismatched_server_and_invalid_plans(self):
        q = self.record("2028-01-01")
        self.db.execute(
            "INSERT INTO portal_servers(company_id,id,name) VALUES(?,?,?)",
            (self.a, "other", "Outro"),
        )
        self.db.commit()
        for plan in [
            self.new_plan("Teste", trial=True),
            self.new_plan("Inativo", active=False),
            self.new_plan("Outro", server_id="other"),
        ]:
            bad = q | {"plan_id": plan}
            self.assertRaises(ValueError, self.preview, bad)
            self.assertRaises(ValueError, self.op, "renew", bad | {"confirm": True})
        self.db.execute(
            "DELETE FROM portal_servers WHERE company_id=? AND id=?", (self.a, self.a)
        )
        self.db.commit()
        self.assertRaises(ValueError, self.preview, q)

    def test_revision_changes_after_preview(self):
        q = self.record("2028-01-01")
        self.preview(q)
        self.op("plan", self.plan_data | {"id": self.plan, "revision": 1, "amount": 2})
        self.assertRaises(ValueError, self.preview, q)
        self.assertRaises(ValueError, self.op, "renew", q | {"confirm": True})
        q["plan_revision"] = 2
        self.preview(q)
        self.op("suspend", {"id": q["id"], "revision": 1, "suspended": True})
        self.assertRaises(ValueError, self.preview, q)
        self.assertRaises(ValueError, self.op, "renew", q | {"confirm": True})
        self.assertRaises(ValueError, self.preview, q | {"revision": 2})

    def test_branch_block_between_preview_and_save(self):
        def dealer(name, parent=""):
            return self.business(
                "reseller",
                username=name,
                parent_id=parent,
                server_ids=[self.a],
                initial_hundredths=1000,
            )

        parent = dealer("matriz01")
        child = dealer("filial01", parent)
        q = self.record("2028-01-01", reseller_id=child)
        self.preview(q)
        self.business("block", id=parent, blocked=True)
        self.assertRaises(ValueError, self.preview, q)
        self.assertRaises(ValueError, self.op, "renew", q | {"confirm": True})
        self.assertEqual(self.op("read")["items"][0]["revision"], 1)
