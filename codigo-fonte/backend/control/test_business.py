"""Homologação comercial em bancos descartáveis. Nenhum efeito externo."""

import concurrent.futures
import secrets
import sqlite3
import tempfile
import unittest
import uuid
from contextlib import closing
from pathlib import Path

from . import business as b
from . import portal, saas


def rid():
    return str(uuid.uuid4())


class BusinessTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / "catalog"
        self.db = sqlite3.connect(self.path, isolation_level=None)
        self.addCleanup(self.db.close)
        self.key = secrets.token_bytes(32)
        saas.init(self.db)
        portal.init(self.db)
        self.plan = self.admin(
            "plan", name="Plano de teste", amount_cents=100, duration_days=30
        )
        self.a, self.b = [self.company(name) for name in ("empresa-a", "empresa-b")]

    def admin(self, action, **d):
        return saas.dispatch(self.db, self.key, "admin", "saas." + action, d, rid())[
            "id"
        ]

    def company(self, name):
        c = self.admin(
            "company",
            plan_id=self.plan,
            name=name,
            slug=name,
            email=name + "@example.org",
        )
        self.db.execute(
            "INSERT INTO portal_users(company_id,username) VALUES(?,?)", (c, c)
        )
        self.db.execute(
            "INSERT INTO portal_servers(company_id,id,name) VALUES(?,?,?)",
            (c, c, "Servidor local"),
        )
        return c

    def run_op(
        self,
        action,
        d=None,
        *,
        company=None,
        actor=None,
        generation=1,
        request=None,
        db=None,
    ):
        c = company or self.a
        return b.dispatch(
            db or self.db,
            c,
            generation,
            actor or c,
            "business." + action,
            d or {},
            request or rid(),
        )

    def add(self, name, company=None, **changes):
        return self.run_op(
            "reseller",
            dict(username=name, initial_hundredths=1000) | changes,
            company=company,
        )["id"]

    def row(self, i):
        return next(r for r in self.run_op("read")["resellers"] if r["id"] == i)

    def test_schema_and_access(self):
        b.init(self.db)
        self.assertEqual(self.run_op("read")["resellers"], [])
        self.assertRaises(ValueError, self.run_op, "read", actor=self.b)
        self.assertRaises(ValueError, self.run_op, "read", generation=None)
        self.assertRaises(ValueError, self.run_op, "read", generation=2)
        self.assertRaises(ValueError, self.run_op, "read", dict(company_id=self.b))
        self.admin("license", id=self.a, op="suspend")
        self.assertRaises(ValueError, self.run_op, "read", generation=2)
        self.assertEqual(self.run_op("read", company=self.b)["ledger"], [])

    def test_unique_scope_and_ownership(self):
        a = self.add("AcentoÁ")
        self.add("AcentoÁ", self.b)
        self.assertRaises(ValueError, self.add, "acentoA\u0301")
        self.assertRaises(ValueError, self.add, "dado curto!")
        self.assertRaises(ValueError, self.add, "filha01", self.b, parent_id=a)
        self.assertRaises(ValueError, self.add, "filha01", server_ids=[self.b])
        self.assertRaises(
            ValueError, self.run_op, "block", dict(id=a, blocked=True), company=self.b
        )
        self.assertRaises(
            ValueError, self.run_op, "reseller",
            dict(id=a, password_hash="campo proibido")
        )
        self.assertRaises(
            ValueError, self.run_op, "reseller",
            dict(id=a, password="curta")
        )
        self.assertEqual(self.row(a)["remote_status"], "unlinked")

    def test_reseller_credentials_secure_storage(self):
        from . import reseller_credentials as rc

        password = "TesteSeguro123!"

        i = self.add(
            "senha001",
            password=password,
            force_password_change=True,
        )

        row = self.row(i)

        self.assertTrue(row["has_password"])
        self.assertTrue(row["force_password_change"])
        self.assertNotIn("password", row)
        self.assertNotIn("password_hash", row)

        self.assertTrue(
            rc.verify(self.db, self.a, i, password)
        )

        self.assertFalse(
            rc.verify(self.db, self.a, i, "SenhaIncorreta")
        )

        self.assertFalse(
            rc.verify(self.db, self.b, i, password)
        )

        raw = self.db.execute(
            "SELECT data FROM business_resellers "
            "WHERE company_id=? AND id=?",
            (self.a, i),
        ).fetchone()[0]

        self.assertNotIn(password, raw)
        self.assertNotIn("password_hash", raw)

    def test_reseller_credentials_cross_company(self):
        from . import reseller_credentials as rc

        i = self.add(
            "segura01",
            password="TesteSeguro123!",
        )

        self.assertRaises(
            ValueError,
            self.run_op,
            "reseller",
            dict(id=i, password="OutraSenha123!"),
            company=self.b,
        )

        self.assertRaises(
            ValueError,
            self.run_op,
            "reseller",
            dict(id=i, password="OutraSenha123!"),
            actor=self.b,
        )

        self.assertTrue(
            rc.verify(
                self.db, self.a, i, "TesteSeguro123!"
            )
        )

    def test_reseller_credentials_update(self):
        from . import reseller_credentials as rc

        i = self.add(
            "segura02",
            password="TesteSeguro123!",
            force_password_change=True,
        )

        self.run_op(
            "reseller",
            dict(
                id=i,
                revision=self.row(i)["revision"],
                name="Nome atualizado",
            ),
        )

        self.assertTrue(
            rc.verify(
                self.db, self.a, i, "TesteSeguro123!"
            )
        )

        self.assertTrue(
            self.row(i)["force_password_change"]
        )

        self.run_op(
            "reseller",
            dict(
                id=i,
                revision=self.row(i)["revision"],
                password="NovaSenha456!",
                force_password_change=False,
            ),
        )

        self.assertFalse(
            rc.verify(
                self.db, self.a, i, "TesteSeguro123!"
            )
        )

        self.assertTrue(
            rc.verify(
                self.db, self.a, i, "NovaSenha456!"
            )
        )

        self.assertFalse(
            self.row(i)["force_password_change"]
        )

    def test_reseller_credentials_invalid_input(self):
        for password in (
            "1234567",
            "x" * 257,
            12345678,
            "Senha123\n",
        ):
            self.assertRaises(
                ValueError,
                self.add,
                "invalid01",
                password=password,
            )

        self.assertEqual(
            self.run_op("read")["resellers"], []
        )

    def test_reseller_password_literal_backslash(self):
        from . import reseller_credentials as rc

        password = "Senha123\\n"
        i = self.add("literal01", password=password)
        self.assertTrue(rc.verify(self.db, self.a, i, password))
        self.assertFalse(rc.verify(self.db, self.a, i, "Senha123\n"))

    def test_reseller_credentials_replay(self):
        from . import reseller_credentials as rc

        request = rid()

        payload = dict(
            username="replay01",
            initial_hundredths=1000,
            password="TesteSeguro123!",
        )

        first = self.run_op(
            "reseller", payload, request=request
        )

        second = self.run_op(
            "reseller", payload, request=request
        )

        self.assertEqual(first, second)

        self.assertRaises(
            ValueError,
            self.run_op,
            "reseller",
            dict(payload, password="OutraSenha123!"),
            request=request,
        )

        self.assertTrue(
            rc.verify(
                self.db,
                self.a,
                first["id"],
                payload["password"],
            )
        )

    def test_reseller_dns_validation(self):
        i = self.add(
            "dns001",
            server_ids=[self.a],
            dns={self.a: "dns.example.org"},
        )

        self.assertEqual(
            self.row(i)["dns"],
            {self.a: "dns.example.org"},
        )

        self.assertRaises(
            ValueError,
            self.run_op,
            "reseller",
            dict(
                id=i,
                dns={self.b: "dns.example.org"},
            ),
        )

        self.assertRaises(
            ValueError,
            self.run_op,
            "reseller",
            dict(id=i, dns="invalido"),
        )

    def test_tree_block_and_grants(self):
        root = self.add("raiz01", server_ids=[self.a], permissions=["credits.transfer"])
        child = self.add(
            "filha1",
            parent_id=root,
            server_ids=[self.a],
            permissions=["credits.transfer"],
        )
        leaf = self.add("neta01", parent_id=child)
        self.assertEqual(self.row(leaf)["depth"], 3)
        self.assertRaises(
            ValueError, self.run_op, "reseller", dict(id=root, parent_id=leaf)
        )
        self.assertRaises(
            ValueError, self.run_op, "reseller", dict(id=root, permissions=[])
        )
        self.assertRaises(
            ValueError, self.run_op, "reseller", dict(id=root, server_ids=[])
        )
        for i, state in [(child, True), (root, True), (root, False)]:
            self.run_op("block", dict(id=i, blocked=state))
        self.assertTrue(self.row(leaf)["effective_blocked"])
        self.assertFalse(self.row(leaf)["blocked"])
        self.assertEqual(
            len(self.run_op("read", dict(status="blocked"))["resellers"]), 2
        )
        self.assertRaises(
            ValueError,
            self.run_op,
            "credit",
            dict(to_id=leaf, amount_hundredths=1000, lab=True),
        )

    def test_branch_permissions_atomic_audited_and_replayable(self):
        grants = dict(
            permissions=["credits.sell", "credits.transfer"], server_ids=[self.a]
        )
        root = self.add("root11", **grants)
        child = self.add("child1", parent_id=root, **grants)
        leaf = self.add("leaf11", parent_id=child, **grants)
        sibling = self.add("other1", parent_id=root, **grants)
        change = dict(id=child, revision=1, permissions=["credits.sell"], server_ids=[])
        preview = self.run_op("permissions_preview", change)
        self.assertEqual([r["id"] for r in preview["changes"]], [child, leaf])
        self.assertEqual(self.row(leaf)["revision"], 1)
        data = change | dict(proof=preview["proof"])
        request = rid()
        for _ in range(2):
            self.assertEqual(self.run_op("permissions", data, request=request), preview)
        self.assertEqual(self.row(leaf)["revision"], 2)
        self.assertEqual(self.row(sibling)["permissions"], grants["permissions"])
        self.assertEqual(self.row(leaf)["server_ids"], [])
        self.assertEqual(
            self.run_op("read")["events"][0]["action"], "business.permissions"
        )
        grant = dict(id=child, revision=2, **grants)
        preview = self.run_op("permissions_preview", grant)
        self.assertEqual(len(preview["changes"]), 1)
        self.run_op("permissions", grant | dict(proof=preview["proof"]))
        self.assertEqual(self.row(leaf)["permissions"], ["credits.sell"])

    def test_permission_preview_guards_company_license_and_revision(self):
        root = self.add("root11", permissions=["credits.sell"])
        child = self.add("child1", parent_id=root, permissions=["credits.sell"])
        d = dict(id=root, revision=1, permissions=[], server_ids=[])
        proof = self.run_op("permissions_preview", d)["proof"]
        self.assertRaises(
            ValueError, self.run_op, "permissions_preview", d, company=self.b
        )
        self.assertRaises(
            ValueError, self.run_op, "permissions_preview", d, actor=self.b
        )
        self.assertRaises(
            ValueError,
            self.run_op,
            "permissions_preview",
            d | dict(id=child, permissions=["credits.transfer"]),
        )
        self.assertRaises(
            ValueError,
            self.run_op,
            "permissions_preview",
            d | dict(permissions=["credits.infinite"]),
        )
        self.assertRaises(
            ValueError,
            self.run_op,
            "permissions_preview",
            d | dict(server_ids=[self.b]),
        )
        self.run_op("block", dict(id=child, blocked=True))
        self.assertRaises(ValueError, self.run_op, "permissions", d | dict(proof=proof))
        self.assertEqual(self.row(root)["revision"], 1)
        proof = self.run_op("permissions_preview", d)["proof"]
        self.admin("license", id=self.a, op="suspend")
        self.assertRaises(
            ValueError, self.run_op, "permissions", d | dict(proof=proof), generation=2
        )
        self.assertEqual(
            self.db.execute(
                "SELECT count(*) FROM business_resellers WHERE revision=1"
            ).fetchone()[0],
            1,
        )

    def test_cannot_orphan_descendant_client(self):
        root = self.add("root11", server_ids=[self.a])
        child = self.add("child1", parent_id=root, server_ids=[self.a])
        d = dict(id=root, revision=1, permissions=[], server_ids=[])
        proof = self.run_op("permissions_preview", d)["proof"]
        self.db.execute(
            "INSERT INTO panel_plans VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
            (self.a, "p", "Plano", self.a, 0, 1, 1, "days", 0, 0, 1, 1),
        )
        self.db.execute(
            "INSERT INTO panel_clients VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (
                self.a,
                "c",
                child,
                "p",
                self.a,
                "user",
                "",
                "",
                "",
                "",
                "",
                1,
                1,
                0,
                0,
                1,
                0,
                b"",
                1,
            ),
        )
        self.assertRaises(ValueError, self.run_op, "permissions", d | dict(proof=proof))
        self.assertEqual(self.row(child)["server_ids"], [self.a])

    def test_plan_and_filters(self):
        p = self.run_op(
            "plan", dict(name="Plano", value_cents=125, minimum=3, maximum=5)
        )["id"]
        self.assertRaises(ValueError, self.run_op, "plan", dict(id=p, maximum=1))
        self.assertRaises(
            ValueError,
            self.add,
            "outra1",
            self.b,
            monthly=True,
            mode="plan",
            plan_id=p,
            due_date="2030-01-01",
        )
        i = self.add(
            "mensal",
            monthly=True,
            mode="plan",
            plan_id=p,
            due_date="2030-01-01",
            extra_cents=11,
        )
        filters = dict(
            q="MENS",
            monthly=True,
            role="revenda",
            mode="plan",
            due_from="2029-12-31",
            due_to="2030-01-01",
        )
        self.assertEqual(self.run_op("read", filters)["resellers"][0]["id"], i)
        self.assertEqual(
            self.run_op("read", filters | dict(monthly=False))["resellers"], []
        )
        self.assertEqual(
            self.run_op("preview", dict(id=i, connections=99))["total_cents"], 636
        )
        self.run_op("plan", dict(id=p, active=False))
        self.assertRaises(ValueError, self.run_op, "preview", dict(id=i, connections=0))

    def test_same_key_survives_reopen(self):
        i = self.add("conta1")
        req = rid()
        op = dict(
            to_id=i, amount_hundredths=2500, lab=True, reference="referência de teste"
        )
        with closing(sqlite3.connect(self.path, isolation_level=None)) as db:
            self.run_op("credit", op, request=req, db=db)
        self.run_op("credit", op, request=req)
        self.assertRaises(
            ValueError,
            self.run_op,
            "credit",
            op | dict(amount_hundredths=2600),
            request=req,
        )
        self.assertRaises(ValueError, self.run_op, "credit", op)
        self.assertEqual(self.row(i)["balance_hundredths"], 3500)
        out = self.run_op("read")
        self.assertEqual([len(out[x]) for x in ("events", "ledger")], [2, 2])
        self.assertEqual(self.run_op("read", company=self.b)["events"], [])

    def test_minimum_and_unlimited(self):
        self.assertRaises(ValueError, self.add, "conta1", initial_hundredths=999)
        self.run_op(
            "settings", dict(min_create_hundredths=0, min_transfer_hundredths=1)
        )
        parent = self.add(
            "ilimitada", permissions=["credits.infinite"], initial_hundredths=0
        )
        child = self.add("conta2", parent_id=parent, initial_hundredths=0)
        q = dict(from_id=parent, to_id=child, amount_hundredths=1, lab=True)
        self.run_op("credit", q)
        self.assertEqual(self.row(child)["balance_hundredths"], 1)
        self.assertEqual(self.run_op("read")["ledger"][0]["debit_hundredths"], 0)
        self.assertRaises(
            ValueError, self.run_op, "credit", q | dict(from_id="", to_id=parent)
        )
        self.assertRaises(ValueError, self.run_op, "credit", q | dict(lab=False))
        self.assertRaises(
            ValueError, self.run_op, "credit", q | dict(amount_hundredths=1.25)
        )

    def test_credit_notes_private_and_idempotent(self):
        target = self.add("nota001")
        request = rid()
        op = dict(to_id=target, amount_hundredths=1000, lab=True, notes="Ajuste\ncomercial")
        self.run_op("credit", op, request=request)
        self.run_op("credit", op, request=request)
        self.assertEqual(self.row(target)["balance_hundredths"], 2000)
        self.assertEqual(self.run_op("read")["ledger"][0]["notes"], "Ajuste\ncomercial")
        self.assertEqual(self.run_op("read", company=self.b)["ledger"], [])
        self.assertRaises(ValueError, self.run_op, "read", actor=self.b)
        self.assertRaises(ValueError, self.run_op, "credit", op | dict(notes="outra"), request=request)

    def test_credit_notes_invalid_rolls_back(self):
        target = self.add("nota002")
        op = dict(to_id=target, amount_hundredths=1000, lab=True)
        for notes in ("x" * 1001, "invalid\x00", 123):
            self.assertRaises(ValueError, self.run_op, "credit", op | dict(notes=notes))
        self.assertEqual(self.row(target)["balance_hundredths"], 1000)
        self.assertEqual(self.run_op("read")["ledger"][0]["notes"], "")

    def test_transfer_permissions_and_rollback(self):
        root = self.add("origem1")
        target = self.add("destino", parent_id=root)
        outsider = self.add("outra2")
        q = dict(from_id=root, to_id=target, amount_hundredths=1000, lab=True)
        self.assertRaises(ValueError, self.run_op, "credit", q)
        self.run_op("reseller", dict(id=root, permissions=["credits.sell"]))
        self.assertRaises(ValueError, self.run_op, "credit", q | dict(to_id=outsider))
        self.db.execute("""CREATE TRIGGER falha BEFORE INSERT ON business_events
            BEGIN SELECT RAISE(ABORT,'falha no histórico'); END""")
        req = rid()
        self.assertRaises(ValueError, self.run_op, "credit", q, request=req)
        self.assertEqual(
            (
                self.row(root)["balance_hundredths"],
                self.row(target)["balance_hundredths"],
            ),
            (1000, 1000),
        )
        self.db.execute("DROP TRIGGER falha")
        self.run_op("credit", q, request=req)
        self.assertEqual(
            (
                self.row(root)["balance_hundredths"],
                self.row(target)["balance_hundredths"],
            ),
            (0, 2000),
        )

    def test_concurrent_and_insufficient(self):
        parent = self.add(
            "origem1", permissions=["credits.transfer"], initial_hundredths=3000
        )
        child = self.add("conta2", parent_id=parent)
        op = dict(from_id=parent, to_id=child, amount_hundredths=1000, lab=True)

        def send(req):
            with closing(
                sqlite3.connect(self.path, isolation_level=None, timeout=10)
            ) as db:
                try:
                    self.run_op("credit", op, request=req, db=db)
                    return True
                except ValueError:
                    return False

        with concurrent.futures.ThreadPoolExecutor(max_workers=6) as pool:
            self.assertTrue(all(pool.map(send, [rid()] * 12)))
            self.assertEqual(sum(pool.map(send, [rid() for _ in range(12)])), 2)
        self.assertEqual(
            (
                self.row(parent)["balance_hundredths"],
                self.row(child)["balance_hundredths"],
            ),
            (0, 4000),
        )

    def test_preview_renew_and_stale(self):
        i = self.add(
            "mensal",
            monthly=True,
            mode="fixed",
            value_cents=1980,
            due_date="2037-02-01",
            recurrence_days=1,
            reload_mode="add",
            reload_credits=12,
        )
        q = dict(id=i, connections=10)
        first = self.run_op("preview", q)
        self.assertEqual(first["new_due_date"], "2037-02-02")
        self.run_op("credit", dict(to_id=i, amount_hundredths=1000, lab=True))
        self.assertRaises(
            ValueError, self.run_op, "renew", q | dict(lab=True, proof=first["proof"])
        )
        current = self.run_op("preview", q)
        data = q | dict(lab=True, proof=current["proof"])
        req = rid()
        self.run_op("renew", data, request=req)
        self.run_op("renew", data, request=req)
        self.assertRaises(ValueError, self.run_op, "renew", data)
        self.assertEqual(self.row(i)["balance_hundredths"], 3200)
        history = self.run_op("read")["renewals"]
        self.assertEqual(len(history), 1)
        self.assertEqual(history[0]["total_cents"], 1980)
        self.run_op("reseller", dict(id=i, due_date="2037-02-01"))
        replay = q | dict(lab=True, proof=self.run_op("preview", q)["proof"])
        self.assertRaises(ValueError, self.run_op, "renew", replay)
        self.assertEqual(self.row(i)["balance_hundredths"], 3200)

    def test_local_clients_and_limits(self):
        root = self.add(
            "origem1",
            server_ids=[self.a],
            monthly=True,
            due_date="2034-02-12",
            max_clients=3,
        )
        child = self.add("conta2", parent_id=root, server_ids=[self.a])
        self.db.execute(
            "INSERT INTO panel_plans VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
            (self.a, "p", "Plano", self.a, 100, 1, 1, "days", 0, 0, 1, 1),
        )
        for n in range(3):
            self.db.execute(
                """INSERT INTO panel_clients VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                (
                    self.a,
                    str(n),
                    child,
                    "p",
                    self.a,
                    "conta" + str(n),
                    "Teste",
                    "",
                    "",
                    "",
                    "",
                    2100000000,
                    1,
                    int(n == 1),
                    int(n == 2),
                    3,
                    0,
                    b"",
                    1,
                ),
            )
        with self.db:
            self.db.execute("BEGIN IMMEDIATE")
            self.assertRaises(
                ValueError, b.validate_assignment, self.db, self.a, child, self.a
            )
            b.validate_assignment(self.db, self.a, child, self.a, "1")
        self.assertRaises(
            ValueError, self.run_op, "reseller", dict(id=child, server_ids=[])
        )
        self.assertRaises(
            ValueError, self.run_op, "reseller", dict(id=root, max_clients=2)
        )
        q = dict(id=root, source="local")
        self.assertEqual(self.run_op("preview", q)["connections"], 3)
        self.run_op("block", dict(id=child, blocked=True))
        self.assertEqual(self.run_op("preview", q)["connections"], 0)
        self.assertRaises(ValueError, self.run_op, "preview", q | dict(connections=99))
