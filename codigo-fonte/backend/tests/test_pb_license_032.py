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


class PortalContract(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.password = secrets.token_urlsafe(24)
        self.path, key = identity.state(
            self.root, "gestor.hiperapps.online", self.password
        )
        self.app = portal.app_for(self.path, key, identity.ORIGIN, self.root)
        self.db = auth.dbopen(self.path)
        self.addCleanup(self.db.close)
        self.company = self.db.execute(
            "SELECT id FROM saas_companies WHERE slug='primeira'"
        ).fetchone()[0]
        self.pin = self.path.with_name("gx-license-company")
        self.pin.write_text(self.company + "\n")
        self.pin.chmod(0o600)
        self.url = "/internal/gx-license-v1"

    def test_private_origin_and_absent_signature(self):
        with TestClient(
            self.app, base_url="http://127.0.0.1:19372", client=("127.0.0.1", 10000)
        ) as c:
            for headers in (
                {},
                {"Origin": identity.ORIGIN},
                {"X-Gestor-Mounted": "yes"},
                {"Host": "gestor.hiperapps.online"},
                {"Forwarded": "for=local"},
            ):
                with self.subTest(headers=headers):
                    response = c.post(
                        self.url,
                        json={"payload": "[]", "mac": "0" * 64},
                        headers=headers,
                    )
                    self.assertEqual(response.status_code, 403)
                    self.assertNotIn(self.company, response.text)
                    self.assertIn("no-store", response.headers["cache-control"])
        for prefix in (
            b"/gestor-saas",
            b"/gestor-saas/empresa/primeira",
            b"/gestor-admin",
        ):
            with self.assertRaises(mount.Invalid):
                mount.route(prefix + self.url.encode(), "POST")


@unittest.skipUnless(
    os.environ.get("GESTOR_TEST_POCKETBASE"), "Requer PocketBase de laboratório"
)
class RealPolicy(unittest.TestCase):
    setUpBase = PortalContract.setUp
    client = identity.Identity.client
    post = identity.Identity.post
    begin = identity.Identity.begin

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
        install(self.binary, self.data, identity.EMAIL, self.pbpass)
        self.hooks = self.root / "hooks"
        self.hooks.mkdir()
        migrations = self.root / "migrations"
        addons = identity.ROOT / "addons"
        shutil.copytree(addons / "pocketbase/migrations", migrations)
        for hook in (
            addons / "pocketbase/hooks/gx212_portal.pb.js",
            addons / "identity/gestor_identity.pb.js",
            addons / "pocketbase/license/gx032_license.pb.js",
        ):
            shutil.copy(hook, self.hooks)
        self.pbpin = self.data / self.pin.name
        shutil.copy(self.pin, self.pbpin)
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
        self.route = "/api/collections/plans/records"
        self.sync()
        self.assertEqual(
            self.pb.get(self.route, headers=self.user).status_code,
            403,
            "Vínculo ausente deve bloquear",
        )
        self.link()

    def sync(self):
        self.assertEqual(pb_sync.flush(self.db)["counts"]["synced"], 2)

    def login(self, collection, email, password):
        r = self.pb.post(
            f"/api/collections/{collection}/auth-with-password",
            json={"identity": email, "password": password},
        )
        self.assertEqual(r.status_code, 200)
        return {"Authorization": r.json()["token"]}

    def link(self):
        challenge = self.begin("link")
        proof = self.pb.post(
            "/api/gestor/identity",
            headers={**self.user, "Origin": identity.ORIGIN},
            json={"purpose": "link", "slug": "primeira", "challenge": challenge},
        )
        self.assertEqual(proof.status_code, 200)
        r = self.post(
            "finish",
            dict(
                proof.json(),
                challenge=challenge,
                purpose="link",
                password=self.password,
            ),
        )
        self.assertEqual(r.status_code, 200)

    def stop_pb(self):
        self.proc.terminate()
        self.proc.wait(timeout=10)

    def stop_portal(self):
        self.server.should_exit = True
        self.thread.join(4)
        self.assertFalse(self.thread.is_alive())

    def check(self, status):
        self.assertEqual(self.pb.get(self.route, headers=self.user).status_code, status)

    def test_all_collections_actions_and_recovery(self):
        names = [
            "agent_conversations",
            "agent_messages",
            "ai_settings",
            "audit_logs",
            "clients",
            "contacts",
            "crm_leads",
            "expenses",
            "invoices",
            "lead_interactions",
            "payments",
            "plans",
            "resellers",
            "sdr_logs",
            "servers",
            "settings",
        ]
        for name in names:
            with self.subTest(name=name):
                path = f"/api/collections/{name}/records"
                self.assertEqual(self.pb.get(path, headers=self.user).status_code, 200)
        r = self.pb.post(self.route, headers=self.user, json={"name": "Plano local"})
        self.assertEqual(r.status_code, 200)
        item = self.route + "/" + r.json()["id"]
        by_id = "/api/collections/" + r.json()["collectionId"] + "/records"
        self.assertEqual(
            self.pb.patch(
                item, headers=self.user, json={"name": "Revisado"}
            ).status_code,
            200,
        )
        self.db.execute(
            "UPDATE saas_companies SET suspended=1 WHERE id=?", (self.company,)
        )
        # A réplica ainda não recebeu a mudança.
        self.check(403)
        self.sync()
        for name in names:
            with self.subTest(suspended=name):
                path = f"/api/collections/{name}/records"
                self.assertEqual(self.pb.get(path, headers=self.user).status_code, 403)
        for method, path, body in (
            ("GET", by_id, None),
            ("GET", item, None),
            ("PATCH", item, {"name": "Bloqueado"}),
            ("POST", self.route, {"name": "Bloqueado"}),
            ("DELETE", item, None),
        ):
            self.assertEqual(
                self.pb.request(method, path, json=body, headers=self.user).status_code,
                403,
            )
        self.assertEqual(
            self.pb.get(item, headers=self.admin).json()["name"], "Revisado"
        )
        self.assertEqual(
            self.pb.get(self.route, headers=self.admin).json()["totalItems"], 1
        )
        self.login("users", identity.EMAIL, self.pbpass)
        self.assertEqual(
            self.pb.get(
                "/api/collections/users/records", headers=self.user
            ).status_code,
            200,
        )
        self.db.execute(
            "UPDATE saas_companies SET suspended=0 WHERE id=?", (self.company,)
        )
        self.check(403)
        self.sync()
        self.check(200)
        self.assertEqual(self.pb.delete(item, headers=self.user).status_code, 204)

    def test_expiry_maintenance_and_unlink(self):
        self.check(200)
        self.db.execute(
            "UPDATE saas_companies SET expires_at=? WHERE id=?",
            (int(time.time()) - 1, self.company),
        )
        self.sync()
        self.check(403)
        self.db.execute(
            "UPDATE saas_companies SET expires_at=?,generation=generation+1 WHERE id=?",
            (int(time.time()) + 3600, self.company),
        )
        self.sync()
        self.check(200)
        import uuid

        from control import saas

        for maintenance, status in ((True, 403), (False, 200)):
            saas.dispatch(
                self.db,
                secrets.token_bytes(32),
                "teste",
                "saas.settings",
                {"base_domain": "gestor.hiperapps.online", "maintenance": maintenance},
                str(uuid.uuid4()),
            )
            self.check(status)
        # A troca de geração encerrou a sessão anterior do portal.
        self.assertEqual(
            self.owner.post(
                "/api/login", json={"username": "primeira", "password": self.password}
            ).status_code,
            200,
        )
        self.csrf = self.owner.post("/api/identity.status", json={}).json()["csrf"]
        self.assertEqual(
            self.post("unlink", {"password": self.password}).status_code, 200
        )
        self.check(403)

    def test_wrong_company_modified_replica_and_unavailable_control(self):
        self.check(200)
        other = self.db.execute(
            "SELECT id FROM saas_companies WHERE slug='segunda'"
        ).fetchone()[0]
        self.pbpin.write_text(other)
        self.check(403)
        self.pbpin.write_text(self.company)
        self.pin.chmod(0o644)
        self.check(403)
        self.pin.chmod(0o600)
        self.check(200)
        records = "/api/collections/gx212_licenses/records"
        rows = self.pb.get(records, headers=self.admin).json()["items"]
        for row in rows:
            self.assertEqual(
                self.pb.patch(
                    records + "/" + row["id"],
                    headers=self.admin,
                    json={"generation": row["generation"] + 1},
                ).status_code,
                200,
            )
        self.check(403)
        for row in rows:
            self.assertEqual(
                self.pb.patch(
                    records + "/" + row["id"],
                    headers=self.admin,
                    json={"generation": row["generation"]},
                ).status_code,
                200,
            )
        self.check(200)
        self.stop_portal()
        self.check(403)
        self.assertEqual(self.pb.get(self.route, headers=self.admin).status_code, 200)

    def test_bound_decision_only_direct_loopback_and_current_proof(self):
        original = portal._pb_license_decision
        with patch.object(portal, "_pb_license_decision", wraps=original) as observed:
            self.check(200)
            packet = observed.call_args.args[2]
        with TestClient(
            self.app, base_url="http://127.0.0.1:19372", client=("127.0.0.1", 10000)
        ) as c:
            for header in (
                {"Origin": identity.ORIGIN},
                {"Host": "gestor.hiperapps.online"},
                {"X-Forwarded-For": "127.0.0.1"},
                {"X-Gestor-Mounted": "yes"},
            ):
                self.assertEqual(
                    c.post(self.url, json=packet, headers=header).status_code, 403
                )
            self.assertEqual(
                c.post(self.url, json=dict(packet, mac="0" * 64)).status_code, 403
            )
            values = json.loads(packet["payload"])
            values[0] -= 60
            old = json.dumps(values, separators=(",", ":"))
            key = self.path.with_name("identity-pb.key").read_bytes().strip()
            self.assertEqual(
                c.post(
                    self.url,
                    json={
                        "payload": old,
                        "mac": portal.mac(key, "gx032.check\n" + old),
                    },
                ).status_code,
                403,
            )
        answered = original(self.path, "gestor.hiperapps.online", packet)
        with patch.object(portal, "_pb_license_decision", return_value=answered):
            self.check(403)
        self.check(200)

    def test_multiple_accounts_require_a_different_profile(self):
        self.check(200)
        password = secrets.token_urlsafe(24)
        r = self.pb.post(
            "/api/collections/users/records",
            headers=self.admin,
            json={
                "email": "outra@example.test",
                "password": password,
                "passwordConfirm": password,
                "verified": True,
            },
        )
        self.assertEqual(r.status_code, 200)
        self.check(403)
        self.assertEqual(self.pb.get(self.route, headers=self.admin).status_code, 200)
