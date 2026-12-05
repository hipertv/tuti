"""Compatibilidade com os ZIPs assinados reais da série 0.1, sem chave privada antiga."""

import hashlib
import io
import json
import os
import sqlite3
import tempfile
import unittest
import zipfile
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

from cryptography.hazmat.primitives import serialization as pem
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from control import upgrade as up


def sha(data):
    return hashlib.sha256(data).hexdigest()


class TrustTransition(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)
        releases = Path(__file__).resolve().parents[2] / "releases"
        old = releases / "anteriores"
        if not old.is_dir():
            old = releases
        self.old = [(old / f"Gestor-Web-0.1.{i}.zip").read_bytes() for i in range(2)]
        self.old_public = old / "homologacao-publica.pem"
        self.map = self.base / "history.json"
        self.map.write_bytes((releases / "confianca-anterior.json").read_bytes())
        self.map.chmod(0o600)
        self.env = patch.dict(os.environ, {up.HISTORY_ENV: str(self.map)})
        self.env.start()
        self.addCleanup(self.env.stop)
        self.private = Ed25519PrivateKey.generate()
        self.public = self.base / "public.pem"
        self.public.write_bytes(
            self.private.public_key().public_bytes(
                pem.Encoding.PEM, pem.PublicFormat.SubjectPublicKeyInfo
            )
        )
        self.root = self.base / "worker"
        self.db = self.base / "control.sqlite"
        with closing(sqlite3.connect(self.db)) as c, c:
            c.execute("CREATE TABLE witness(id INTEGER PRIMARY KEY)")
            c.execute("INSERT INTO witness VALUES(1)")
        self.up = up.Updater(self.root, self.public, db_path=self.db)
        self.new = self._new_package()

    def _new_package(self):
        src = self.base / "web"
        src.mkdir()
        with zipfile.ZipFile(io.BytesIO(self.old[1])) as z:
            for item in z.namelist()[2:]:
                target = src / item.removeprefix("public/")
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(z.read(item))
        priv = self.base / "private.pem"
        up._write(
            priv,
            self.private.private_bytes(
                pem.Encoding.PEM, pem.PrivateFormat.PKCS8, pem.NoEncryption()
            ),
        )
        return up.pack(
            src, priv, "0.2.0", "0.0.0", "Ensaio isolado de transição", [up.INDEX]
        )

    def _existing_catalog(self):
        # Reconstitui o estado confirmado de um catálogo da série anterior.
        # Não disponibiliza rota de instalação administrativa para arquivos antigos.
        previous, active = [self.up._restore_stage(raw, sha(raw)) for raw in self.old]
        with closing(sqlite3.connect(self.up.catalog)) as c, c:
            self.up._migrate(c, [up.INDEX])
            c.execute(
                """UPDATE state SET active=?,previous=?,version='0.1.1',
                         previous_version='0.1.0' WHERE id=1""",
                (active, previous),
            )
        self.up._switch(active)
        self.up._health(active)

    def test_existing_upgrade_backup_rollback_and_external_restore(self):
        self._existing_catalog()
        self.assertEqual(self.up.preview(self.new)["format"], 2)
        state = self.up.install(self.new, sha(self.new))
        self.assertEqual((state["version"], state["previous"]), ("0.2.0", "0.1.1"))
        pre = self.up.snapshots / state["backups"][0]
        mixed = self.up.backup()["backups"][0]
        with closing(sqlite3.connect(self.db)) as c, c:
            c.execute("INSERT INTO witness VALUES(2)")
        self.assertEqual(self.up.rollback()["version"], "0.1.1")
        with closing(sqlite3.connect(self.db)) as c:
            self.assertEqual(c.execute("SELECT COUNT(*) FROM witness").fetchone()[0], 2)
        copy = self.base / "mixed"
        self.assertEqual(self.up.restore_copy(mixed, copy)["version"], "0.2.0")
        self.assertEqual(up.Updater(copy, self.public).rollback()["version"], "0.1.1")
        dest = self.base / "external"
        checksum = sha((pre / "checksums.json").read_bytes())
        argv = [
            "upgrade",
            "restore-external",
            "--key",
            str(self.public),
            "--source",
            str(pre),
            "--sha256",
            checksum,
            "--destination",
            str(dest),
        ]
        with patch("sys.argv", argv), patch("sys.stdout", new_callable=io.StringIO):
            up.main()
        recovered = up.Updater(dest, self.public)
        self.assertEqual(recovered.status()["version"], "0.1.1")
        self.assertEqual(recovered.rollback()["version"], "0.1.0")

    def test_real_old_archives_are_not_installable_even_with_old_signer(self):
        for key in (self.public, self.old_public):
            u = up.Updater(self.root, key)
            for raw in self.old:
                with self.assertRaises(up.UpgradeError):
                    u.preview(raw)
                with self.assertRaises(up.UpgradeError):
                    u.install(raw, sha(raw))
            self.assertFalse(u.current.exists())
            self.assertFalse(u.status()["backups"])

    def test_historical_same_format_key_is_not_an_install_signer(self):
        self.map.write_text(json.dumps({sha(self.new): self.public.read_text()}))
        u = up.Updater(self.root, self.old_public)
        self.assertEqual(u._verify_existing(self.new, sha(self.new))[0]["format"], 2)
        with self.assertRaises(up.UpgradeError):
            u.install(self.new, sha(self.new))

    def test_missing_pin_blocks_history_and_restore(self):
        self._existing_catalog()
        name = self.up.backup()["backups"][0]
        pre = self.up.snapshots / name
        checksum = sha((pre / "checksums.json").read_bytes())
        self.map.write_text(json.dumps({sha(self.old[1]): self.old_public.read_text()}))
        partial = up.Updater(self.root, self.public)
        with self.assertRaises(up.UpgradeError):
            partial.install(self.new, sha(self.new))
        with self.assertRaises(up.UpgradeError):
            partial.rollback()
        with self.assertRaises(up.UpgradeError):
            up._restore(
                pre, checksum, self.base / "rejected", self.private.public_key()
            )
        self.assertFalse((self.base / "rejected").exists())
        del os.environ[up.HISTORY_ENV]
        with self.assertRaises(up.UpgradeError):
            up.Updater(self.root, self.public).preview(self.new)
        fresh = up.Updater(self.base / "empty", self.public)
        self.assertEqual(fresh.install(self.new, sha(self.new))["version"], "0.2.0")

    def test_wrong_public_key_or_changed_archive(self):
        self.map.write_text(json.dumps({sha(self.old[1]): self.public.read_text()}))
        u = up.Updater(self.root, self.public)
        with self.assertRaises(up.UpgradeError):
            u._restore_stage(self.old[1], sha(self.old[1]))
        with self.assertRaises(up.UpgradeError):
            self.up._restore_stage(self.old[1] + b"x", sha(self.old[1]))

    def test_invalid_history_configuration(self):
        contents = self.map.read_text()
        self.map.chmod(0o666)
        with self.assertRaises(up.UpgradeError):
            up.Updater(self.root, self.public)
        self.map.chmod(0o600)
        for text in (
            "[]",
            '{"bad":"key"}',
            contents.strip()[:-1] + "," + contents.strip()[1:],
        ):
            self.map.write_text(text)
            with self.assertRaises(up.UpgradeError):
                up.Updater(self.root, self.public)
        self.map.write_text(contents)
        path = self.root / "history.json"
        path.write_text(contents)
        link = self.base / "link.json"
        link.symlink_to(self.map)
        for value in (str(path), str(link), "history.json"):
            os.environ[up.HISTORY_ENV] = value
            with self.assertRaises(up.UpgradeError):
                up.Updater(self.root, self.public)
