"""Integração em bases descartáveis. Nenhuma instância, conta ou chave real é utilizada."""

import hashlib
import http.client
import json
import os
import secrets
import socket
import sqlite3
import subprocess
import tempfile
import time
import unittest
import uuid
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

from control import auth, saas
from control import pb_sync as sync

BASE = Path(__file__).resolve().parents[1]
ADDON = BASE / "addons" / "pocketbase"


class LocalQueue(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.root = Path(t.name)
        self.db = auth.dbopen(self.root / "control.sqlite")
        self.addCleanup(self.db.close)
        self.key = secrets.token_bytes(32)
        saas.init(self.db)
        from control import portal

        auth.init(self.db)
        portal.init(self.db)
        self.plan = self.write(
            "plan", name="Ensaio", amount_cents=1500, duration_days=30
        )
        self.company = self.write(
            "company",
            name="Organização de ensaio",
            slug="primeira",
            email="contato@example.invalid",
            plan_id=self.plan,
        )
        env = patch.dict(
            os.environ, {"GESTOR_PB_PORT": "", "GESTOR_PB_SYNC_KEY_FILE": ""}
        )
        env.start()
        self.addCleanup(env.stop)

    def write(self, action, **data):
        return saas.dispatch(
            self.db, self.key, "ensaio", "saas." + action, data, str(uuid.uuid4())
        )["id"]

    def owner(self, cid, name):
        self.db.execute(
            "INSERT INTO portal_users VALUES(?,?,?,?,?,?)",
            (
                cid,
                name,
                secrets.token_hex(20),
                "Ensaio",
                "smtp",
                name + "@example.invalid",
            ),
        )

    def test_owner_only_atomic_and_backfill(self):
        self.assertFalse(sync.status(self.db)["items"])
        self.db.execute("BEGIN IMMEDIATE")
        self.owner(self.company, "primeiro")
        self.db.rollback()
        self.assertFalse(sync.status(self.db)["items"])
        self.owner(self.company, "primeiro")
        self.assertEqual(
            sync.tenant_status(self.db, self.company)["status"], "disabled"
        )
        self.db.execute("DELETE FROM pb_outbox")
        sync.init(self.db)
        self.assertEqual(sync.status(self.db)["counts"]["pending"], 1)
        self.assertFalse(sync.status(self.db)["enabled"])

    def test_receipt_for_old_revision_never_confirms_new_license(self):
        self.owner(self.company, "primeiro")
        row, lease = sync._claim(self.db)
        self.assertIsNone(sync._claim(self.db))
        self.write("license", id=self.company, op="suspend")
        sync._finish(self.db, row, lease, "")
        item = sync.status(self.db)["items"][0]
        self.assertEqual(
            (item["state"], item["revision"], item["generation"]), ("pending", 2, 2)
        )
        payload = json.loads(sync._payload(sync._claim(self.db)[0]))
        self.assertNotIn("pw", payload)
        self.assertNotIn("email", payload)
        self.assertTrue(payload["suspended"])

    def test_bad_config_and_unknown_company(self):
        os.environ["GESTOR_PB_PORT"] = "1234"
        self.assertFalse(sync.status(self.db)["enabled"])
        with self.assertRaises(ValueError):
            sync.reconcile(self.db, self.company)


@unittest.skipUnless(
    os.environ.get("GESTOR_TEST_POCKETBASE"),
    "Defina GESTOR_TEST_POCKETBASE para o ensaio real.",
)
class ExistingPocketBase(unittest.TestCase):
    write = LocalQueue.write
    owner = LocalQueue.owner

    def setUp(self):
        from bootstrap_pb.install import binary_path, install

        LocalQueue.setUp(self)
        self.pb = binary_path(os.environ["GESTOR_TEST_POCKETBASE"])
        self.data = self.root / "data"
        install(
            self.pb,
            self.data,
            secrets.token_hex(10) + "@example.invalid",
            secrets.token_urlsafe(28),
        )
        self.old = self.legacy()
        self.key_file = self.root / "sync.key"
        self.key_file.write_text(secrets.token_hex(32) + "\n")
        self.key_file.chmod(0o600)
        self.empty = self.root / "empty"
        self.empty.mkdir()
        with socket.socket() as s:
            s.bind(("127.0.0.1", 0))
            self.port = s.getsockname()[1]
        os.environ.update(
            GESTOR_PB_PORT=str(self.port), GESTOR_PB_SYNC_KEY_FILE=str(self.key_file)
        )
        self.env = dict(
            HOME=str(self.root),
            TMPDIR=str(self.root),
            GESTOR_PB_SYNC_KEY_FILE=str(self.key_file),
        )
        self.flags = [
            "--dir",
            str(self.data),
            "--migrationsDir",
            str(ADDON / "migrations"),
            "--automigrate=false",
            "--hooksWatch=false",
        ]
        for _ in range(2):
            result = subprocess.run(
                [
                    str(self.pb),
                    "migrate",
                    "up",
                    "--hooksDir",
                    str(self.empty),
                    *self.flags,
                ],
                env=self.env,
                cwd=self.root,
                capture_output=True,
                timeout=30,
            )
            self.assertEqual(result.returncode, 0, "Migração do complemento falhou.")
        self.assertTrue(
            self.legacy() == self.old, "Dados preexistentes mudaram durante a migração."
        )
        self.start()

    def query(self, sql, params=()):
        with closing(
            sqlite3.connect((self.data / "data.db").as_uri() + "?mode=ro", uri=True)
        ) as db:
            return db.execute(sql, params).fetchall()

    def legacy(self):
        # Comparação por digest, sem expor identificadores, campos pessoais ou credenciais.
        return {
            table: hashlib.sha256(
                repr(self.query("SELECT * FROM " + table + " ORDER BY id")).encode()
            ).digest()
            for table in (
                "users",
                "settings",
                "local_ai_agents",
                "billing_templates",
                "ai_settings",
                "clients",
                "xui_clients",
            )
        }

    def start(self):
        self.proc = subprocess.Popen(
            [
                str(self.pb),
                "serve",
                "--http",
                f"127.0.0.1:{self.port}",
                "--hooksDir",
                str(ADDON / "hooks"),
                "--publicDir",
                str(self.empty),
                *self.flags,
            ],
            env=self.env,
            cwd=self.root,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        self.addCleanup(self.stop)
        for _ in range(100):
            self.assertIsNone(self.proc.poll(), "PocketBase não iniciou.")
            try:
                with closing(
                    http.client.HTTPConnection("127.0.0.1", self.port, timeout=1)
                ) as c:
                    c.request("GET", "/api/health")
                    if c.getresponse().status == 200:
                        return
            except OSError:
                pass
            time.sleep(0.05)
        self.fail("PocketBase não respondeu.")

    def stop(self):
        if self.proc.poll() is None:
            self.proc.terminate()
            try:
                self.proc.wait(timeout=8)
            except subprocess.TimeoutExpired:
                self.proc.kill()
                self.proc.wait()

    def test_extension_is_private_and_preserves_legacy(self):
        self.assertEqual(
            self.query("""SELECT type,listRule,viewRule,createRule,updateRule,deleteRule
                            FROM _collections WHERE name LIKE 'gx212_%'"""),
            [("base", None, None, None, None, None)] * 3,
        )
        self.owner(self.company, "primeiro")
        another = self.write(
            "company",
            name="Segunda",
            slug="segunda",
            email="outra@example.invalid",
            plan_id=self.plan,
        )
        self.owner(another, "segundo")
        result = sync.flush(self.db)
        self.assertEqual(
            result["counts"]["synced"], 2, [i["error"] for i in result["items"]]
        )
        self.assertEqual(self.query("SELECT count(*) FROM gx212_holders"), [(2,)])
        self.write("license", id=self.company, op="suspend")
        sync.flush(self.db)
        self.assertEqual(
            self.query("""SELECT c.slug,l.generation,l.suspended FROM gx212_companies c
                        JOIN gx212_licenses l ON l.company=c.id ORDER BY c.slug"""),
            [("primeira", 2, 1), ("segunda", 1, 0)],
        )
        self.write("license", id=self.company, op="renew", days=30)
        self.write("license", id=self.company, op="activate")
        sync.flush(self.db)
        self.assertEqual(
            self.query("""SELECT generation,suspended,trial FROM gx212_licenses
                        WHERE company=(SELECT id FROM gx212_companies WHERE slug='primeira')"""),
            [(4, 0, 0)],
        )
        self.assertTrue(self.legacy() == self.old)
        self.assertEqual(self.query("PRAGMA integrity_check"), [("ok",)])

    def test_lost_confirmation_restart_and_reconciliation(self):
        self.owner(self.company, "primeiro")
        row, lease = sync._claim(self.db)
        payload = sync._payload(row)
        self.assertEqual(sync._send(sync._config()[0], payload), "")
        first = self.query("SELECT id,revision,applied_at FROM gx212_companies")
        # A transação remota foi confirmada. O consumidor local parou antes de gravar a resposta.
        self.stop()
        self.start()
        with closing(auth.dbopen(self.root / "control.sqlite")) as db:
            db.execute("UPDATE pb_outbox SET lease_until=0")
            self.assertEqual(sync.flush(db)["counts"]["synced"], 1)
        sync.reconcile(self.db, self.company)
        self.assertEqual(sync.flush(self.db)["counts"]["synced"], 1)
        self.assertEqual(
            first, self.query("SELECT id,revision,applied_at FROM gx212_companies")
        )
        self.write("license", id=self.company, op="revoke")
        sync.flush(self.db)
        self.assertEqual(sync._send(sync._config()[0], payload), sync.CONFLICT)
        self.assertEqual(self.query("SELECT generation FROM gx212_licenses"), [(2,)])

    def test_portal_registration_and_service_without_portal_secret(self):
        import re

        from control import notify, portal

        self.write("settings", base_domain="example.test", verification_channel="smtp")
        d = dict(
            email="cadastro@example.invalid",
            name="Cadastro local",
            username="titular",
            password=secrets.token_urlsafe(24),
            responsible="Titular",
            slug="ensaio-local",
            plan_id=self.plan,
        )
        messages = []
        with (
            patch.object(notify, "enabled", return_value=True),
            patch.object(notify, "send", side_effect=lambda *a: messages.append(a[-1])),
        ):
            challenge = portal.signup(self.db, self.key, d, "local")
            otp = re.search(r"\b[0-9]{6}\b", messages[0])[0]
            portal.verify(
                self.db,
                self.key,
                dict(challenge=challenge["challenge"], otp=otp),
                "https://example.test",
            )
        row = sync.flush(self.db)["items"][0]
        self.assertEqual(row["state"], "synced")
        self.assertEqual(self.query("SELECT count(*) FROM gx212_companies"), [(1,)])
        with patch.dict(
            os.environ, {"GESTOR_PB_PORT": "", "GESTOR_PB_SYNC_KEY_FILE": ""}
        ):
            self.assertEqual(
                sync.tenant_status(self.db, row["company_id"])["status"], "synced"
            )
        self.assertTrue(self.legacy() == self.old)

    def test_unavailable_then_reconnect(self):
        self.owner(self.company, "primeiro")
        self.stop()
        self.assertEqual(sync.flush(self.db)["counts"]["error"], 1)
        self.start()
        sync.reconcile(self.db, self.company)
        self.assertEqual(sync.flush(self.db)["counts"]["synced"], 1)


if __name__ == "__main__":
    unittest.main()
