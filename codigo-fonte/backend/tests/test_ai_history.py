"""Histórico de reservas. SQLite isolado e transporte do chat interceptado."""

import json
import os
import secrets
import sqlite3
import unittest
import uuid
from datetime import datetime
from unittest.mock import patch

from control import ai, saas


class AIHistory(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(":memory:", isolation_level=None)
        self.addCleanup(self.db.close)
        saas.init(self.db)
        ai.init(self.db)
        self.key = secrets.token_bytes(32)
        plan = self.write("plan", name="Local", amount_cents=1000, duration_days=30)
        self.a, self.b = [
            self.write(
                "company",
                name=slug,
                slug=slug,
                email=slug + "@example.test",
                plan_id=plan,
            )
            for slug in ("alfa", "beta")
        ]

    def write(self, action, **data):
        return saas.dispatch(
            self.db, self.key, "teste", "saas." + action, data, str(uuid.uuid4())
        )["id"]

    def read(self, **data):
        return saas.dispatch(self.db, self.key, "teste", "saas.read", data)

    def report(self, **data):
        return self.read(report="ai_history", **data)

    def record(self, tenant, month, provider, status, tokens):
        at = int(datetime.fromisoformat(month + "-15T12:00:00Z").timestamp())
        self.db.execute(
            "INSERT INTO portal_ai_usage VALUES(?,?,?,?,?,?,?)",
            (
                tenant,
                "privado-" + uuid.uuid4().hex,
                month,
                at,
                provider,
                status,
                tokens,
            ),
        )

    def test_missing_source_and_no_measurements(self):
        self.assertEqual(self.read()["ai_history_providers"], sorted(ai.ORIGINS))
        r = self.report()
        self.assertTrue(r["available"])
        self.assertEqual(
            (r["tokens"], r["requests"], r["rows"], r["monthly"]), (None, 0, [], [])
        )
        self.db.execute("DROP TABLE portal_ai_usage")
        self.assertFalse(self.report()["available"])

    def test_coverage_zero_unknown_and_status(self):
        self.record(self.a, "2025-12", "gemini", "answered", 0)
        self.record(self.a, "2025-12", "gemini", "answered", None)
        self.record(self.a, "2026-01", "deepseek", "uncertain", 5)
        self.record(self.b, "2026-01", "openai", "reserved", None)
        self.record(self.b, "2026-01", "privado-outro", "answered", 2)
        changes = self.db.total_changes
        r = self.report()
        self.assertEqual(self.db.total_changes, changes)
        self.assertNotIn("privado", json.dumps(r))
        self.assertEqual(
            [
                r[k]
                for k in (
                    "companies",
                    "months",
                    "total_groups",
                    "requests",
                    "answered",
                    "reserved",
                    "uncertain",
                    "tokens",
                    "tokens_reported",
                )
            ],
            [2, 2, 4, 5, 3, 1, 1, 7, 3],
        )
        self.assertEqual(
            r["monthly"],
            [
                {"month": "2026-01", "requests": 3, "tokens": 7, "tokens_reported": 2},
                {"month": "2025-12", "requests": 2, "tokens": 0, "tokens_reported": 1},
            ],
        )
        self.assertEqual(
            self.report(provider="unknown")["rows"][0]["provider"], "unknown"
        )
        self.assertIsNone(self.report(coverage="missing")["tokens"])
        self.assertEqual(self.report(coverage="reported")["requests"], 3)
        self.assertEqual(self.report(status="uncertain")["tokens"], 5)
        self.assertIsNone(self.report(status="reserved")["rows"][0]["tokens"])
        self.assertEqual(self.report(start="2026-01")["requests"], 3)
        self.assertEqual(self.report(end="2025-12")["requests"], 2)
        r = self.report(
            company_id=self.a,
            provider="gemini",
            status="answered",
            start="2025-12",
            end="2025-12",
        )
        self.assertEqual((r["requests"], r["tokens_reported"], r["tokens"]), (2, 1, 0))
        self.assertEqual(self.report(company_id=self.b, provider="gemini")["rows"], [])

    def test_page_order_and_chart_bound_independent_of_totals(self):
        for year in range(2000, 2021):
            for tenant in (self.b, self.a):
                self.record(tenant, f"{year}-01", "openai", "answered", 3)
        pages = [self.report(page=i, limit=20) for i in range(1, 5)]
        for page in pages:
            self.assertEqual(
                (
                    page["months"],
                    page["total_groups"],
                    page["requests"],
                    page["tokens"],
                ),
                (21, 42, 42, 126),
            )
            self.assertEqual(
                [m["month"] for m in page["monthly"]],
                [f"{y}-01" for y in range(2020, 2008, -1)],
            )
        self.assertEqual([len(p["rows"]) for p in pages], [20, 20, 2, 0])
        self.assertEqual(
            [(r["month"], r["company"]) for p in pages for r in p["rows"]],
            [
                (f"{y}-01", t)
                for y in range(2020, 1999, -1)
                for t in sorted((self.a, self.b))
            ],
        )

    def test_invalid_filters_and_precision(self):
        for bad in (
            {"start": "0000-01"},
            {"end": "2025-13"},
            {"start": "2026-1"},
            {"start": "2026-01", "end": "2025-12"},
            {"provider": []},
            {"status": "paid"},
            {"coverage": "partial"},
            {"company_id": " "},
            {"limit": 101},
            {"page": True},
            {"mode": "live"},
        ):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                self.report(**bad)
        self.record(self.a, "2025-01", "gemini", "answered", 2**53)
        with self.assertRaises(ValueError):
            self.report()

    def test_chat_records_cross_month_and_preserve_current_summary(self):
        secret = secrets.token_urlsafe(32)
        self.write(
            "integration",
            company_id=self.a,
            provider="openai",
            enabled=True,
            config={"model": "local"},
            secret=secret,
        )
        first = int(datetime.fromisoformat("2024-02-01T02:59:59Z").timestamp())
        outputs = [
            {
                "choices": [{"message": {"content": "texto-local"}}],
                "usage": {"total_tokens": 12},
            },
            {"choices": [], "usage": {"total_tokens": 8}},
        ]
        with (
            patch.dict(os.environ, GESTOR_AI_ENABLED="YES"),
            patch.object(ai, "_send", side_effect=outputs) as send,
        ):
            with patch.object(ai, "_now", return_value=first):
                ai.chat(
                    self.db, self.key, self.a, 1, "openai", "pergunta-local", "primeira"
                )
                with self.assertRaises(ValueError):
                    ai.chat(
                        self.db,
                        self.key,
                        self.a,
                        1,
                        "openai",
                        "pergunta-local",
                        "primeira",
                    )
            with (
                patch.object(ai, "_now", return_value=first + 1),
                self.assertRaises(ValueError),
            ):
                ai.chat(
                    self.db, self.key, self.a, 1, "openai", "pergunta-local", "segunda"
                )
            self.assertEqual(send.call_count, 2)
        with patch.object(saas, "_now", return_value=first + 1):
            current = self.read()["ai_companies"]
        self.assertEqual(
            current,
            [
                {
                    "company_id": self.a,
                    "requests": 1,
                    "tokens": 8,
                    "tokens_reported": 1,
                    "uncertain": 1,
                }
            ],
        )
        r = self.report()
        self.assertEqual(
            [(row["month"], row["status"], row["tokens"]) for row in r["rows"]],
            [("2024-02", "uncertain", 8), ("2024-01", "answered", 12)],
        )
        for value in (secret, "pergunta-local", "texto-local"):
            self.assertNotIn(value, json.dumps(r))


if __name__ == "__main__":
    unittest.main()
