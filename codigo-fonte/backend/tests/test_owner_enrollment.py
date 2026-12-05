"""Primeira conta em pseudoterminal privado. Nenhuma transcrição em logs ou arquivos."""

import base64
from contextlib import closing
import os
from pathlib import Path
import pty
import re
import select
import signal
import sqlite3
import subprocess
import sys
import tempfile
import termios
import time
import unittest

from control import auth


@unittest.skipIf(os.geteuid() == 0, "O cadastro exige conta local sem privilégios.")
class Enrollment(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.db = Path(tmp.name) / "control.sqlite"
        self.key = Path(tmp.name) / "data.key"
        self.args = [
            sys.executable,
            "-B",
            "-m",
            "control",
            "init",
            "--db",
            self.db,
            "--key",
            self.key,
            "--owner",
            "superadminwebstream",
            "--generate-password",
        ]
        self.master, self.slave = pty.openpty()
        self.addCleanup(os.close, self.master)
        self.addCleanup(os.close, self.slave)
        self.flags = termios.tcgetattr(self.slave)[3]
        self.record = bytearray()
        self.folder = Path(__file__).resolve().parents[1]

    def launch(self, **options):
        streams = dict(stdin=self.slave, stdout=self.slave, stderr=self.slave)
        proc = subprocess.Popen(
            self.args, cwd=self.folder, start_new_session=True, **(streams | options)
        )
        self.addCleanup(self.finish, proc)
        self.child = proc

    @staticmethod
    def finish(proc):
        if proc.poll() is None:
            proc.kill()
            proc.wait(timeout=10)

    def until(self, marker):
        deadline = time.monotonic() + 20
        while marker not in self.record:
            timeout = max(0, deadline - time.monotonic())
            if not select.select([self.master], [], [], timeout)[0]:
                self.fail("Etapa de cadastro não confirmada.")
            self.record.extend(os.read(self.master, 2048))
            self.assertTrue(len(self.record) < 16384)

    def prompt(self, attempt):
        self.until(f"({attempt}/3, entrada oculta) > ".encode())
        self.assertFalse(
            termios.tcgetattr(self.slave)[3] & (termios.ECHO | termios.ECHONL)
        )

    def send(self, value):
        body = (value + "\n").encode()
        self.assertEqual(os.write(self.master, body), len(body))

    def ended(self, success):
        self.assertEqual(self.child.wait(timeout=15) == 0, success)
        while select.select([self.master], [], [], 0)[0]:
            self.record.extend(os.read(self.master, 2048))
        self.assertEqual(termios.tcgetattr(self.slave)[3], self.flags)

    def test_terminal_enrollment_third_attempt_and_no_replacement(self):
        self.launch()
        self.prompt(1)
        self.assertTrue(b"superadminwebstream" in self.record)
        raw = re.search(rb"\nSenha +([A-Za-z0-9_-]{43})\r?\n", self.record)[1]
        seed = re.search(rb"\nChave +([A-Z2-7]{32})\r?\n", self.record)[1]
        self.assertTrue(
            all(re.search(g, raw) for g in (b"[A-Z]", b"[a-z]", b"[0-9]", b"[-_]"))
        )
        self.send("entrada-invalida")
        self.prompt(2)
        self.send("curto")
        self.prompt(3)
        step = auth.now() // 30
        otp = auth.totp(base64.b32decode(seed), step)
        self.send(otp)
        self.ended(True)
        self.assertEqual(self.record.count(raw), 1)
        self.assertEqual(self.record.count(seed), 1)
        self.assertTrue(b"entrada-invalida" not in self.record)
        self.assertFalse(re.search(rb"> " + otp.encode() + rb"\r?\n", self.record))
        self.assertTrue(b"\x1b[?1049l" in self.record)
        with closing(auth.dbopen(self.db)) as db:
            row = db.execute("SELECT * FROM admins").fetchone()
            self.assertEqual(
                (row["name"], row["role"]), ("superadminwebstream", "owner")
            )
            self.assertTrue(auth.matches(raw.decode(), row["pw"]))
            self.assertEqual(row["last_step"], step)
            self.assertTrue(
                auth.unseal(self.key.read_bytes(), row["seed"], "admin:" + row["name"])
                == base64.b32decode(seed)
            )
        data = self.db.read_bytes()
        self.assertTrue(raw not in data and seed not in data)
        key = self.key.read_bytes()
        self.launch()
        self.ended(False)
        self.assertEqual(self.record.count(raw), 1)
        self.assertTrue(self.key.read_bytes() == key and self.db.read_bytes() == data)

    def test_rejects_mixed_and_redirected_streams_before_writing(self):
        for key in ("stdin", "stdout", "stderr"):
            self.launch(**{key: subprocess.DEVNULL})
            self.ended(False)
            self.assertFalse(self.db.exists() or self.key.exists())
            self.assertFalse(b"\nSenha " in self.record or b"\nChave " in self.record)

    def test_three_failures_create_no_owner(self):
        self.launch()
        for n in (1, 2, 3):
            self.prompt(n)
            self.send("invalido")
        self.ended(False)
        with closing(sqlite3.connect(self.db)) as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM admins").fetchone()[0], 0)

    def test_interrupt_restores_echo_without_creating_account(self):
        self.launch()
        self.prompt(1)
        self.child.send_signal(signal.SIGTERM)
        self.ended(False)
        with closing(sqlite3.connect(self.db)) as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM admins").fetchone()[0], 0)
