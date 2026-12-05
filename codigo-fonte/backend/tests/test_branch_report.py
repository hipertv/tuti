"""Carteira, estatísticas e agenda em árvore no banco descartável."""

import json
import unittest
from unittest.mock import patch

from control import test_clients, saas


class BranchReport(unittest.TestCase):
    def setUp(self):
        self.env = t = test_clients.Clientes()
        self.addCleanup(t.doCleanups)
        t.setUp()
        self.now = saas._now()

        def reseller(name, parent=""):
            return t.business(
                "reseller",
                username=name,
                parent_id=parent,
                server_ids=[t.a],
                initial_hundredths=1000,
            )

        self.a = reseller("principal")
        self.b = reseller("segundo", self.a)
        self.c = reseller("terceiro", self.b)
        self.d = reseller("lateral")
        self.e = reseller("semclientes", self.a)
        for i, (rid, seconds) in enumerate(
            [
                ("", 10),
                (self.a, 604801),
                (self.b, 604800),
                (self.c, 0),
                (self.d, 604799),
            ]
        ):
            t.op(
                "save",
                t.base
                | dict(
                    reseller_id=rid,
                    username=f"cliente{i:03d}",
                    price_cents=i + 1,
                    expires_at=self.now + seconds,
                ),
            )

    def read(self, **kw):
        with patch("control.clients.time.time", return_value=self.now):
            return self.env.op("read", kw)

    def report(self, **kw):
        return self.read(branch_report=True, **kw)

    def test_tree_direct_branch_descendants_empty_and_privacy(self):
        r = self.report()
        self.assertEqual((r["root"], r["parent"], r["scope"]), ("", None, "branch"))
        groups = {g["id"]: g for g in r["branches"]}
        self.assertEqual(set(groups), {"", self.a, self.d})
        self.assertTrue(groups[""]["own"])
        m = groups[self.a]
        self.assertFalse(m["own"])
        self.assertEqual(
            [
                m[k]
                for k in (
                    "count",
                    "active",
                    "expired",
                    "connections",
                    "due_7d",
                    "price",
                )
            ],
            [3, 2, 1, 4, 1, 9],
        )
        for value in (
            "cliente000",
            "Cadastro de teste",
            "teste@example.org",
            self.env.password,
            "notes",
            "history",
            "items",
        ):
            self.assertNotIn(value, json.dumps(r))
        for scope, n in [("direct", 1), ("branch", 3), ("descendants", 2)]:
            d = dict(scope=scope, reseller_id=self.a)
            self.assertEqual(self.read(**d)["total"], n)
            buckets = self.report(**d)["branches"]
            self.assertEqual(sum(b["count"] for b in buckets), n)
            self.assertEqual(any(b["own"] for b in buckets), scope != "descendants")
        self.assertEqual(self.read(reseller_id=self.a)["total"], 1)
        self.assertEqual(
            self.report(reseller_id=self.e, scope="descendants")["branches"], []
        )
        self.assertEqual(self.report(reseller_id=self.c)["parent"], self.b)
        self.assertEqual(self.read(reseller_id="", scope="descendants")["total"], 4)

    def test_inherited_suspension_and_shared_filters(self):
        self.env.business("block", id=self.b, blocked=True)
        d = dict(
            scope="branch",
            reseller_id=self.a,
            status="suspended",
            q="CLIENTE",
            expires_from=self.now,
            expires_to=self.now + 604800,
            trial=False,
            server_id=self.env.a,
            plan_id=self.env.plan,
            connections=2,
        )
        rows = self.read(**d)["items"]
        self.assertEqual(len(rows), 2)
        self.assertTrue(all(r["inherited"] for r in rows))
        m = self.report(**d)["branches"][0]
        self.assertEqual(
            [
                m[k]
                for k in (
                    "id",
                    "suspended",
                    "expired",
                    "due_7d",
                    "connections",
                    "price",
                )
            ],
            [self.b, 2, 0, 0, 0, 7],
        )

    def test_complete_counts_and_pagination(self):
        for i in range(28):
            self.env.op(
                "save",
                self.env.base | dict(username=f"extra{i:03d}", reseller_id=self.c),
            )
        d = dict(scope="branch", reseller_id=self.a, q="extra")
        self.assertEqual(self.report(**d)["branches"][0]["count"], 28)
        first, second = (self.read(page=p, **d)["items"] for p in (1, 2))
        self.assertEqual((len(first), len(second)), (25, 3))
        self.assertEqual(len({r["id"] for r in first + second}), 28)

    def test_company_license_and_invalid_input(self):
        t = self.env
        self.assertEqual(
            t.op("read", dict(branch_report=True), company=t.b)["branches"][0]["count"],
            0,
        )
        with self.assertRaises(ValueError):
            t.op("read", dict(branch_report=True, reseller_id=self.a), company=t.b)
        for d in (
            dict(scope="other"),
            dict(reseller_id=[]),
            dict(page=1),
            dict(company_id=t.b),
            dict(created_from=100, created_to=99),
        ):
            with self.assertRaises(ValueError):
                self.report(**d)
        with self.assertRaises(ValueError):
            self.read(branch_report=1)
        with self.assertRaises(ValueError):
            t.op("read", dict(branch_report=True), actor=t.b)
        t.admin("license", id=t.a, op="suspend")
        for generation in (1, 2):
            with self.assertRaises(ValueError):
                t.op("read", dict(branch_report=True), generation=generation)

    def test_individual_history_past_100_stable_during_new_writes(self):
        t = self.env
        person = self.read(reseller_id="")["items"][0]
        ident = person["id"]
        revision = person["revision"]
        for n in range(101):
            t.op("suspend", dict(id=ident, revision=revision + n, suspended=n % 2 == 0))
        first = self.read(journal_for=ident)
        self.assertEqual((first["total"], len(first["history"])), (102, 25))
        t.op("suspend", dict(id=ident, revision=revision + 101, suspended=False))
        last = self.read(journal_for=ident, page=5, until_seq=first["until_seq"])
        self.assertEqual((last["total"], len(last["history"])), (102, 2))
        self.assertEqual(last["history"][-1]["operation"], "clients.save")
        self.assertTrue(all(row["object_id"] == ident for row in last["history"]))
        self.assertEqual(self.read(journal_for=ident)["total"], 103)
        with self.assertRaises(ValueError):
            t.op("read", dict(journal_for=ident), company=t.b)
        for data in [
            dict(until_seq=-1),
            dict(page=True),
            dict(scope="branch"),
            dict(branch_report=True),
        ]:
            with self.assertRaises(ValueError):
                self.read(journal_for=ident, **data)
        t.admin("license", id=t.a, op="suspend")
        with self.assertRaises(ValueError):
            self.read(journal_for=ident)
