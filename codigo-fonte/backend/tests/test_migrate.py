"""Testes locais com estrutura real 0.1.1, chaves efêmeras e registros exclusivos do ensaio."""

import hashlib
import json
import os
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

from control import auth
from control import migrate as m


class Migration(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.path = self.root / "controle.sqlite"
        self.key = os.urandom(32)
        self.secret = os.urandom(20)
        self.key_path = self.root / "chave"
        self.key_path.write_bytes(self.key)
        with closing(sqlite3.connect(self.path)) as db:
            db.execute("PRAGMA foreign_keys=ON")
            db.executescript(Path(__file__).with_name("control_011.sql").read_text())
            self.assertEqual(m.schema_id(m.objects(db)), m.BASE)
            db.executescript("""
                INSERT INTO saas_schema VALUES(1);
                INSERT INTO portal_schema VALUES(1);
                INSERT INTO saas_settings VALUES(1,'{"trial_hours":36,"base_domain":"local.invalid","maintenance":true,"message":"Manutenção","verification_channel":"smtp"}');
                INSERT INTO saas_plans VALUES('p','{"name":"Teste de preservação"}');
                INSERT INTO saas_companies VALUES('c','local',NULL,'p','', '{}',0,1,1,4,1);
                INSERT INTO portal_users VALUES('c','titular','','','smtp','');
                INSERT INTO portal_orders VALUES('o','c','p','Plano',5000,30,4,'','',1,'review',NULL,NULL,'',NULL);
                INSERT INTO portal_checkout_requests VALUES('c','r','o');
                INSERT INTO portal_ai_usage VALUES('c','r','2026-01',1,'local','uncertain',NULL);
                INSERT INTO saas_tickets VALUES('t','c','Ensaio','open',2);
                INSERT INTO saas_messages VALUES(3,'t','c','Conferência',4);
                INSERT INTO saas_events VALUES(8,'c','ensaio','r',5,'local');
                INSERT INTO saas_integrations VALUES('c','local',0,'{}',X'00ff');
            """)
            db.execute(
                "INSERT INTO admins VALUES('a','admin','',?,17,1)",
                (auth.seal(self.key, self.secret, "a"),),
            )
            db.commit()
            self.before = m.objects(db)
            self.rows = m.snapshot(db, m.tables(self.before))

    def sim(self, name="ensaio"):
        return m.migrate(self.path, self.root / name)

    def apply(self, h, name="aplicacao"):
        return m.migrate(
            self.path, self.root / name, apply=True, stopped=True, expected=h
        )

    def test_rehearse_apply_repeat(self):
        original = self.path.read_bytes()
        r = self.sim()
        self.assertEqual(self.path.read_bytes(), original)
        self.assertEqual(r["origem_sha256"], hashlib.sha256(original).hexdigest())
        self.assertEqual(r["tabelas_preservadas"], len(self.rows))
        self.assertEqual(r["linhas_preservadas"], 14)
        self.assertEqual(r["fila_pb_apos_ensaio"], 1)
        self.assertIn("pb_outbox", r["tabelas_adicionais"])
        folder = self.root / "ensaio"
        self.assertEqual(folder.stat().st_mode & 0o777, 0o700)
        self.assertEqual(json.loads((folder / "manifesto.json").read_text()), r)
        for filename, field in (
            ("antes.sqlite", "backup_sha256"),
            ("ensaiado.sqlite", "ensaio_sha256"),
        ):
            p = folder / filename
            self.assertEqual(p.stat().st_mode & 0o777, 0o600)
            self.assertEqual(hashlib.sha256(p.read_bytes()).hexdigest(), r[field])
            with closing(m.readonly(p)) as db:
                self.assertEqual(m.snapshot(db, self.rows), self.rows)
                self.assertEqual(
                    "pb_outbox" in m.objects(db), filename == "ensaiado.sqlite"
                )
        result = self.apply(r["origem_sha256"])
        self.assertEqual(result["status"], "aplicado_e_verificado")
        self.assertEqual(self.key_path.read_bytes(), self.key)
        with closing(sqlite3.connect(self.path)) as db:
            self.assertEqual(m.snapshot(db, self.rows), self.rows)
            self.assertEqual(
                auth.unseal(
                    self.key, db.execute("SELECT seed FROM admins").fetchone()[0], "a"
                ),
                self.secret,
            )
            self.assertEqual(
                db.execute("SELECT revision,state FROM pb_outbox").fetchall(),
                [(1, "pending")],
            )
            db.execute("UPDATE saas_companies SET generation=generation+1")
            self.assertEqual(
                db.execute("SELECT revision FROM pb_outbox").fetchone()[0], 2
            )
            db.rollback()
        r = self.sim("repeticao")
        self.assertEqual(r["tabelas_adicionais"], [])
        self.assertEqual(
            self.apply(r["origem_sha256"], "reaplicar")["status"], "ja_atual_verificado"
        )

    def with_wal(self, recycle=False):
        # Capture o par banco + WAL de uma conexão ociosa. Não reutilize o SHM.
        orphan = self.root / "copia.sqlite"
        with closing(sqlite3.connect(self.path)) as db:
            db.execute("PRAGMA journal_mode=WAL")
            db.execute("PRAGMA wal_autocheckpoint=0")
            if recycle:
                for i in range(4):
                    db.execute(
                        "INSERT INTO admin_events VALUES(?,'a','antigo','ok')", (i,)
                    )
                    db.commit()
                self.assertEqual(
                    db.execute("PRAGMA wal_checkpoint(RESTART)").fetchone()[0], 0
                )
            db.execute("INSERT INTO admin_events VALUES(7,'a','wal','ok')")
            db.commit()
            shutil.copyfile(self.path, orphan)
            shutil.copyfile(m.side(self.path, "-wal"), m.side(orphan, "-wal"))
        self.path = orphan
        return m.side(orphan, "-wal")

    def test_committed_wal_in_backup_and_result(self):
        wal = self.with_wal()
        raw = self.path.read_bytes()
        frames = wal.read_bytes()
        r = self.sim()
        self.assertEqual(raw, self.path.read_bytes())
        self.assertEqual(frames, wal.read_bytes())
        self.assertEqual(r["wal_bytes"], len(frames))
        self.assertEqual(r["origem_sha256"], hashlib.sha256(raw + frames).hexdigest())
        self.assertFalse(m.side(self.path, "-shm").exists())
        self.apply(r["origem_sha256"])
        for file in (self.root / "aplicacao" / "antes.sqlite", self.path):
            with closing(sqlite3.connect(file)) as db:
                self.assertEqual(
                    db.execute("SELECT action FROM admin_events").fetchall(), [("wal",)]
                )
                m.integrity(db)

    def test_recycled_wal(self):
        self.with_wal(recycle=True)
        r = self.sim()
        self.apply(r["origem_sha256"])
        with closing(sqlite3.connect(self.path)) as db:
            self.assertEqual(
                db.execute("SELECT COUNT(*) FROM admin_events").fetchone(), (5,)
            )

    def test_changed_backup_blocks_apply(self):
        h = self.sim()["origem_sha256"]
        original = m.apply_atomic

        def changed(*args):
            (self.root / "aplicacao" / "antes.sqlite").write_bytes(b"")
            return original(*args)

        with (
            patch.object(m, "apply_atomic", changed),
            self.assertRaisesRegex(m.MigrationError, "backup"),
        ):
            self.apply(h)
        self.assertEqual(m.fingerprint(self.path)[0], h)

    def test_corrupt_wal_refused(self):
        wal = self.with_wal()
        data = wal.read_bytes()
        for i, bad in enumerate([data[:-1], data[:-1] + bytes([data[-1] ^ 1])]):
            wal.write_bytes(bad)
            with self.assertRaisesRegex(m.MigrationError, "WAL"):
                self.sim(str(i))
            self.assertEqual(wal.read_bytes(), bad)

    def test_flags_hash_and_change(self):
        h = self.sim()["origem_sha256"]
        for opts in (
            {"apply": True},
            {"apply": True, "expected": h},
            {"stopped": True},
            {"apply": True, "stopped": True, "expected": "0" * 64},
        ):
            with self.assertRaises(m.MigrationError):
                m.migrate(self.path, self.root / "invalido", **opts)
        with self.assertRaises(m.MigrationError):
            self.sim()
        with closing(sqlite3.connect(self.path)) as db:
            db.execute("INSERT INTO admin_events VALUES(9,'a','mudou','ok')")
            db.commit()
        with self.assertRaisesRegex(m.MigrationError, "hash"):
            self.apply(h)

    def test_open_untouched(self):
        h = self.sim()["origem_sha256"]
        with closing(sqlite3.connect(self.path)) as db:
            db.execute("SELECT 1 FROM admins").fetchone()
            with self.assertRaisesRegex(m.MigrationError, "aberto"):
                self.apply(h)
            self.assertEqual(m.objects(db), self.before)

    def test_non_control_and_bad_version(self):
        with closing(sqlite3.connect(self.path)) as db:
            db.execute("UPDATE saas_schema SET version=3")
            db.commit()
            with self.assertRaisesRegex(m.MigrationError, "Versão"):
                self.sim()
            db.execute("CREATE TABLE diferente(id INTEGER)")
            db.commit()
            with self.assertRaisesRegex(m.MigrationError, "Estrutura"):
                self.sim("outra")

    def test_fk_mismatch(self):
        with closing(sqlite3.connect(self.path)) as db:
            db.execute("PRAGMA foreign_keys=OFF")
            db.execute("DELETE FROM saas_plans")
            db.commit()
        with self.assertRaisesRegex(m.MigrationError, "integridade"):
            self.sim()

    def test_rollback_on_row_divergence(self):
        h = self.sim()["origem_sha256"]
        old = m.add_objects

        def break_settings(db, *args):
            old(db, *args)
            db.execute("UPDATE saas_settings SET data='{}'")

        with (
            patch.object(m, "add_objects", break_settings),
            self.assertRaisesRegex(m.MigrationError, "diverge"),
        ):
            self.apply(h)
        folder = self.root / "aplicacao"
        self.assertEqual(
            json.loads((folder / "manifesto.json").read_text())["status"],
            "aplicacao_sem_confirmacao_final",
        )
        for p in (self.path, folder / "antes.sqlite"):
            with closing(sqlite3.connect(p)) as db:
                m.integrity(db)
                self.assertEqual(m.objects(db), self.before)
                self.assertEqual(m.snapshot(db, self.rows), self.rows)

    def test_cli(self):
        cmd = [
            sys.executable,
            "-m",
            "control.migrate",
            "--db",
            str(self.path),
            "--output",
        ]
        run = subprocess.run(
            [*cmd, str(self.root / "cli")], check=False, capture_output=True, text=True
        )
        if os.geteuid() == 0:
            self.assertEqual(run.returncode, 2)
            self.assertIn("sem privilégios", run.stderr)
            return
        self.assertEqual(run.returncode, 0, run.stderr)
        report = json.loads(run.stdout)
        self.assertEqual(report["status"], "ensaio_verificado")
        run = subprocess.run(
            [
                *cmd,
                str(self.root / "cli2"),
                "--apply",
                "--stopped",
                "--expect-sha256",
                report["origem_sha256"],
            ],
            check=False,
            capture_output=True,
            text=True,
        )
        self.assertEqual(run.returncode, 0, run.stderr)
        self.assertEqual(json.loads(run.stdout)["status"], "aplicado_e_verificado")


if __name__ == "__main__":
    unittest.main()
