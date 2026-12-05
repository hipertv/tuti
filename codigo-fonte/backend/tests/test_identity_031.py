"""Ensaios descartáveis do vínculo opcional de identidade. Nenhuma conta externa."""

from contextlib import contextmanager, closing
import concurrent.futures
import os
from pathlib import Path
import secrets
import shutil
import socket
import sqlite3
import subprocess
import tempfile
import time
import unittest
from unittest.mock import patch
import uuid

import httpx
from fastapi.testclient import TestClient
from addons.identity.enable import activate
from control import auth, portal, saas

ROOT = Path(__file__).resolve().parents[1]
ORIGIN = "https://gestor.hiperapps.online"
EMAIL = "teste@example.test"


@contextmanager
def pocketbase(temp, password, origin=ORIGIN):
    hooks, migrations, data = (temp / n for n in ("hooks", "migrations", "pbdata"))
    for folder in (hooks, migrations, data):
        folder.mkdir(mode=0o700)
    shutil.copyfile(
        ROOT / "addons/identity/gestor_identity.pb.js", hooks / "gestor_identity.pb.js"
    )
    shutil.copy(temp / "state/identity-pb.key", data / "identity-pb.key")
    (migrations / "1700000000_local.js").write_text("""
migrate((app) => {
  for (const [email, verified] of [['teste@example.test', true], ['pendente@example.test', false]]) {
    const row = new Record(app.findCollectionByNameOrId('users'))
    row.set('email',email)
    row.set('verified',verified)
    row.set('password',$os.getenv('GESTOR_TEST_PRIVATE'))
    app.save(row)
  }
}, () => {})
""")
    with closing(socket.socket()) as sock:
        sock.bind(("127.0.0.1", 0))
        host = "127.0.0.1:" + str(sock.getsockname()[1])
    proc = subprocess.Popen(
        [
            os.environ["GESTOR_TEST_POCKETBASE"],
            "serve",
            "--http=" + host,
            "--dir=" + str(data),
            "--hooksDir=" + str(hooks),
            "--migrationsDir=" + str(migrations),
            "--hooksWatch=false",
            "--dev=false",
            "--publicDir=" + str(temp / "empty"),
        ],
        env={
            "PATH": os.environ["PATH"],
            "GESTOR_TEST_PRIVATE": password,
            "GESTOR_IDENTITY_LOCAL_ORIGIN": origin,
        },
        cwd=temp,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    try:
        with httpx.Client(base_url="http://" + host, trust_env=False, timeout=3) as pb:
            for _ in range(120):
                if proc.poll() is not None:
                    raise RuntimeError("PocketBase local não iniciou")
                try:
                    if pb.get("/api/health").is_success:
                        break
                except httpx.TransportError:
                    pass
                time.sleep(0.05)
            else:
                raise RuntimeError("Sem resposta do PocketBase local")
            yield pb
    finally:
        proc.terminate()
        proc.wait(timeout=10)


def state(temp, base, password):
    root = temp / "state"
    root.mkdir(mode=0o700)
    dbpath = root / "control.sqlite"
    key = secrets.token_bytes(32)
    with closing(auth.dbopen(dbpath)) as db:
        auth.init(db)
        saas.init(db)
        portal.init(db)

        def save(action, **data):
            return saas.dispatch(
                db, key, "local", "saas." + action, data, str(uuid.uuid4())
            )

        save("settings", base_domain=base)
        plan = save("plan", name="Plano", amount_cents=1000, duration_days=30)["id"]
        for name, email in (("primeira", EMAIL), ("segunda", "outra@example.test")):
            cid = save("company", name=name, email=email, slug=name, plan_id=plan)["id"]
            db.execute(
                "INSERT INTO portal_users VALUES(?,?,?,?,?,?)",
                (cid, name, auth.password(password), name, "smtp", email),
            )
    activate(dbpath, temp / "before.sqlite")
    return dbpath, key


class Identity(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.temp = Path(temp.name)
        env = patch.dict(os.environ, GESTOR_PATH_MODE="YES")
        env.start()
        self.addCleanup(env.stop)
        self.password = secrets.token_urlsafe(32)
        self.path, self.key = state(self.temp, ORIGIN.split("//")[1], self.password)
        self.db = auth.dbopen(self.path)
        self.addCleanup(self.db.close)
        self.app = portal.app_for(self.path, self.key, ORIGIN, self.temp)
        self.owner = self.client()
        self.assertEqual(
            self.owner.post(
                "/api/login", json=dict(username="primeira", password=self.password)
            ).status_code,
            200,
        )
        self.csrf = self.owner.post("/api/identity.status", json={}).json()["csrf"]

    def client(self, slug="primeira"):
        url = ORIGIN.replace("://", "://" + slug + ".")
        c = TestClient(
            self.app,
            base_url=url,
            client=("127.0.0.1", 50001),
            headers={"Origin": url, "X-Gestor-Mounted": "yes"},
        )
        self.addCleanup(c.close)
        return c

    def post(self, action, d, c=None, csrf=True):
        return (c or self.owner).post(
            "/api/identity." + action,
            json=d,
            headers={"X-CSRF": self.csrf} if csrf else {},
        )

    def begin(self, purpose):
        result = self.post("begin", dict(purpose=purpose))
        self.assertEqual(result.status_code, 200)
        return result.json()["challenge"]

    def proof(self, purpose="login", subject="titular"):
        challenge = self.begin(purpose)
        key = (self.path.parent / "identity-pb.key").read_bytes().strip()
        contact = portal.mac(key, "contact\n" + EMAIL)
        message = "\n".join(
            (
                "gestor-portal-v1",
                ORIGIN,
                "primeira",
                purpose,
                challenge,
                "users01",
                subject,
                contact,
            )
        )
        return dict(
            purpose=purpose,
            challenge=challenge,
            collection="users01",
            subject=subject,
            proof=portal.mac(key, message),
        )

    def link(self):
        self.assertEqual(
            self.post(
                "finish", dict(self.proof("link"), password=self.password)
            ).status_code,
            200,
        )

    def test_backup_and_activation_are_exclusive(self):
        with closing(sqlite3.connect(self.temp / "before.sqlite")) as db:
            self.assertFalse(portal.has_identity(db))
            self.assertEqual(
                db.execute("SELECT count(*) FROM portal_users").fetchone()[0], 2
            )
        with self.assertRaises(ValueError):
            activate(self.path, self.temp / "second.sqlite")
        self.assertFalse((self.temp / "second.sqlite").exists())

    def test_explicit_link_and_current_password(self):
        self.assertEqual(self.post("finish", self.proof()).status_code, 403)
        self.assertEqual(
            self.post("begin", dict(purpose="link"), csrf=False).status_code, 403
        )
        data = self.proof("link")
        self.assertEqual(
            self.post("finish", dict(data, password="incorreta")).status_code, 403
        )
        self.assertEqual(
            self.post("finish", dict(data, password=self.password)).status_code, 403
        )
        self.link()
        self.assertEqual(
            self.post("finish", self.proof(subject="outra")).status_code, 403
        )

    def test_scope_expiration_generation_and_unlink(self):
        self.link()
        fresh = self.client()
        data = self.proof()
        self.assertEqual(
            self.post("finish", data, self.client("segunda")).status_code, 403
        )
        self.db.execute("UPDATE portal_pb_challenges SET expires=0")
        self.assertEqual(self.post("finish", data, fresh).status_code, 403)
        data = self.proof()
        self.db.execute("UPDATE saas_companies SET suspended=1 WHERE slug='primeira'")
        self.assertEqual(self.post("finish", data, fresh).status_code, 403)
        self.db.execute("UPDATE saas_companies SET suspended=0 WHERE slug='primeira'")
        good = self.proof()
        self.assertEqual(self.post("finish", good, fresh).status_code, 200)
        self.assertEqual(self.post("finish", good, self.client()).status_code, 403)
        self.assertTrue(fresh.post("/api/me", json={}).json()["identity_linked"])
        pending = self.proof()
        self.assertEqual(
            self.post("unlink", dict(password=self.password)).status_code, 200
        )
        self.assertEqual(fresh.post("/api/me", json={}).status_code, 401)
        self.assertEqual(self.post("finish", pending, fresh).status_code, 403)
        self.assertFalse(self.db.execute("SELECT 1 FROM sessions").fetchone())

    def test_proof_and_contact_must_match_and_be_single_use(self):
        challenge = self.proof("link")
        challenge["password"] = self.password
        altered = dict(challenge, proof="0" * 64)
        self.assertEqual(self.post("finish", altered).status_code, 403)
        self.assertEqual(self.post("finish", challenge).status_code, 403)
        self.db.execute(
            "UPDATE portal_users SET channel='whatsapp' WHERE username='primeira'"
        )
        fresh = dict(self.proof("link"), password=self.password)
        self.assertEqual(self.post("finish", fresh).status_code, 403)
        self.assertFalse(self.db.execute("SELECT 1 FROM portal_pb_links").fetchone())

    def test_generation_rotation_drops_pending_grant(self):
        self.link()
        data = self.proof()
        self.db.execute("UPDATE saas_companies SET generation=generation+1")
        self.assertEqual(self.post("finish", data, self.client()).status_code, 403)

    def test_key_absence_and_password_reset_end_access(self):
        self.link()
        fresh = self.client()
        self.assertEqual(self.post("finish", self.proof(), fresh).status_code, 200)
        key = self.path.with_name("identity-pb.key")
        key.chmod(0o644)
        self.assertEqual(fresh.post("/api/me", json={}).status_code, 401)
        key.chmod(0o600)
        self.db.execute(
            "UPDATE portal_users SET pw=?", (auth.password(secrets.token_urlsafe(24)),)
        )
        self.assertEqual(fresh.post("/api/me", json={}).status_code, 401)
        self.assertEqual(
            self.post("finish", self.proof(), self.client()).status_code, 403
        )

    def test_simultaneous_finish_issues_one_session(self):
        self.link()
        data = self.proof()
        clients = [self.client(), self.client()]
        with concurrent.futures.ThreadPoolExecutor(2) as pool:
            statuses = list(
                pool.map(lambda c: self.post("finish", data, c).status_code, clients)
            )
        self.assertEqual(sorted(statuses), [200, 403])

    @unittest.skipUnless(
        os.getenv("GESTOR_TEST_POCKETBASE"), "PocketBase 0.40.6 local necessário"
    )
    def test_real_authenticated_hook(self):
        password = secrets.token_urlsafe(24)
        with pocketbase(self.temp, password) as pb:

            def authenticate(email):
                result = pb.post(
                    "/api/collections/users/auth-with-password",
                    json={"identity": email, "password": password},
                )
                self.assertEqual(result.status_code, 200)
                return {"Origin": ORIGIN, "Authorization": result.json()["token"]}

            endpoint = "/api/gestor/identity"
            self.assertFalse(
                pb.post(endpoint, json={"purpose": "available"}).is_success
            )
            pending = authenticate("pendente@example.test")
            self.assertEqual(
                pb.post(
                    endpoint, headers=pending, json={"purpose": "available"}
                ).status_code,
                403,
            )
            headers = authenticate(EMAIL)
            self.assertEqual(
                pb.post(
                    endpoint, headers=headers, json={"purpose": "available"}
                ).status_code,
                200,
            )
            for purpose in ("link", "login"):
                challenge = self.begin(purpose)
                request = dict(purpose=purpose, slug="primeira", challenge=challenge)
                grant = pb.post(endpoint, headers=headers, json=request)
                self.assertEqual(grant.status_code, 200)
                self.assertEqual(set(grant.json()), {"collection", "subject", "proof"})
                data = dict(grant.json(), challenge=challenge, purpose=purpose)
                if purpose == "link":
                    data["password"] = self.password
                dest = self.owner if purpose == "link" else self.client()
                self.assertEqual(self.post("finish", data, dest).status_code, 200)
                self.assertEqual(
                    dest.post("/api/me", json={}).json()["username"], "primeira"
                )
                self.assertEqual(self.post("finish", data, dest).status_code, 403)
