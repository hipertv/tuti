"""Chat do portal. Os testes interceptam o transporte e usam somente SQLite temporário."""

import concurrent.futures
import json
import os
import secrets
import sqlite3
import tempfile
import unittest
import uuid
from contextlib import closing
from datetime import datetime
from pathlib import Path
from unittest.mock import patch

import httpx

from . import ai, saas


class ChatTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path = Path(self.tmp.name) / "db"
        self.db = sqlite3.connect(self.path, isolation_level=None)
        self.addCleanup(self.db.close)
        self.key = secrets.token_bytes(32)
        self.secret = secrets.token_urlsafe(32)
        self.prompt = secrets.token_urlsafe(80)
        self.answer = secrets.token_urlsafe(80)
        saas.init(self.db)
        ai.init(self.db)
        self.plan = self.write("plan", name="Plano", amount_cents=100, duration_days=30)
        self.a, self.b = [
            self.write(
                "company", name=x, slug=x, plan_id=self.plan, email=x + "@example.org"
            )
            for x in ("abc", "xyz")
        ]
        self.provider("openai")
        self.calls = []
        self.env = patch.dict(os.environ, GESTOR_AI_ENABLED="YES")
        self.env.start()
        self.addCleanup(self.env.stop)
        self.remoter = patch.object(
            httpx.HTTPTransport, "handle_request", side_effect=self.remote
        )
        self.mock = self.remoter.start()
        self.addCleanup(self.remoter.stop)

    def write(self, action, **data):
        return saas.dispatch(
            self.db, self.key, "gestao", "saas." + action, data, str(uuid.uuid4())
        )["id"]

    def read(self):
        return saas.dispatch(self.db, self.key, "gestao", "saas.read", {})

    def provider(self, name, scope=None, model="modelo", url="", enabled=True):
        return self.write(
            "integration",
            company_id=self.a if scope is None else scope,
            provider=name,
            config={"model": model, "url": url},
            enabled=enabled,
            secret=self.secret,
        )

    def remote(self, req):
        self.calls.append(req.url.host)
        body = json.loads(req.content)
        self.assertNotIn("tools", body)
        self.assertNotIn(self.secret, str(req.url))
        self.assertNotIn(self.secret, str(body))
        self.assertEqual(req.method, "POST")
        if req.url.host == "generativelanguage.googleapis.com":
            self.assertEqual(req.url.path, "/v1beta/models/modelo:generateContent")
            self.assertTrue(req.headers["x-goog-api-key"] == self.secret)
            self.assertEqual(body["contents"][0]["parts"][0]["text"], self.prompt)
            return httpx.Response(
                200,
                json={
                    "usageMetadata": {"totalTokenCount": 19},
                    "candidates": [
                        {
                            "content": {
                                "parts": [
                                    {"thought": True, "text": "privado"},
                                    {"text": self.answer},
                                ]
                            }
                        }
                    ],
                },
            )
        self.assertIn(req.url.host, ("api.openai.com", "api.deepseek.com"))
        self.assertTrue(req.headers["authorization"] == "Bearer " + self.secret)
        self.assertEqual(body["messages"][-1]["content"], self.prompt)
        obj = {"choices": [{"message": {"content": self.answer}}]}
        if req.url.host == "api.openai.com":
            self.assertEqual(req.url.path, "/v1/chat/completions")
            obj["usage"] = {"total_tokens": 23}
        else:
            self.assertEqual(req.url.path, "/chat/completions")
        return httpx.Response(200, json=obj)

    def chat(self, provider="openai", rid=None, cid=None, db=None):
        return ai.chat(
            db or self.db,
            self.key,
            cid or self.a,
            1,
            provider,
            self.prompt,
            rid or uuid.uuid4().hex,
        )

    def test_contracts_and_no_conversation_storage(self):
        self.assertIsNone(self.read()["metrics"]["ai_usage"])
        self.provider("deepseek")
        self.provider("gemini")
        for provider in ("openai", "gemini", "deepseek"):
            self.assertEqual(self.chat(provider), {"answer": self.answer})
        view = self.read()
        self.assertEqual(view["metrics"]["ai_usage"], 3)
        self.assertEqual(
            view["ai_companies"],
            [
                {
                    "company_id": self.a,
                    "requests": 3,
                    "tokens": 42,
                    "tokens_reported": 2,
                    "uncertain": 0,
                }
            ],
        )
        for value in (self.prompt, self.answer, self.secret):
            self.assertNotIn(value.encode(), self.path.read_bytes())
            self.assertNotIn(value, json.dumps(view))

    def test_off_and_no_inheritance(self):
        self.provider("openai", scope="")
        self.assertEqual(ai.summary(self.db, self.b, 1)["providers"], [])
        with self.assertRaises(ValueError):
            self.chat(cid=self.b)
        del os.environ["GESTOR_AI_ENABLED"]
        self.assertEqual(ai.summary(self.db, self.a, 1)["providers"], [])
        with self.assertRaises(ValueError):
            self.chat()
        self.assertFalse(self.calls)

    def test_model_url_and_disabled(self):
        for config in (
            {"model": ""},
            {"url": "https://example.org"},
            {"enabled": False},
        ):
            self.provider("openai", **config)
            with self.assertRaises(ValueError):
                self.chat()
        self.assertEqual(ai.summary(self.db, self.a, 1)["used"], 0)
        self.assertFalse(self.calls)

    def test_quota_concurrency(self):
        self.write("plan", id=self.plan, ai_limit=1)

        def run(i):
            with closing(sqlite3.connect(self.path, isolation_level=None)) as db:
                try:
                    return bool(self.chat(rid=str(i), db=db))
                except ValueError:
                    return False

        with concurrent.futures.ThreadPoolExecutor(max_workers=5) as pool:
            self.assertEqual(sum(pool.map(run, range(10))), 1)
        self.assertEqual(len(self.calls), 1)
        self.assertEqual(
            ai.summary(self.db, self.a, 1), {"providers": [], "limit": 1, "used": 1}
        )

    def test_zero_and_month_boundary(self):
        self.write("plan", id=self.plan, ai_limit=0)
        with self.assertRaises(ValueError):
            self.chat()
        self.write("plan", id=self.plan, ai_limit=1)
        start = int(datetime(2026, 12, 1, tzinfo=saas.SP).timestamp())
        with patch.object(ai, "_now", return_value=start - 1):
            self.chat()
        with patch.object(ai, "_now", return_value=start):
            self.assertEqual(ai.summary(self.db, self.a, 1)["used"], 0)
            self.chat()
        self.assertEqual(len(self.calls), 2)

    def test_timeout_no_repeat_and_no_leak(self):
        self.mock.side_effect = httpx.ReadTimeout(self.secret)
        with self.assertRaises(ValueError) as err:
            self.chat(rid="incerto")
        self.assertNotIn(self.secret, str(err.exception))
        with self.assertRaises(ValueError):
            self.chat(rid="incerto")
        self.assertEqual(self.mock.call_count, 1)
        row = self.read()["ai_companies"][0]
        self.assertEqual(
            (row["uncertain"], row["requests"], row["tokens"]), (1, 1, None)
        )

    def test_same_identifier_distinct_scope(self):
        self.provider("openai", scope=self.b)
        self.chat(rid="mesma")
        with self.assertRaises(ValueError):
            self.chat(rid="mesma")
        self.chat(rid="mesma", cid=self.b)
        self.assertEqual(len(self.calls), 2)

    def test_incomplete_answer_counts_reported_tokens(self):
        self.mock.side_effect = lambda req: httpx.Response(
            200, json={"usage": {"total_tokens": 15}}
        )
        with self.assertRaises(ValueError):
            self.chat()
        self.assertEqual(self.read()["ai_companies"][0]["tokens"], 15)

    def test_session_revocation_during_response(self):
        def revoke(req):
            self.write("license", id=self.a, op="revoke")
            return self.remote(req)

        self.mock.side_effect = revoke
        with self.assertRaises(ValueError):
            self.chat()
        with self.assertRaises(ValueError):
            self.chat()
        self.assertEqual(len(self.calls), 1)

    def test_suspension_after_reservation_cancels_unsent_request(self):
        reserve = ai._reserve

        def suspended(*args):
            result = reserve(*args)
            self.write("license", id=self.a, op="suspend")
            return result

        with patch.object(ai, "_reserve", side_effect=suspended), self.assertRaises(ValueError):
            self.chat()
        self.assertEqual(self.calls, [])
        self.assertEqual(self.db.execute("SELECT COUNT(*) FROM portal_ai_usage").fetchone()[0], 0)
