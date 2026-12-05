"""Cadastro transacional e seleção de endereço. Somente banco e canais locais."""

import os
import re
import unittest
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack
from unittest.mock import patch

import test_http
from control import invites, saas


class Domains(unittest.TestCase):
    def setUp(self):
        stack = ExitStack()
        self.addCleanup(stack.close)
        stack.enter_context(
            patch.dict(
                os.environ,
                GESTOR_PATH_MODE="YES",
                GESTOR_PORTAL_ORIGIN="https://example.test",
            )
        )
        self.send = stack.enter_context(patch("control.notify.send"))
        stack.enter_context(patch("control.notify.enabled", return_value=True))
        self.t = test_http.HTTP()
        stack.callback(self.t.doCleanups)
        self.t.setUp()
        self.site = self.t.site
        self.save = self.t.save

    def address(self, name="São João & Filhos", slug=""):
        return self.site.post("/api/address", json={"name": name, "slug": slug})

    def begin(self, username, slug="", name="São João & Filhos"):
        result = self.site.post(
            "/api/signup",
            json=dict(
                name=name,
                username=username,
                email=username + "@example.test",
                slug=slug,
                plan_id=self.t.plan,
                responsible="Titular",
                password=self.t.pw,
            ),
        )
        self.assertEqual(result.status_code, 200, result.text)
        otp = re.search(r"\b[0-9]{6}\b", self.send.call_args.args[-1])[0]
        return dict(challenge=result.json()["challenge"], otp=otp)

    def finish(self, proof):
        return self.t.client(self.t.po).post("/api/verify", json=proof)

    def test_local_preview_and_reservations(self):
        expected = "https://example.test/gestor-saas/empresa/sao-joao-filhos/"
        self.assertEqual(
            self.address().json(),
            dict(available=True, slug="sao-joao-filhos", url=expected),
        )
        self.assertFalse(self.send.called)
        self.assertEqual(
            self.t.db.execute("select count(*) from saas_companies").fetchone()[0], 0
        )
        self.save("settings", dict(reserved_subdomains="OUTRO, sao-joao-filhos"))
        self.assertEqual(self.address().json()["slug"], "sao-joao-filhos-2")
        for label in ["outro", "admin", "duas.partes", "xn--codigo", "-nome", "a" * 31]:
            self.assertEqual(self.address(slug=label).status_code, 400)
        self.assertEqual(self.address("Á").json()["slug"], "a-empresa")
        self.assertLessEqual(len(self.address("a" * 120).json()["slug"]), 30)
        with self.assertRaises(ValueError):
            self.save("settings", dict(prefer_subdomains="yes"))
        self.save("settings", dict(maintenance=True))
        self.assertEqual(self.address().status_code, 503)

    def test_direct_origin_and_client_ip_contract(self):
        from starlette.requests import Request
        from control import portal, auth

        with self.assertRaises(ValueError):
            self.save(
                "settings",
                dict(prefer_subdomains=True, base_domain="outra.example.test"),
            )

        def req(host, *values):
            return Request(
                dict(
                    type="http",
                    client=(host, 10000),
                    headers=[(b"x-gestor-tenant-ip", v.encode()) for v in values],
                )
            )

        self.assertEqual(
            portal._client_ip(req("127.0.0.1", "192.0.2.90")), "192.0.2.90"
        )
        for value in [
            req("192.0.2.10", "192.0.2.90"),
            req("127.0.0.1", "inválido"),
            req("127.0.0.1", "192.0.2.1", "192.0.2.2"),
        ]:
            with self.assertRaises(auth.Denied):
                portal._client_ip(value)

    def test_automatic_concurrent_confirmation(self):
        first = self.begin("alice")
        second = self.begin("bruno")
        with ThreadPoolExecutor(2) as pool:
            results = list(pool.map(self.finish, [first, second]))
        self.assertTrue(all(r.status_code == 200 for r in results))
        self.assertEqual(
            {r.json()["url"].split("/")[-2] for r in results},
            {"sao-joao-filhos", "sao-joao-filhos-2"},
        )
        items = self.t.db.execute(
            "select trial, expires_at-created_at from saas_companies"
        ).fetchall()
        self.assertEqual([tuple(i) for i in items], [(1, 5 * 3600)] * 2)
        self.assertEqual(self.finish(first).status_code, 400)
        self.assertEqual(
            self.address(slug="sao-joao-filhos").json()["slug"], "sao-joao-filhos-3"
        )

    def test_custom_address_never_changes_silently(self):
        first = self.begin("alice", "Escolha")
        second = self.begin("bruno", "escolha")
        self.assertEqual(self.finish(first).status_code, 200)
        self.assertEqual(self.finish(second).status_code, 409)
        self.assertFalse(self.address(slug="escolha").json()["available"])
        with self.assertRaises(ValueError):
            self.save("settings", dict(reserved_subdomains="escolha"))
        third = self.begin("carla", "futuro")
        self.save("settings", dict(reserved_subdomains="futuro"))
        self.assertEqual(self.finish(third).status_code, 409)
        self.assertEqual(
            self.t.db.execute("select count(*) from portal_users").fetchone()[0], 1
        )

    def test_wildcard_is_opt_in_and_reversible(self):
        self.save("settings", dict(prefer_subdomains=True))
        self.assertEqual(
            self.address().json()["url"], "https://sao-joao-filhos.example.test/"
        )
        url = self.finish(self.begin("alice", "loja")).json()["url"]
        self.assertEqual(url, "https://loja.example.test/")
        self.assertIn(url, self.send.call_args.args[-1])
        self.assertEqual(
            self.site.post(
                "/api/login", json=dict(username="alice", password=self.t.pw)
            ).json()["url"],
            url,
        )
        tenant = self.t.client(url.rstrip("/"))
        self.assertEqual(
            tenant.post("/api/catalog", json={}).json()["tenant"]["slug"], "loja"
        )
        self.assertEqual(
            tenant.post(
                "/api/login", json=dict(username="alice", password=self.t.pw)
            ).status_code,
            200,
        )
        self.assertEqual(tenant.post("/api/me", json={}).status_code, 200)
        for host in (
            "inexistente.example.test",
            "sub.loja.example.test",
            "loja.example.org",
        ):
            self.assertEqual(
                self.t.client("https://" + host)
                .post("/api/catalog", json={})
                .status_code,
                404,
            )
        other = self.finish(self.begin("bruno", "outra")).json()["url"].rstrip("/")
        self.assertEqual(
            self.t.client(other)
            .post("/api/login", json=dict(username="alice", password=self.t.pw))
            .status_code,
            401,
        )
        self.save("settings", dict(prefer_subdomains=False))
        self.assertEqual(tenant.post("/api/catalog", json={}).status_code, 404)
        self.assertIn(
            "/gestor-saas/empresa/loja/",
            self.site.post(
                "/api/login", json=dict(username="alice", password=self.t.pw)
            ).json()["url"],
        )

    def test_invites_and_admin_generation_share_policy(self):
        self.save(
            "settings", dict(prefer_subdomains=True, reserved_subdomains="central")
        )
        cid = self.save(
            "company",
            dict(name="Central", email="convite@example.test", plan_id=self.t.plan),
        )["id"]
        self.assertEqual(saas.company(self.t.db, cid)["slug"], "central-2")
        invites.invite(self.t.db, self.t.key, cid, "ensaio", "pedido")
        self.assertIn(
            "https://central-2.example.test/#convite=", self.send.call_args.args[-1]
        )
