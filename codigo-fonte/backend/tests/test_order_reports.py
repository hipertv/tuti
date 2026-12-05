"""Relatórios do Superadmin. Massa descartável em SQLite e HTTP em processo."""

import base64
import secrets
import tempfile
import unittest
import uuid
from datetime import datetime
from pathlib import Path
from unittest.mock import patch

from control import auth, payment, portal, saas, web
from fastapi.testclient import TestClient


def epoch(iso):
    return int(datetime.fromisoformat(iso).timestamp())


class OrderReports(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.path = self.root / "control.sqlite"
        self.key = secrets.token_bytes(32)
        web.setup(self.path)
        self.db = auth.dbopen(self.path)
        self.addCleanup(self.db.close)
        payment.init(self.db)
        self.write("settings", base_domain="example.test")
        self.plan = self.write(
            "plan", name="Plano local", amount_cents=1099, duration_days=30
        )["id"]
        self.a = self.company("primeira")
        self.b = self.company("segunda")
        self.seq = 0

    def write(self, action, **data):
        return saas.dispatch(
            self.db, self.key, "teste", "saas." + action, data, str(uuid.uuid4())
        )

    def company(self, slug):
        return self.write(
            "company",
            name=slug,
            email=slug + "@example.test",
            slug=slug,
            plan_id=self.plan,
        )["id"]

    def order(self, company, at, cents=1099, status="paid", mode="live"):
        # Linhas já existentes no banco do teste. Nenhuma criação ou baixa via provedor.
        self.seq += 1
        self.db.execute(
            """INSERT INTO portal_orders(id,company_id,plan_id,plan_name,amount_cents,
                days,cycle,merchant,mode,created_at,status,paid_at,url)
                VALUES(?,?,?,'Plano local',?,30,?,'interno',?,?,?,?,'privado')""",
            (
                str(self.seq),
                company,
                self.plan,
                cents,
                self.seq,
                mode,
                at,
                status,
                at + 7 * 86400 if status == "paid" else None,
            ),
        )

    def read(self, **data):
        return saas.dispatch(self.db, self.key, "teste", "saas.read", data)

    def report(self, **filters):
        return self.read(report="orders", **filters)

    def test_individual_history_beyond_recent_cutoff(self):
        start = epoch("2026-06-01T00:00:00-03:00")
        self.order(self.a, start)
        for i in range(202):
            self.order(self.b, start + 1 + i, status="pending", mode="sandbox")
        page = self.read(report="order_list", page=9)
        self.assertEqual(page["count"], 203)
        self.assertEqual([r["id"] for r in page["rows"]], ["3", "2", "1"])
        self.assertNotIn("privado", str(page))
        self.assertNotIn("interno", str(page))
        self.assertIsNone(page["rows"][0]["paid_at"])
        self.assertTrue(self.read()["order_list"])
        filters = dict(
            report="order_list",
            date_field="paid_at",
            start="2026-06-08",
            end="2026-06-08",
            search="PLANO",
        )
        self.assertEqual(self.read(**filters)["count"], 1)
        self.assertEqual(self.read(**filters, company_id=self.b)["count"], 0)
        self.assertEqual(self.read(**filters, mode="sandbox")["count"], 0)
        self.assertEqual(self.read(**filters, status="review")["count"], 0)
        self.assertEqual(self.read(report="order_list", search="%")["count"], 0)
        self.assertEqual(self.read(report="order_list", search="203")["count"], 1)
        self.db.execute("DROP TABLE portal_orders")
        self.assertFalse(self.read(**filters)["available"])

    def test_order_list_validates_filters_and_stably_paginates_ties(self):
        for _ in range(3):
            self.order(self.a, 12)
        self.assertEqual(
            self.read(report="order_list", page=2, limit=1)["rows"][0]["id"], "2"
        )
        for invalid in [
            dict(date_field="days"),
            dict(search=123),
            dict(limit=101),
            dict(page=0),
            dict(search="x" * 161),
        ]:
            with self.assertRaises(ValueError):
                self.read(report="order_list", **invalid)

    def test_queue_scans_all_pages_in_one_read_without_changing_legacy_shape(self):
        self.order(self.a, 1, 25, "creating")
        self.order(self.a, 2, 50, "uncertain", "sandbox")
        self.order(self.b, 3, 125, "review", "legacy")
        self.order(self.b, 4, 200, "paid")
        for i in range(227):
            self.order(self.b, i + 5, 100, "pending")
        self.assertTrue(self.read()["order_queue"])
        self.assertEqual(len(self.read()["orders"]), 200)
        changes = self.db.total_changes
        args = dict(
            report="order_queue", status="outstanding", direction="asc", limit=100
        )
        pages = [self.read(**args, page=i) for i in (1, 2, 3)]
        ids = [r["id"] for page in pages for r in page["rows"]]
        self.assertEqual(ids, [str(i) for i in range(1, 232) if i != 4])
        for page in pages:
            self.assertEqual((page["count"], page["companies"]), (230, 2))
            self.assertEqual(
                page["groups"],
                [
                    dict(mode="live", status="creating", count=1, cents=25),
                    dict(mode="live", status="pending", count=227, cents=22700),
                    dict(mode="sandbox", status="uncertain", count=1, cents=50),
                    dict(mode="unknown", status="review", count=1, cents=125),
                ],
            )
            for internal in ("privado", "interno", "preference_id", "payment_id"):
                self.assertNotIn(internal, str(page))
        old = self.read(report="order_list")
        self.assertEqual(set(old), {"available", "count", "page", "limit", "rows"})
        self.assertEqual(old["rows"], self.read(report="order_queue")["rows"])
        self.assertEqual(changes, self.db.total_changes)

    def test_queue_filters_apply_to_totals_confirmations_and_tied_pages(self):
        at = epoch("2026-11-01T00:00:00-03:00")
        self.order(self.a, at, 450)
        self.order(self.a, at, 50, "review")
        self.order(self.a, at, 22, "pending")
        self.order(self.b, at, 30, "review")
        self.db.execute("UPDATE portal_orders SET status='review' WHERE id='1'")
        args = dict(
            report="order_queue",
            company_id=self.a,
            status="outstanding",
            mode="live",
            search="PLANO",
            limit=1,
        )
        for direction, ids in [("asc", "123"), ("desc", "321")]:
            self.assertEqual(
                [
                    self.read(**args, page=i, direction=direction)["rows"][0]["id"]
                    for i in (1, 2, 3)
                ],
                list(ids),
            )
        r = self.read(
            **args, date_field="paid_at", start="2026-11-08", end="2026-11-08"
        )
        self.assertEqual((r["count"], r["companies"]), (1, 1))
        self.assertEqual(
            r["groups"], [dict(mode="live", status="review", count=1, cents=450)]
        )
        self.assertEqual(self.read(**args, end="2026-10-31")["groups"], [])
        self.assertEqual(self.read(**args, page=4)["count"], 3)
        self.db.execute("DROP TABLE portal_orders")
        r = self.read(**args)
        self.assertFalse(r["available"])
        self.assertEqual((r["groups"], r["companies"]), ([], 0))

    def test_queue_rejects_bad_filters_and_inexact_totals(self):
        for invalid in (
            dict(report="order_queue", direction="desc,id"),
            dict(report="order_queue", direction=[]),
            dict(report="order_queue", status="all"),
            dict(report="order_queue", mode="test"),
            dict(report="order_queue", extra=True),
            dict(report="order_list", direction="asc"),
            dict(report="orders", status="outstanding"),
        ):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                self.read(**invalid)
        self.order(self.a, 1, 2**51, "pending")
        self.order(self.a, 2, 2**51, "pending")
        with self.assertRaisesRegex(ValueError, "intervalo exato"):
            self.read(report="order_queue", limit=1)
        self.db.execute("UPDATE portal_orders SET amount_cents=?", (2**62,))
        with self.assertRaisesRegex(ValueError, "intervalo exato"):
            self.read(report="order_queue")

    def test_missing_source_differs_from_empty(self):
        result = self.report()
        self.assertTrue(result["available"])
        self.assertEqual(
            (result["rows"], result["count"], result["companies"]), ([], 0, 0)
        )
        self.assertEqual((result["page"], result["limit"]), (1, 25))
        self.db.execute("DROP TABLE portal_orders")
        self.assertFalse(self.report()["available"])
        self.assertIsNone(self.read()["orders"])

    def test_orders_older_than_recent_list_and_no_writes(self):
        first = epoch("2024-02-29T03:00:00Z")
        self.order(self.a, first, 101)
        self.order(self.a, first + 1, 999, "pending")
        for i in range(235):
            self.order(self.b, first + 86400 + i, 103)
        changes = self.db.total_changes
        recent = self.read()
        self.assertTrue(recent["order_report"])
        self.assertEqual(len(recent["orders"]), 200)
        self.assertEqual({r["company_id"] for r in recent["orders"]}, {self.b})
        all_orders = self.report()
        self.assertEqual((all_orders["count"], all_orders["paid"]), (237, 236))
        self.assertEqual(all_orders["totals"]["live"]["cents"], 101 + 235 * 103)
        filtered = self.report(
            company_id=self.a,
            mode="live",
            status="paid",
            start="2024-02-29",
            end="2024-02-29",
        )
        self.assertEqual(
            filtered["rows"],
            [
                {
                    "company": self.a,
                    "mode": "live",
                    "count": 1,
                    "paid": 1,
                    "cents": 101,
                    "latest": "2024-02-29T03:00:00+00:00",
                }
            ],
        )
        self.assertEqual(self.report(company_id=self.b, end="2024-02-29")["count"], 0)
        self.assertEqual(self.report(status="pending")["rows"][0]["cents"], 0)
        self.assertEqual(self.db.total_changes, changes)
        self.assertFalse(self.db.in_transaction)

    def test_modes_status_and_distinct_companies(self):
        self.order(self.a, 1, 201)
        self.order(self.a, 2, 307, mode="sandbox")
        self.order(self.b, 3, 211, mode="legacy")
        self.order(self.b, 4, 13, mode="unspecified")
        for i, status in enumerate(("creating", "uncertain", "pending", "review")):
            self.order(self.a, 5 + i, 501, status)
            self.assertEqual(self.report(status=status)["paid"], 0)
        r = self.report()
        self.assertEqual(
            (r["companies"], r["total_groups"], r["count"], r["paid"]), (2, 3, 8, 4)
        )
        self.assertEqual(
            r["totals"],
            {
                "live": {"count": 5, "paid": 1, "cents": 201},
                "sandbox": {"count": 1, "paid": 1, "cents": 307},
                "unknown": {"count": 2, "paid": 2, "cents": 224},
            },
        )
        self.assertEqual(self.report(mode="unknown")["count"], 2)
        self.assertEqual(self.report(mode="sandbox")["totals"]["live"]["cents"], 0)
        self.assertEqual(self.report(company_id=self.a, mode="unknown")["rows"], [])
        metrics = self.read()["metrics"]
        self.assertEqual(
            (metrics["revenue_cents"], metrics["sandbox_cents"]), (201, 307)
        )

    def test_bounded_pages_stable_ties_and_unpaged_totals(self):
        companies = [self.company(f"grupo{i}") for i in range(51)]
        for company in companies:
            for mode in ("live", "sandbox"):
                self.order(company, 100, mode=mode)
        self.order(self.a, 101)
        pages = [self.report(page=i, limit=100) for i in (1, 2, 3)]
        self.assertEqual([len(r["rows"]) for r in pages], [100, 3, 0])
        for page in pages:
            self.assertEqual(
                (page["total_groups"], page["companies"], page["count"]), (103, 52, 103)
            )
            self.assertEqual(page["totals"]["sandbox"]["cents"], 51 * 1099)
        pairs = [(r["company"], r["mode"]) for page in pages for r in page["rows"]]
        self.assertEqual(
            pairs,
            [(self.a, "live")]
            + [
                (company, mode)
                for company in sorted(companies)
                for mode in ("live", "sandbox")
            ],
        )

    def test_calendar_inclusive_and_dst_transitions(self):
        for day, first, following in (
            ("2024-03-01", "2024-03-01T03:00:00Z", "2024-03-02T03:00:00Z"),
            ("2018-11-04", "2018-11-04T03:00:00Z", "2018-11-05T02:00:00Z"),
            ("2019-02-16", "2019-02-16T02:00:00Z", "2019-02-17T03:00:00Z"),
        ):
            with self.subTest(day=day):
                for i, t in enumerate(
                    (
                        epoch(first) - 1,
                        epoch(first),
                        epoch(following) - 1,
                        epoch(following),
                    )
                ):
                    self.order(self.a, t, 2**i)
                r = self.report(start=day, end=day)
                self.assertEqual(
                    r["totals"]["live"], {"count": 2, "paid": 2, "cents": 6}
                )
        self.assertEqual(self.report(start="0001-01-01", end="9999-12-31")["count"], 12)
        self.assertEqual(self.report(start="2024-03-01")["count"], 3)

    def test_invalid_and_inexact_inputs(self):
        for data in (
            {"limit": 1},
            {"report": "other"},
            {"report": "orders", "extra": 0},
            *(
                dict(report="orders", **bad)
                for bad in (
                    {"limit": 0},
                    {"limit": 101},
                    {"page": False},
                    {"page": -1},
                    {"page": 1.5},
                    {"start": "2023-02-29"},
                    {"end": "20240101"},
                    {"end": None},
                    {"start": "2024-06-02", "end": "2024-06-01"},
                    {"company_id": " "},
                    {"company_id": []},
                    {"status": "failed"},
                    {"mode": "LIVE"},
                )
            ),
        ):
            with self.subTest(data=data), self.assertRaises(ValueError):
                self.read(**data)
        self.order(self.a, 1, 2**51)
        self.order(self.b, 1, 2**51)
        with self.assertRaisesRegex(ValueError, "intervalo exato"):
            self.report(limit=1)

    def client(self, app, origin):
        client = TestClient(app, base_url=origin, headers={"origin": origin})
        self.addCleanup(client.close)
        return client

    def test_admin_http_roles_csrf_and_projection(self):
        origin = "https://controle.example.test"
        client = self.client(
            web.app_for(self.path, self.key, origin, self.root, self.root / "sock"),
            origin,
        )
        self.order(self.a, 1)
        path = "/api/saas.read"
        body = {"report": "orders"}
        self.assertEqual(client.post(path, json=body).status_code, 401)
        for role in ("owner", "operator", "viewer"):
            with (
                self.subTest(role=role),
                patch.object(auth, "now", return_value=auth.now()),
            ):
                seed = secrets.token_bytes(20)
                password = secrets.token_urlsafe(24)
                step = auth.now() // 30
                auth.add(
                    self.db,
                    self.key,
                    {
                        "username": role,
                        "role": role,
                        "password": password,
                        "seed": base64.b32encode(seed).decode(),
                        "otp": auth.totp(seed, step - 1),
                    },
                )
                login = client.post(
                    "/api/auth.login",
                    json={
                        "username": role,
                        "password": password,
                        "otp": auth.totp(seed, step),
                    },
                )
                self.assertEqual(login.status_code, 200)
                headers = {"X-CSRF": login.json()["csrf"]}
                self.assertEqual(client.post(path, json=body).status_code, 403)
                self.assertEqual(
                    client.post(
                        path, json=dict(body, limit=101), headers=headers
                    ).status_code,
                    400,
                )
                reply = client.post(path, json=body, headers=headers)
                self.assertEqual(reply.status_code, 200)
                self.assertEqual(reply.json(), self.report())
                self.assertEqual(
                    set(reply.json()["rows"][0]),
                    {"company", "mode", "count", "paid", "cents", "latest"},
                )
                self.assertNotIn("privado", reply.text)
                self.assertNotIn("interno", reply.text)
                listing = {"report": "order_list"}
                self.assertEqual(client.post(path, json=listing).status_code, 403)
                self.assertEqual(
                    client.post(path, json=listing, headers=headers).json(),
                    self.read(**listing),
                )
                queue = {"report": "order_queue", "direction": "asc"}
                self.assertEqual(client.post(path, json=queue).status_code, 403)
                self.assertEqual(
                    client.post(path, json=queue, headers=headers).json(),
                    self.read(**queue),
                )
                history = {"report": "ai_history"}
                self.assertEqual(client.post(path, json=history).status_code, 403)
                self.assertEqual(
                    client.post(path, json=history, headers=headers).json(),
                    self.read(**history),
                )
                self.assertEqual(
                    client.post(
                        "/api/auth.logout", json={}, headers=headers
                    ).status_code,
                    200,
                )

    def test_company_portal_cannot_read_global_report(self):
        portal.init(self.db)
        self.order(self.b, 1)
        password = secrets.token_urlsafe(24)
        self.db.execute(
            "INSERT INTO portal_users VALUES(?,?,?,?,?,?)",
            (
                self.a,
                "titular",
                auth.password(password),
                "Titular",
                "smtp",
                "primeira@example.test",
            ),
        )
        app = portal.app_for(self.path, self.key, "https://example.test", self.root)
        client = self.client(app, "https://primeira.example.test")
        login = client.post(
            "/api/login", json={"username": "titular", "password": password}
        )
        self.assertEqual(login.status_code, 200)
        me = client.post("/api/me", json={})
        self.assertEqual(me.status_code, 200)
        headers = {"X-CSRF": me.json()["csrf"], "X-Request-ID": str(uuid.uuid4())}
        for report in ("orders", "order_list", "order_queue", "ai_history"):
            reply = client.post(
                "/api/saas.read",
                json={"report": report, "company_id": self.b},
                headers=headers,
            )
            self.assertEqual(reply.status_code, 403)
            self.assertNotIn(self.b, reply.text)


if __name__ == "__main__":
    unittest.main()
