"""Política de licença em cópia descartável do esquema original. Só usa loopback."""

import json
import os
import secrets
import shutil
import socket
import subprocess
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest.mock import patch

import httpx
import uvicorn
from bootstrap_pb.install import binary_path, install
from control import auth, mount, pb_sync, portal
from fastapi.testclient import TestClient

if __package__:
    from . import test_identity_031 as identity
else:
    import test_identity_031 as identity


from .test_pb_license_032 import PortalContract, RealPolicy


class RealMultiPanels(unittest.TestCase):
    setUpBase = PortalContract.setUp
    client = identity.Identity.client
    sync = RealPolicy.sync
    login = RealPolicy.login
    stop_pb = RealPolicy.stop_pb
    stop_portal = RealPolicy.stop_portal

    def setUp(self):
        self.setUpBase()
        mode = patch.dict(os.environ, GESTOR_PATH_MODE="YES")
        mode.start()
        self.addCleanup(mode.stop)
        self.owner = self.client()
        self.assertEqual(
            self.owner.post(
                "/api/login", json={"username": "primeira", "password": self.password}
            ).status_code,
            200,
        )
        self.csrf = self.owner.post("/api/identity.status", json={}).json()["csrf"]
        sock = socket.socket()
        sock.bind(("127.0.0.1", 0))
        self.addCleanup(sock.close)
        self.portal_port = sock.getsockname()[1]
        config = uvicorn.Config(
            self.app, log_level="critical", access_log=False, proxy_headers=False
        )
        self.server = uvicorn.Server(config)
        self.thread = threading.Thread(
            target=self.server.run, kwargs={"sockets": [sock]}, daemon=True
        )
        self.thread.start()
        self.addCleanup(self.stop_portal)
        for _ in range(100):
            if self.server.started:
                break
            time.sleep(0.02)
        self.assertTrue(self.server.started)
        self.binary = binary_path(os.environ["GESTOR_TEST_POCKETBASE"])
        self.data = self.root / "data"
        self.pbpass = secrets.token_urlsafe(26)
        self.adminpass = secrets.token_urlsafe(26)
        self.secondpass = secrets.token_urlsafe(26)
        install(self.binary, self.data, identity.EMAIL, self.pbpass)
        self.hooks = self.root / "hooks"
        self.hooks.mkdir()
        migrations = self.root / "migrations"
        addons = identity.ROOT / "addons"
        shutil.copytree(addons / "pocketbase/migrations", migrations)
        for hook in (
            addons / "pocketbase/hooks/gx212_portal.pb.js",
            addons / "identity/gestor_identity.pb.js",
            addons / "pocketbase/license/gx036_panels.pb.js",
        ):
            shutil.copy(hook, self.hooks)
        self.pbpin = self.data / self.pin.name
        shutil.copy(
            self.path.with_name("identity-pb.key"), self.data / "identity-pb.key"
        )
        sync = self.root / "sync.key"
        sync.write_text(secrets.token_hex(32))
        sync.chmod(0o600)
        # Somente nesta base nova e isolada, preparar a conta já verificada e um
        # superusuário efêmero para provar o acesso administrativo independente.
        (migrations / "1796500000_local.js").write_text("""
migrate((app)=>{
 const u=app.findFirstRecordByFilter('users',"id != ''")
 u.setVerified(true)
 app.save(u)
 const v=new Record(app.findCollectionByNameOrId('users'))
 v.setEmail('outra@example.test')
 v.setVerified(true)
 v.setPassword($os.getenv('GX_LOCAL_TEST_SECOND'))
 app.save(v)
 const a=new Record(app.findCollectionByNameOrId('_superusers'))
 a.setEmail('admin@example.test')
 a.setPassword($os.getenv('GX_LOCAL_TEST_PASSWORD'))
 app.save(a)
})
""")
        with socket.socket() as local:
            local.bind(("127.0.0.1", 0))
            port = local.getsockname()[1]
        env = {
            "HOME": str(self.root),
            "TMPDIR": str(self.root),
            "GESTOR_LICENSE_LOCAL_PORT": str(self.portal_port),
            "GESTOR_PB_SYNC_KEY_FILE": str(sync),
            "GX_LOCAL_TEST_PASSWORD": self.adminpass,
            "GX_LOCAL_TEST_SECOND": self.secondpass,
        }
        environ = patch.dict(
            os.environ, GESTOR_PB_PORT=str(port), GESTOR_PB_SYNC_KEY_FILE=str(sync)
        )
        environ.start()
        self.addCleanup(environ.stop)
        self.proc = subprocess.Popen(
            [
                str(self.binary),
                "serve",
                "--http",
                f"127.0.0.1:{port}",
                "--dir",
                str(self.data),
                "--migrationsDir",
                str(migrations),
                "--hooksDir",
                str(self.hooks),
                "--hooksWatch=false",
                "--automigrate=false",
                "--publicDir",
                str(self.root / "empty"),
            ],
            cwd=self.root,
            env=env,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        self.addCleanup(self.stop_pb)
        self.pb = httpx.Client(
            base_url=f"http://127.0.0.1:{port}", trust_env=False, timeout=5
        )
        self.addCleanup(self.pb.close)
        for _ in range(120):
            self.assertIsNone(self.proc.poll(), "Falha na inicialização do laboratório")
            try:
                if self.pb.get("/api/health").is_success:
                    break
            except httpx.TransportError:
                pass
            time.sleep(0.05)
        else:
            self.fail("PocketBase local indisponível")
        self.admin = self.login("_superusers", "admin@example.test", self.adminpass)
        self.user = self.login("users", identity.EMAIL, self.pbpass)
        self.second = self.login("users", "outra@example.test", self.secondpass)
        self.route = "/backend/v1/xui/tenant/panels"
        self.sync()
        self.grants = []
        self.panel_ids = []
        for slug, user in (("primeira", self.user), ("segunda", self.second)):
            owner = self.client(slug)
            self.assertEqual(owner.post("/api/login", json={"username":slug,"password":self.password}).status_code, 200)
            csrf = owner.post("/api/identity.status", json={}).json()["csrf"]
            headers = {"X-CSRF":csrf}
            r = owner.post("/api/identity.begin", json={"purpose":"link"}, headers=headers)
            self.assertEqual(r.status_code, 200)
            challenge = r.json()["challenge"]
            r = self.pb.post("/api/gestor/identity", headers={**user,"Origin":identity.ORIGIN},
                             json={"purpose":"link","slug":slug,"challenge":challenge})
            self.assertEqual(r.status_code, 200)
            proof = r.json()
            r = owner.post("/api/identity.finish", headers=headers,
                           json={**proof,"purpose":"link","challenge":challenge,"password":self.password})
            self.assertEqual(r.status_code, 200)
            cid = self.db.execute("SELECT id FROM saas_companies WHERE slug=?", (slug,)).fetchone()[0]
            principal = self.db.execute("SELECT principal FROM portal_pb_links WHERE company_id=?", (cid,)).fetchone()[0]
            r = self.pb.post("/api/collections/xui_panels/records", headers=self.admin,
                             json={"name":"Fixture "+slug,"base_url":"https://example.invalid","api_type":"xui","enabled":True,"connection_status":"unknown"})
            self.assertEqual(r.status_code, 200)
            panel = r.json()["id"]
            config = self.pb.post("/api/collections/xui_panel_configuration/records", headers=self.admin,
                                  json={"panel":panel,"group_id":"7","access_type":"admin","api_version":"2",
                                        "primary_dns":"https://"+slug+".example.invalid",
                                        "random_dns":["https://backup.example.invalid"],"max_client_connections":4,
                                        "default_password_ciphertext":"fixture-secret"})
            self.assertEqual(config.status_code, 200, "Falha criando configuracao ficticia")
            self.panel_ids.append(panel)
            self.grants.append({"company":cid,"principal":principal,"panels":[panel]})
        self.bindings = self.data / "gx036-panel-bindings.json"
        self.write_bindings(self.grants)

    def write_bindings(self, grants):
        tmp = self.bindings.with_suffix(".tmp")
        tmp.write_text(json.dumps(grants))
        tmp.chmod(0o600)
        tmp.replace(self.bindings)

    def expect(self, user, panel):
        r = self.pb.get(self.route, headers=user)
        self.assertEqual(r.status_code, 200, "Consulta autenticada recusada")
        self.assertEqual(r.headers.get("cache-control"), "no-store")
        data = r.json()["data"]
        self.assertEqual([p["id"] for p in data], [panel])
        self.assertEqual(set(data[0]), {"id","name","status","enabled","configuration","revision"})
        slug = "primeira" if panel == self.panel_ids[0] else "segunda"
        config = data[0]["configuration"]
        self.assertEqual(config["primaryDns"], "https://"+slug+".example.invalid")
        self.assertEqual(config["randomDns"], ["https://backup.example.invalid"])
        self.assertEqual(config["maxClientConnections"], 4)
        self.assertNotIn("fixture-secret", r.text)

    def test_real_two_companies(self):
        self.expect(self.user, self.panel_ids[0])
        self.expect(self.second, self.panel_ids[1])
        r = self.pb.get(self.route, headers=self.user, params={"company":self.grants[1]["company"],"panel":self.panel_ids[1]})
        self.assertEqual(r.status_code, 200)
        self.assertEqual([p["id"] for p in r.json()["data"]], [self.panel_ids[0]])
        r = self.pb.get("/api/collections/xui_panels/records/"+self.panel_ids[1], headers=self.user)
        self.assertIn(r.status_code, (403,404))
        self.assertEqual(self.pb.get(self.route).status_code, 401)
        first = self.pb.get(self.route, headers=self.user).json()["data"][0]
        second = self.pb.get(self.route, headers=self.second).json()["data"][0]
        rename = self.route + "/rename"
        request = {"panelId":first["id"],"name":"Renamed fixture","revision":first["revision"]}
        self.assertEqual(self.pb.post(rename, headers=self.second, json=request).status_code, 403)
        self.assertEqual(self.pb.post(rename, headers=self.user, json=request).status_code, 200)
        self.assertEqual(self.pb.post(rename, headers=self.user, json=request).status_code, 409)
        self.assertEqual(self.pb.get(self.route, headers=self.user).json()["data"][0]["name"], "Renamed fixture")
        self.assertEqual(self.pb.get(self.route, headers=self.second).json()["data"][0], second)
        current = self.pb.get(self.route, headers=self.user).json()["data"][0]
        settings = {"panelId":current["id"],"revision":current["configuration"]["revision"],
                    "primaryDns":"https://new.example.invalid","randomDns":"https://alt.example.invalid",
                    "timezone":"America/Sao_Paulo","displayOrder":3}
        endpoint = self.route + "/settings"
        self.assertEqual(self.pb.post(endpoint, headers=self.second, json=settings).status_code, 403)
        self.assertEqual(self.pb.post(endpoint, headers=self.user, json=settings).status_code, 200)
        self.assertEqual(self.pb.post(endpoint, headers=self.user, json=settings).status_code, 409)
        updated = self.pb.get(self.route, headers=self.user).json()["data"][0]["configuration"]
        self.assertEqual(updated["primaryDns"], settings["primaryDns"])
        self.assertEqual(updated["randomDns"], [settings["randomDns"]])
        self.assertEqual(updated["timezone"], settings["timezone"])
        self.assertEqual(updated["displayOrder"], 3)
        self.assertEqual(updated["maxClientConnections"], 4)
        self.assertEqual(self.pb.get(self.route, headers=self.second).json()["data"][0], second)
        profile = {"panelId":current["id"],"revision":updated["revision"],
                   "maxClientConnections":5,"maxServerClients":100,
                   "templateLanguage":"pt-BR","trialTemplate":"Teste ficticio"}
        endpoint = self.route + "/profile"
        self.assertEqual(self.pb.post(endpoint, headers=self.second, json=profile).status_code, 403)
        self.assertEqual(self.pb.post(endpoint, headers=self.user, json=profile).status_code, 200)
        self.assertEqual(self.pb.post(endpoint, headers=self.user, json=profile).status_code, 409)
        result = self.pb.get(self.route, headers=self.user).json()["data"][0]["configuration"]
        for field in ("maxClientConnections","maxServerClients","templateLanguage","trialTemplate"):
            self.assertEqual(result[field], profile[field])
        self.assertEqual(result["primaryDns"], updated["primaryDns"])
        self.assertEqual(self.pb.get(self.route, headers=self.second).json()["data"][0], second)
        # Corrupt operator assignment must fail closed for both companies.
        bad = json.loads(json.dumps(self.grants))
        bad[1]["panels"] = [self.panel_ids[0]]
        self.write_bindings(bad)
        for user in (self.user,self.second):
            self.assertEqual(self.pb.get(self.route, headers=user).status_code, 403)
        self.write_bindings(self.grants)
        self.db.execute("UPDATE saas_companies SET suspended=1 WHERE id=?", (self.grants[0]["company"],))
        self.assertEqual(self.pb.get(self.route, headers=self.user).status_code, 403)
        self.expect(self.second, self.panel_ids[1])
        self.sync()
        self.assertEqual(self.pb.get(self.route, headers=self.user).status_code, 403)
        self.expect(self.second, self.panel_ids[1])
        self.db.execute("DELETE FROM portal_pb_links WHERE company_id=?", (self.grants[1]["company"],))
        self.assertEqual(self.pb.get(self.route, headers=self.second).status_code, 403)
