"""Integração local do cadastro do titular, com SQLite em disco e sem chamadas externas."""

import concurrent.futures
import datetime as dt
import json
import secrets
import tempfile
import unittest
import uuid
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

from cryptography.exceptions import InvalidTag

from . import auth, business, clients, portal, saas


def uid():
    return str(uuid.uuid4())


class Clientes(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / "catalogo"
        self.key = secrets.token_bytes(32)
        self.password = secrets.token_urlsafe(25)
        self.db = auth.dbopen(self.path)
        self.addCleanup(self.db.close)
        auth.init(self.db)
        saas.init(self.db)
        portal.init(self.db)
        self.license = self.admin(
            "plan", name="Licença teste", amount_cents=100, duration_days=30
        )
        self.a, self.b = [self.company(n) for n in ["alpha", "beta"]]
        self.plan_data = dict(
            name="Plano teste",
            server_id=self.a,
            price_cents=1234,
            connections=2,
            amount=1,
            unit="months",
            trial=False,
            adult=False,
            active=True,
        )
        self.plan = self.op("plan", self.plan_data)["id"]
        self.base = dict(
            username="local01",
            name="Cadastro de teste",
            email="teste@example.org",
            password=self.password,
            plan_id=self.plan,
            plan_revision=1,
        )

    def admin(self, action, **data):
        return saas.dispatch(self.db, self.key, "admin", "saas." + action, data, uid())[
            "id"
        ]

    def company(self, name):
        c = self.admin(
            "company",
            name=name,
            slug=name,
            email=name + "@example.org",
            plan_id=self.license,
        )
        self.db.execute(
            "INSERT INTO portal_users(company_id,username) VALUES(?,?)", (c, c)
        )
        self.db.execute(
            "INSERT INTO portal_servers(company_id,id,name) VALUES(?,?,?)", (c, c, name)
        )
        return c

    def business(self, action, **d):
        return business.dispatch(
            self.db, self.a, 1, self.a, "business." + action, d, uid()
        )["id"]

    def op(
        self,
        action,
        data=None,
        *,
        company=None,
        actor=None,
        generation=1,
        rid=None,
        db=None,
    ):
        c = company or self.a
        return clients.dispatch(
            db or self.db,
            self.key,
            c,
            generation,
            actor or c,
            "clients." + action,
            data or {},
            rid or uid(),
        )

    def test_edit_preserves_scope_values_and_secret(self):
        r = self.business(
            "reseller", username="revenda", server_ids=[self.a], initial_hundredths=1000
        )
        i = self.op(
            "save",
            self.base | dict(reseller_id=r, price_cents=7, expires_at=2000000000),
        )["id"]
        self.op(
            "save",
            dict(id=i, revision=1, plan_id=self.plan, plan_revision=1, name="Alterado"),
        )
        result = self.op("read")
        row = result["items"][0]
        self.assertEqual(
            (row["name"], row["reseller_id"], row["price_cents"], row["expires_at"]),
            ("Alterado", r, 7, 2000000000),
        )
        self.assertEqual(row["email"], self.base["email"])
        self.assertEqual(row["remote"], "unlinked")
        self.assertNotIn(self.password, json.dumps(result))
        self.assertNotIn("box", row)
        encrypted = self.db.execute(
            "SELECT box FROM panel_clients WHERE id=?", (i,)
        ).fetchone()[0]
        self.assertNotIn(self.password.encode(), encrypted)
        context = "client:" + self.a + ":" + i
        self.assertEqual(
            auth.unseal(self.key, encrypted, context), self.password.encode()
        )
        self.assertRaises(
            InvalidTag, auth.unseal, self.key, encrypted, "client:" + self.b + ":" + i
        )
        self.assertRaises(InvalidTag, auth.unseal, self.key, encrypted, context + "x")
        replacement = secrets.token_urlsafe(26)
        self.op(
            "save",
            dict(
                id=i,
                revision=2,
                plan_id=self.plan,
                plan_revision=1,
                password=replacement,
            ),
        )
        changed = self.db.execute(
            "SELECT box FROM panel_clients WHERE id=?", (i,)
        ).fetchone()[0]
        self.assertEqual(auth.unseal(self.key, changed, context), replacement.encode())
        for table in ("portal_ops", "panel_journal", "admin_events"):
            for row in self.db.execute("SELECT * FROM " + table):
                self.assertNotIn(self.password, str(tuple(row)))
                self.assertNotIn(replacement, str(tuple(row)))

    def test_suspension_renew_and_replay(self):
        i = self.op("save", self.base | dict(expires_at=1))["id"]
        self.assertEqual(self.op("read")["items"][0]["status"], "expired")
        self.op("suspend", dict(id=i, revision=1, suspended=True))
        self.assertEqual(self.op("read")["items"][0]["status"], "suspended")
        q = dict(id=i, revision=2, plan_id=self.plan, plan_revision=1, confirm=True)
        self.assertRaises(ValueError, self.op, "renew", q)
        self.op("suspend", dict(id=i, revision=2, suspended=False))
        self.assertRaises(ValueError, self.op, "renew", q)
        req = uid()
        q["revision"] = 3
        renewed = self.op("renew", q, rid=req)
        with closing(auth.dbopen(self.path)) as db:
            self.assertEqual(self.op("renew", q, rid=req, db=db), renewed)
        self.assertRaises(
            ValueError, self.op, "renew", q | dict(confirm=False), rid=req
        )
        self.assertRaises(ValueError, self.op, "renew", q)
        result = self.op("read")
        self.assertEqual(result["items"][0]["status"], "active")
        self.assertEqual(result["history"][0]["old_expiry"], 1)
        self.assertEqual(result["history"][0]["new_expiry"], renewed["expires_at"])
        self.assertEqual(
            sum(h["operation"] == "clients.renew" for h in result["history"]), 1
        )

    def test_scope_and_plan(self):
        i = self.op("save", self.base)["id"]
        self.assertEqual(self.op("read", company=self.b)["total"], 0)
        self.assertRaises(ValueError, self.op, "read", actor=self.b)
        self.assertRaises(ValueError, self.op, "save", self.base, company=self.b)
        self.assertRaises(
            ValueError,
            self.op,
            "suspend",
            dict(id=i, revision=1, suspended=True),
            company=self.b,
        )
        self.assertRaises(
            ValueError, self.op, "plan", self.plan_data | dict(server_id=self.b)
        )
        self.assertRaises(
            ValueError,
            self.op,
            "save",
            self.base | dict(username="outra", reseller_id="fora"),
        )
        self.assertRaises(
            ValueError, self.op, "save", self.base | dict(username="LOCAL01")
        )
        self.op("plan", self.plan_data | dict(id=self.plan, revision=1, active=False))
        self.assertRaises(
            ValueError,
            self.op,
            "save",
            self.base | dict(username="outra", plan_revision=2),
        )

    def test_license_and_generation(self):
        self.admin("plan", id=self.license, client_limit=1)
        i = self.op("save", self.base)["id"]
        self.assertRaises(
            ValueError, self.op, "save", self.base | dict(username="outra")
        )
        self.op("save", self.base | dict(id=i, revision=1))
        for g in [None, True, 0, 2]:
            self.assertRaises(ValueError, self.op, "read", generation=g)
        expiry = saas.company(self.db, self.a)["expires_at"]
        with patch.object(saas, "_now", return_value=expiry):
            self.assertRaises(ValueError, self.op, "read")
            self.assertRaises(
                ValueError, self.op, "suspend", dict(id=i, revision=2, suspended=True)
            )
        self.admin("license", id=self.a, op="suspend")
        self.assertRaises(ValueError, self.op, "read", generation=2)

    def test_branch_limits_and_inherited_blocks(self):
        root = self.business(
            "reseller",
            username="origem1",
            initial_hundredths=1000,
            server_ids=[self.a],
            max_clients=1,
        )
        child = self.business(
            "reseller",
            username="filha01",
            initial_hundredths=1000,
            parent_id=root,
            server_ids=[self.a],
        )
        i = self.op("save", self.base | dict(reseller_id=child))["id"]
        self.assertRaises(
            ValueError,
            self.op,
            "save",
            self.base | dict(username="outra", reseller_id=root),
        )
        self.business("block", id=root, blocked=True)
        row = self.op("read")["items"][0]
        self.assertEqual(row["status"], "suspended")
        self.assertTrue(row["inherited"])
        self.assertRaises(
            ValueError,
            self.op,
            "renew",
            dict(id=i, revision=1, plan_id=self.plan, plan_revision=1, confirm=True),
        )
        self.op("suspend", dict(id=i, revision=1, suspended=True))
        self.business("block", id=root, blocked=False)
        row = self.op("read")["items"][0]
        self.assertFalse(row["inherited"])
        self.assertEqual(row["status"], "suspended")
        self.assertRaises(
            ValueError, self.business, "reseller", id=child, server_ids=[]
        )

    def test_calendar(self):
        def epoch(s):
            return int(dt.datetime.fromisoformat(s).replace(tzinfo=saas.SP).timestamp())

        for start, n, u, end in [
            ("2028-01-31T18:45", 1, "months", "2028-02-29T18:45"),
            ("2027-01-31T18:45", 1, "months", "2027-02-28T18:45"),
            ("2028-02-29T18:45", 1, "years", "2029-02-28T18:45"),
            ("2027-12-31T23:50", 15, "minutes", "2028-01-01T00:05"),
            ("2027-12-31T20:00", 5, "hours", "2028-01-01T01:00"),
            ("2027-12-31T20:00", 1, "days", "2028-01-01T20:00"),
        ]:
            self.assertEqual(
                clients.advance(epoch(start), dict(amount=n, unit=u)), epoch(end)
            )
        self.assertRaises(
            ValueError, clients.advance, 4102444799, dict(amount=1, unit="days")
        )

    def test_trial_conversion_and_filters(self):
        trial = self.op(
            "plan", self.plan_data | dict(name="Teste curto", trial=True, unit="hours")
        )["id"]
        i = self.op("save", self.base | dict(plan_id=trial))["id"]
        self.assertEqual(
            self.op("read", dict(trial=True, status="trial", q="TESTE"))["total"], 1
        )
        self.assertEqual(clients.metrics(self.db, self.a)["trial"], 1)
        q = dict(id=i, revision=1, plan_id=self.plan, plan_revision=1, confirm=True)
        self.op("renew", q)
        self.assertEqual(
            self.op("read", dict(trial=False, status="active", connections=2))["total"],
            1,
        )
        self.assertEqual(self.op("read", dict(expires_to=1))["total"], 0)
        self.assertRaises(
            ValueError, self.op, "renew", q | dict(revision=2, plan_id=trial)
        )
        self.assertRaises(
            ValueError,
            self.op,
            "save",
            dict(id=i, revision=2, plan_id=trial, plan_revision=1),
        )

    def test_generator_and_duplicate_reservation(self):
        self.op("rules", dict(format="mixed", length=20, blocked=["AbC"]))
        for fmt in ("letters", "numbers", "mixed"):
            u = self.op("suggest", dict(format=fmt, length=20, server_id=self.a))[
                "username"
            ]
            self.assertEqual(len(u), 20)
            self.assertNotIn("abc", u.lower())
            self.assertEqual(u.isalpha(), fmt == "letters")
            self.assertEqual(u.isdigit(), fmt == "numbers")
        self.assertRaises(
            ValueError, self.op, "save", self.base | dict(username="ABC123")
        )
        self.assertRaises(
            ValueError, self.op, "save", self.base | dict(password="curta")
        )
        req = uid()

        def save(_):
            with closing(auth.dbopen(self.path)) as db:
                return self.op("save", self.base, rid=req, db=db)["id"]

        with concurrent.futures.ThreadPoolExecutor(max_workers=5) as pool:
            self.assertEqual(len(set(pool.map(save, range(10)))), 1)
        self.assertEqual(self.op("read")["total"], 1)
        self.assertRaises(
            ValueError, self.op, "save", self.base | dict(name="Outro"), rid=req
        )

    def test_search_and_counters(self):
        self.op("save", self.base | dict(name="João 100%_"))
        self.op(
            "save",
            self.base
            | dict(username="outra_conta", name="João 100 reais", expires_at=100),
        )
        self.assertEqual(self.op("read", dict(q="JOÃO"))["total"], 2)
        self.assertEqual(self.op("read", dict(q="%_"))["total"], 1)
        self.assertEqual(self.op("read", dict(status="expired"))["total"], 1)
        m = clients.metrics(self.db, self.a)
        self.assertEqual((m["total"], m["expired"], m["new_30d"]), (2, 1, 2))
        self.assertEqual(sum(d["count"] for d in m["by_day"]), 2)

    def test_atomic_history_and_pagination(self):
        self.db.execute("""CREATE TRIGGER falha BEFORE INSERT ON panel_journal
                      BEGIN SELECT RAISE(ABORT,'interrupção local'); END""")
        req = uid()
        self.assertRaises(ValueError, self.op, "save", self.base, rid=req)
        self.assertEqual(self.op("read")["total"], 0)
        self.db.execute("DROP TRIGGER falha")
        self.op("save", self.base, rid=req)
        for i in range(25):
            self.op("save", self.base | dict(username="conta" + str(i)))
        first = self.op("read")
        last = self.op("read", dict(page=2))
        self.assertEqual(
            (first["total"], len(first["items"]), len(last["items"])), (26, 25, 1)
        )
        self.assertNotIn(last["items"][0]["id"], {r["id"] for r in first["items"]})
