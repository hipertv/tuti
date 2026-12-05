"""Histórico do titular. Apenas base temporária, sem chamadas externas."""

import unittest
from unittest.mock import patch
import test_license_policy as fixture
from control import payment, saas


class History(unittest.TestCase):
    setUp = fixture.Policy.setUp
    save = fixture.Policy.save
    login = fixture.Policy.login
    call = fixture.Policy.call

    def order(self, n, status="paid", company=None, cycle=None):
        self.db.execute(
            """INSERT INTO portal_orders
          (id,company_id,plan_id,plan_name,amount_cents,days,cycle,merchant,mode,created_at,
           status,preference_id,url,paid_at) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            (
                f"{n:032x}",
                company or self.cid,
                self.plan,
                "Histórico",
                900,
                30,
                cycle or n,
                "123",
                "sandbox",
                100,
                status,
                "p" + str(n),
                "https://sandbox.mercadopago.com.br/checkout/v1/redirect?pref_id=p"
                + str(n),
                120 if status == "paid" else None,
            ),
        )

    def test_all_pages_and_tenant_boundary(self):
        other = self.save(
            "company",
            slug="outra",
            name="Outra",
            email="b@example.test",
            plan_id=self.plan,
        )
        self.order(200, company=other)
        for n in range(1, 106):
            self.order(n, "uncertain" if n == 1 else "paid")
        ids = []
        for page in range(1, 7):
            result = self.call("orders", {"page": page}).json()
            self.assertEqual(result["total"], 105)
            ids.extend(o["id"] for o in result["orders"])
            for o in result["orders"]:
                self.assertEqual(o["url"], "")
                self.assertFalse(
                    set(o)
                    & {"company_id", "merchant", "payment_id", "preference_id", "cycle"}
                )
        self.assertEqual(ids, [f"{n:032x}" for n in range(105, 0, -1)])
        self.assertEqual(len(self.call("me").json()["orders"]), 100)
        result = self.call("orders", {"page": 999, "status": "uncertain"}).json()
        self.assertEqual((result["page"], result["total"]), (1, 1))

    def test_auth_and_input(self):
        for data in (
            {"company_id": self.cid},
            {"page": True},
            {"page": 0},
            {"status": "invalid"},
        ):
            self.assertEqual(self.call("orders", data).status_code, 400)
        self.assertEqual(self.client.post("/api/orders", json={}).status_code, 403)
        self.save("license", id=self.cid, op="revoke")
        self.assertEqual(self.call("orders").status_code, 401)

    def test_renewal_constraints(self):
        expiry = self.call("access").json()["expires_at"]
        self.order(1, "pending", cycle=expiry)
        self.order(2, "pending")

        def links():
            return [o["url"] for o in self.call("orders").json()["orders"] if o["url"]]

        cfg = {"mode": "sandbox", "merchant": "123"}
        with (
            patch.object(payment, "_config", return_value=cfg),
            patch.object(payment, "_request", side_effect=AssertionError),
        ):
            with patch.object(saas, "_now", return_value=expiry):
                self.assertEqual(len(links()), 1)
            cfg["merchant"] = "999"
            self.assertEqual(links(), [])
            cfg["merchant"] = "123"
            self.save("settings", maintenance=True)
            self.assertEqual(links(), [])
            self.save("settings", maintenance=False)
            self.order(3, "review")
            self.assertEqual(links(), [])
            self.assertFalse(self.call("me").json()["checkout_enabled"])
            with self.assertRaises(ValueError):
                payment._reserve(self.db, cfg, self.cid, self.plan, "local")
            self.save("license", id=self.cid, op="suspend")
            self.login()
            self.assertEqual(self.call("orders").json()["total"], 3)
            self.assertEqual(links(), [])

    def test_no_link_for_inconsistent_preference(self):
        expiry = self.call("access").json()["expires_at"]
        self.order(1, "pending", cycle=expiry)
        self.db.execute("UPDATE portal_orders SET preference_id='different'")
        with patch.object(
            payment, "_config", return_value={"mode": "sandbox", "merchant": "123"}
        ):
            self.assertFalse(self.call("orders").json()["orders"][0]["url"])
            self.assertFalse(self.call("me").json()["orders"][0]["url"])
