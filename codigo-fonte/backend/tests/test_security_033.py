"""Regressões da política de login em cópias SQLite temporárias."""
import base64
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
import json
from pathlib import Path
import secrets
import tempfile
from threading import Event
import unittest
from unittest.mock import patch
import uuid

from fastapi.testclient import TestClient
from control import auth, portal, saas, web


class LoginPolicy(unittest.TestCase):
    origin = "https://controle.example.test"

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        root = Path(temp.name)
        self.path = root / "control.sqlite"
        self.key = secrets.token_bytes(32)
        self.pw = secrets.token_urlsafe(22)
        self.at = 1800000000
        timer = patch.object(auth, "now", side_effect=lambda: self.at)
        timer.start()
        self.addCleanup(timer.stop)
        web.setup(self.path)
        self.db = auth.dbopen(self.path)
        self.addCleanup(self.db.close)
        portal.init(self.db)
        self.app = web.app_for(self.path, self.key, self.origin, root, root / "queue")
        self.seeds = {}
        for name in ("owner", "operator", "viewer"):
            seed = self.seeds[name] = secrets.token_bytes(20)
            auth.add(self.db, self.key, {
                "username": name, "role": name, "password": self.pw,
                "seed": base64.b32encode(seed).decode(),
                "otp": auth.totp(seed, self.at // 30 - 1),
            })
        self.client = self.new_client()
        self.csrf = ""
        self.assertEqual(self.signin().status_code, 200)

    def new_client(self):
        return TestClient(self.app, base_url=self.origin, headers={"origin": self.origin})

    def code(self, name="owner"):
        return auth.totp(self.seeds[name], self.at // 30)

    def signin(self, name="owner", code=True, password=None):
        data = {"username": name, "password": self.pw if password is None else password}
        if code:
            data["otp"] = self.code(name)
        response = self.client.post("/api/auth.login", json=data)
        if response.is_success:
            self.csrf = response.json()["csrf"]
        return response

    def post(self, action, data=None, **extra_headers):
        return self.client.post("/api/" + action, json={} if data is None else data,
            headers={"X-CSRF": self.csrf, "X-Request-ID": str(uuid.uuid4()), **extra_headers})

    def setpolicy(self, required, **override):
        data = {"required": required, "password": self.pw, "otp": self.code()}
        data.update(override)
        return self.post("auth.setLoginPolicy", data)

    def disable(self):
        self.at += 30
        self.assertEqual(self.setpolicy(False).status_code, 200)
        self.assertFalse(self.signin(code=False).json()["fresh"])

    def test_default_and_strict_boolean(self):
        self.assertEqual(self.post("auth.loginPolicy").json(), {"required": True})
        self.assertEqual(self.signin(code=False).status_code, 401)
        self.assertEqual(self.signin().status_code, 401)  # Código já consumido.
        for value in ("false", 0, None, {}):
            self.assertEqual(self.setpolicy(value).status_code, 400)
            self.db.execute("UPDATE saas_settings SET data=json_set(data,'$.admin_login_totp',json(?))",
                            (json.dumps(value),))
            self.assertTrue(auth.login_totp_required(self.db))

    def test_confirmation_origin_csrf_uuid_owner_and_roles(self):
        self.at += 30
        proof = {"required": False, "password": self.pw, "otp": self.code()}
        for headers, status in [({"Origin": "https://outro.example.test"}, 403),
                                ({"X-CSRF": ""}, 403), ({"X-Request-ID": "invalido"}, 400)]:
            self.assertEqual(self.post("auth.setLoginPolicy", proof, **headers).status_code, status)
        for role in ("operator", "viewer"):
            self.assertTrue(self.signin(role).is_success)
            self.assertEqual(self.setpolicy(False, otp=self.code(role)).status_code, 403)
        self.assertTrue(auth.login_totp_required(self.db))

    def test_policy_requires_both_factors_even_when_fresh(self):
        self.assertEqual(self.setpolicy(False).status_code, 403)
        self.at += 30
        for fields in ({"password": "invalida"}, {"otp": ""}, {"otp": "abc"}):
            self.assertEqual(self.setpolicy(False, **fields).status_code, 403)
        self.assertTrue(auth.login_totp_required(self.db))
        self.assertEqual(self.setpolicy(False).status_code, 200)
        self.assertEqual(self.post("auth.me").status_code, 401)

    def test_every_critical_route_requires_stepup_after_password_only(self):
        self.disable()
        for action in sorted(web.WRITE - {"auth.setLoginPolicy"}):
            with self.subTest(action=action):
                if action in ("upgrade.preview", "upgrade.install"):
                    r = self.client.post("/api/" + action, content=b"",
                          headers={"Content-Type": "application/octet-stream","X-CSRF":self.csrf})
                else:
                    r = self.post(action)
                self.assertEqual(r.status_code, 428)
        self.assertEqual(self.post("auth.reauth", {"password": self.pw}).status_code, 401)
        self.assertEqual(self.setpolicy(True).status_code, 403)
        self.assertEqual(self.post("saas.read").status_code, 200)
        self.at += 30
        self.assertTrue(self.post("auth.reauth", {"password": self.pw,"otp": self.code()}).json()["fresh"])
        self.assertEqual(self.post("saas.settings", {"trial_hours": 6}).status_code, 200)
        self.at += 300
        self.assertEqual(self.post("saas.settings", {"trial_hours": 9}).status_code, 428)
        self.assertEqual(self.post("auth.reauth", {"password": self.pw}).status_code, 401)

    def test_idle_and_absolute_limits_apply_to_password_only_sessions(self):
        self.disable()
        self.at += 1200
        self.assertEqual(self.post("auth.me").status_code,401)
        self.assertFalse(self.signin(code=False).json()["fresh"])
        for unused in range(28):
            self.at += 1000
            self.assertTrue(self.post("auth.me").is_success)
        self.at += 800
        self.assertEqual(self.post("auth.me").status_code,401)

    def test_limit_persists_across_failed_changes(self):
        for unused in range(8):
            self.assertEqual(self.setpolicy(False, otp="").status_code, 403)
        self.at += 30
        self.assertEqual(self.setpolicy(False).status_code, 429)
        self.assertTrue(auth.login_totp_required(self.db))
        self.at += 901
        self.assertEqual(self.setpolicy(False).status_code, 200)

    def test_preserves_users_enrollment_settings_and_portal_sessions(self):
        def accounts():
            return [tuple(r) for r in self.db.execute("SELECT name,role,pw,seed,active FROM admins ORDER BY name")]
        before = accounts()
        original = self.post("saas.read").json()["settings"]
        def save(action, data):
            return saas.dispatch(self.db,self.key,"owner","saas."+action,data,str(uuid.uuid4()))["id"]
        plan = save("plan", {"name":"Plano de teste","amount_cents":1300,"duration_days":30})
        cid = save("company", {"name":"Empresa Teste","slug":"empresa-teste","email":"a@example.test","plan_id":plan})
        self.db.execute("INSERT INTO portal_users VALUES(?,?,?,?,?,?)",
                        (cid,"titular",auth.password(self.pw),"Titular","smtp","a@example.test"))
        self.db.execute("INSERT INTO portal_sessions VALUES(?,?,?,?)",
                        ("sessao-titular", cid, 1, self.at+3600))
        self.db.execute("INSERT INTO saas_integrations VALUES(?,?,?,?,?)",
                        (cid,"smtp",1,"{}",secrets.token_bytes(16)))
        def tenant_rows():
            return [[tuple(row) for row in self.db.execute("SELECT * FROM "+table)] for table in
                    ("portal_users","portal_sessions","saas_plans","saas_companies","saas_integrations")]
        tenant_before = tenant_rows()
        second = self.new_client()
        self.assertTrue(second.post("/api/auth.login", json={"username":"viewer","password":self.pw,"otp":self.code("viewer")}).is_success)
        self.disable()
        self.assertEqual(second.post("/api/auth.me",json={}).status_code, 401)
        result = self.post("saas.read").json()["settings"]
        self.assertIs(result.pop("admin_login_totp"), False)
        self.assertEqual(result, original)
        self.assertEqual(accounts(), before)
        self.assertEqual(tenant_rows(), tenant_before)
        self.assertFalse(self.signin("viewer", code=False).json()["fresh"])
        self.assertEqual(self.signin(code=False,password="errada").status_code,401)
        self.db.execute("UPDATE admins SET active=0 WHERE name='viewer'")
        self.assertEqual(self.signin("viewer",code=False).status_code,401)
        self.assertEqual(self.db.execute("PRAGMA integrity_check").fetchone()[0],"ok")

    def test_generic_settings_cannot_change_policy_and_restart_reads_saved_value(self):
        self.assertEqual(self.post("saas.settings",{"admin_login_totp":False}).status_code,400)
        self.disable()
        self.at += 30
        self.post("auth.reauth",{"password":self.pw,"otp":self.code()}).raise_for_status()
        self.post("saas.settings",{"trial_hours":8}).raise_for_status()
        with closing(auth.dbopen(self.path)) as other:
            self.assertFalse(auth.login_totp_required(other))
        self.at += 30
        self.assertEqual(self.setpolicy(True).status_code,200)
        self.assertEqual(self.signin(code=False).status_code,401)
        self.at += 30
        self.assertTrue(self.signin().json()["fresh"])

    def test_rollback_on_interrupted_policy_write(self):
        self.db.execute("CREATE TRIGGER stop_change BEFORE DELETE ON sessions BEGIN SELECT RAISE(ABORT,'teste'); END")
        self.at += 30
        self.assertEqual(self.setpolicy(False).status_code,400)
        self.assertTrue(auth.login_totp_required(self.db))
        self.assertTrue(self.post("auth.me").is_success)
        self.db.execute("DROP TRIGGER stop_change")
        self.assertEqual(self.setpolicy(False).status_code,200)

    def test_audit_and_limits_do_not_store_proofs(self):
        self.disable()
        rows = self.db.execute("SELECT name,action,result FROM admin_events WHERE action='auth.setLoginPolicy'").fetchall()
        self.assertEqual([tuple(r) for r in rows],[("owner","auth.setLoginPolicy","desativado")])
        self.assertEqual(self.db.execute("SELECT count(*) FROM operations").fetchone()[0],0)

    def test_login_cannot_cross_concurrent_reenable_with_password_only(self):
        self.disable()
        checked, release = Event(), Event()
        verify = auth.verified_admin
        def paused(db, name, password):
            a = verify(db, name, password)
            if name == "viewer":
                checked.set()
                self.assertTrue(release.wait(10))
            return a
        self.at += 30
        with patch.object(auth,"verified_admin",side_effect=paused), ThreadPoolExecutor(1) as pool:
            future = pool.submit(self.new_client().post,"/api/auth.login",json={"username":"viewer","password":self.pw})
            try:
                self.assertTrue(checked.wait(10))
                self.assertEqual(self.setpolicy(True).status_code,200)
            finally:
                release.set()
            self.assertEqual(future.result().status_code,401)
        self.assertEqual(self.db.execute("SELECT count(*) FROM sessions").fetchone()[0],0)
