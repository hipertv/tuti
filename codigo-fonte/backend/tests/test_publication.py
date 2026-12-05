"""Ensaios restritos a uma árvore pública descartável, fora de qualquer implantação."""

import hashlib
import json
import os
import subprocess
import sys
import tempfile
import threading
import unittest
from contextlib import contextmanager
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest.mock import patch

from cryptography.hazmat.primitives import serialization as pem
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from control import publication as pub
from control.upgrade import Updater, UpgradeError, pack


class Quiet(SimpleHTTPRequestHandler):
    def log_message(self, *args):
        pass


@contextmanager
def http(directory):
    with ThreadingHTTPServer(
        ("127.0.0.1", 0), partial(Quiet, directory=str(directory))
    ) as server:
        thread = threading.Thread(
            target=server.serve_forever, kwargs={"poll_interval": 0.01}, daemon=True
        )
        thread.start()
        try:
            yield server.server_port
        finally:
            server.shutdown()
            thread.join()


class Publication(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.base = Path(temp.name)
        self.target = self.base / "domain-v1" / "public"
        (self.target / "assets").mkdir(parents=True)
        self.index = self.target / "index.html"
        self.before = b"<html><body>Anterior</body></html>"
        self.index.write_bytes(self.before)
        self.prior = hashlib.sha256(self.before).hexdigest()
        (self.target / "assets/old.js").write_bytes(b"prior")
        (self.target / "unrelated.txt").write_bytes(b"preserve")
        self.file = self.base / "approval.json"
        env = patch.dict(
            os.environ,
            {
                "GESTOR_PUBLIC_DIR": str(self.target),
                "GESTOR_PUBLIC_APPROVAL": str(self.file),
                "GESTOR_PUBLIC_APPROVAL_KEY_FILE": "",
                "GESTOR_PUBLIC_HEALTH_PORT": "",
                "GESTOR_PUBLIC_HOST": "",
            },
        )
        env.start()
        self.addCleanup(env.stop)
        key = Ed25519PrivateKey.generate()
        self.priv = self.base / "sign.pem"
        self.pub = self.base / "verify.pem"
        self.priv.write_bytes(
            key.private_bytes(
                pem.Encoding.PEM, pem.PrivateFormat.PKCS8, pem.NoEncryption()
            )
        )
        self.pub.write_bytes(
            key.public_key().public_bytes(
                pem.Encoding.PEM, pem.PublicFormat.SubjectPublicKeyInfo
            )
        )
        self.up = Updater(self.base / "worker", self.pub)
        src = self.base / "src"
        src.mkdir()
        (src / "index.html").write_text(
            '<html><head></head><body><script src="app.js"></script></body></html>'
        )
        (src / "app.js").write_text('"use strict";')
        self.new = b'<html><head></head><body><script type="module" src="/assets/new.js"></script></body></html>'
        for folder in ("gestor", "portal"):
            (src / folder / "assets").mkdir(parents=True)
            (src / folder / "index.html").write_bytes(self.new)
            (src / folder / "assets/new.js").write_bytes(b"export const version=1")
        raw = pack(src, self.priv, "0.2.0", "0.0.0", "Ensaio")
        self.h = hashlib.sha256(raw).hexdigest()
        self.up.install(raw, self.h)

    def approve(self):
        pub.approve(self.up, self.h)
        self.assertTrue(pub.preview(self.up)["can_publish"])

    def test_publication_http_and_rollback_preserve_assets(self):
        with http(self.target) as port:
            os.environ.update(
                GESTOR_PUBLIC_HEALTH_PORT=str(port), GESTOR_PUBLIC_HOST="local.invalid"
            )
            self.approve()
            after = pub.publish(self.up, self.h)
            self.assertTrue(after["can_rollback"])
            self.assertEqual(after["rollback_sha256"], self.prior)
            self.assertEqual(self.index.read_bytes(), self.new)
            self.assertEqual((self.target / "assets/old.js").read_bytes(), b"prior")
            self.assertEqual((self.target / "unrelated.txt").read_bytes(), b"preserve")
            snapshot = self.up.root / "public-history" / after["backup"] / "public"
            self.assertEqual((snapshot / "unrelated.txt").read_bytes(), b"preserve")
            with self.assertRaises(UpgradeError):
                pub.rollback(self.up, self.h)
            pub.rollback(self.up, self.prior)
            self.assertEqual(self.index.read_bytes(), self.before)
            self.assertTrue((self.target / "assets/new.js").exists())

    def test_no_approval_wrong_target_and_changed_index(self):
        with self.assertRaises(UpgradeError):
            pub.publish(self.up, self.h)
        self.approve()
        self.index.write_bytes(b"external edit")
        with self.assertRaises(UpgradeError):
            pub.publish(self.up, self.h)
        self.assertEqual(self.index.read_bytes(), b"external edit")
        with patch.dict(os.environ, {"GESTOR_PUBLIC_DIR": str(self.base)}):
            fresh = Updater(self.up.root, self.pub)
            self.assertFalse(pub.status(fresh)["can_publish"])

    def test_frozen_destination_collision_and_symlink(self):
        self.approve()
        os.environ["GESTOR_PUBLIC_DIR"] = str(self.base)
        asset = self.target / "assets/new.js"
        asset.write_bytes(b"different")
        with self.assertRaises(UpgradeError):
            pub.publish(self.up, self.h)
        self.assertEqual(asset.read_bytes(), b"different")
        asset.unlink()
        alias = self.target / "link"
        alias.symlink_to(self.base / "src")
        with self.assertRaises(UpgradeError):
            pub.publish(self.up, self.h)
        alias.unlink()
        pub.publish(self.up, self.h)
        self.assertEqual(self.index.read_bytes(), self.new)

    def test_damaged_backup_refuses_rollback(self):
        self.approve()
        state = pub.publish(self.up, self.h)
        snapshot = self.up.root / "public-history" / state["backup"] / "public"
        (snapshot / "index.html").write_bytes(b"changed")
        with self.assertRaises(UpgradeError):
            pub.rollback(self.up, self.prior)
        self.assertEqual(self.index.read_bytes(), self.new)

    def test_failed_probe_restores_previous_index(self):
        self.approve()
        real = pub._check

        def check(up, t, data, files=None):
            if data == self.new:
                raise OSError("ensaio")
            return real(up, t, data, files)

        with patch.object(pub, "_check", check), self.assertRaises(UpgradeError):
            pub.publish(self.up, self.h)
        self.assertEqual(self.index.read_bytes(), self.before)
        self.assertFalse(pub.status(self.up)["pending"])

    def test_interrupted_change_is_recoverable(self):
        self.approve()
        with (
            patch.object(pub, "_check", side_effect=KeyboardInterrupt),
            self.assertRaises(KeyboardInterrupt),
        ):
            pub.publish(self.up, self.h)
        fresh = Updater(self.up.root, self.pub)
        self.assertTrue(pub.status(fresh)["pending"])
        pub.rollback(fresh, self.prior)
        self.assertEqual(self.index.read_bytes(), self.before)
        self.assertFalse(pub.status(fresh)["pending"])

    def offline(self):
        key = Ed25519PrivateKey.generate()
        self.operator = self.base / "operator.pem"
        self.operator_pub = self.base / "operator-public.pem"
        self.operator.write_bytes(
            key.private_bytes(
                pem.Encoding.PEM, pem.PrivateFormat.PKCS8, pem.NoEncryption()
            )
        )
        self.operator_pub.write_bytes(
            key.public_key().public_bytes(
                pem.Encoding.PEM, pem.PublicFormat.SubjectPublicKeyInfo
            )
        )
        self.operator_pub.chmod(0o440)
        os.environ.update(
            GESTOR_PUBLIC_APPROVAL="",
            GESTOR_PUBLIC_APPROVAL_KEY_FILE=str(self.operator_pub),
        )
        return pub.preview(self.up)["approval_request"]

    def sign(self, request):
        return pub.sign_request(
            request, self.operator, self.h, self.prior, request["target_sha256"]
        )

    def test_offline_cli_publish_reverse_and_new_decision(self):
        request = self.offline()
        self.assertNotIn(str(self.target), json.dumps(request))
        self.assertEqual(
            pub.fingerprint(self.up)["target_sha256"], request["target_sha256"]
        )
        src = self.base / "request.json"
        dst = self.base / "approved.json"
        src.write_text(json.dumps(request))
        subprocess.run(
            [
                sys.executable,
                "-m",
                "control.publication",
                "sign",
                "--request",
                str(src),
                "--key",
                str(self.operator),
                "--sha256",
                self.h,
                "--previous-index",
                self.prior,
                "--target-sha256",
                request["target_sha256"],
                "--confirm-compatibility",
                "--out",
                str(dst),
            ],
            check=True,
            capture_output=True,
        )
        decision = json.loads(dst.read_text())
        result = pub.import_approval(self.up, decision)
        self.assertTrue(result["can_publish"])
        self.assertIsNone(result["approval_request"])
        self.assertEqual(self.index.read_bytes(), self.before)
        self.assertTrue(pub.publish(self.up, self.h)["can_rollback"])
        fresh = Updater(self.up.root, self.pub)
        result = pub.rollback(fresh, self.prior)
        self.assertFalse(result["approved"])
        self.assertNotEqual(
            result["approval_request"]["approval_id"], request["approval_id"]
        )
        with self.assertRaises(UpgradeError):
            pub.import_approval(fresh, decision)
        self.assertTrue(
            pub.import_approval(fresh, self.sign(result["approval_request"]))[
                "can_publish"
            ]
        )

    def test_offline_encrypted_operator_key(self):
        request = self.offline()
        password = os.urandom(24).hex()
        key = pem.load_pem_private_key(self.operator.read_bytes(), password=None)
        self.operator.write_bytes(
            key.private_bytes(
                pem.Encoding.PEM,
                pem.PrivateFormat.PKCS8,
                pem.BestAvailableEncryption(password.encode()),
            )
        )
        src = self.base / "request.json"
        dst = self.base / "approved.json"
        src.write_text(json.dumps(request))
        args = [
            "publication",
            "sign",
            "--request",
            str(src),
            "--key",
            str(self.operator),
            "--encrypted-key",
            "--sha256",
            self.h,
            "--previous-index",
            self.prior,
            "--target-sha256",
            request["target_sha256"],
            "--confirm-compatibility",
            "--out",
            str(dst),
        ]
        with (
            patch.object(sys, "argv", args),
            patch.object(pub.getpass, "getpass", return_value=password),
            patch("builtins.print"),
        ):
            pub.main()
        self.assertTrue(
            pub.import_approval(self.up, json.loads(dst.read_text()))["approved"]
        )

    def test_offline_missing_cycle_blocks_previous_decision(self):
        request = self.offline()
        decision = self.sign(request)
        pub.import_approval(self.up, decision)
        (self.up.root / "public-history" / "state.json").unlink()
        self.assertFalse(pub.status(self.up)["can_publish"])
        with self.assertRaises(UpgradeError):
            pub.import_approval(self.up, decision)
        self.assertEqual(self.index.read_bytes(), self.before)

    def test_offline_wrong_hash_key_or_target_is_refused(self):
        request = self.offline()
        with self.assertRaises(UpgradeError):
            pub.sign_request(
                request, self.operator, "0" * 64, self.prior, request["target_sha256"]
            )
        release_signed = pub.sign_request(
            request, self.priv, self.h, self.prior, request["target_sha256"]
        )
        valid = self.sign(request)
        for document in (
            release_signed,
            dict(valid, extra="unexpected"),
            dict(valid, request=dict(request, target_sha256="0" * 64)),
        ):
            with self.assertRaises(UpgradeError):
                pub.import_approval(self.up, document)
        self.index.write_bytes(b"different")
        with self.assertRaises(UpgradeError):
            pub.import_approval(self.up, valid)
        self.assertFalse(pub.status(self.up)["approved"])

    def test_offline_key_must_be_distinct_pinned_and_exclusive(self):
        request = self.offline()
        pub.import_approval(self.up, self.sign(request))
        self.operator_pub.chmod(0o600)
        with self.assertRaises(UpgradeError):
            pub.publish(self.up, self.h)
        self.operator_pub.write_bytes(self.pub.read_bytes())
        self.operator_pub.chmod(0o440)
        for current in (self.up, Updater(self.up.root, self.pub)):
            self.assertFalse(pub.status(current)["can_publish"])
            self.assertIsNone(pub.status(current)["approval_request"])
        os.environ["GESTOR_PUBLIC_APPROVAL"] = str(self.file)
        both = Updater(self.up.root, self.pub)
        self.assertEqual(pub.status(both)["approval_mode"], "disabled")
        with self.assertRaises(UpgradeError):
            pub.import_approval(both, self.sign(request))

    def test_offline_interruption_checks_approval_again(self):
        request = self.offline()
        document = self.sign(request)
        pub.import_approval(self.up, document)
        with (
            patch.object(pub, "_check", side_effect=KeyboardInterrupt),
            self.assertRaises(KeyboardInterrupt),
        ):
            pub.publish(self.up, self.h)
        signed = next((self.up.root / "public-history").glob("approval-*.json"))
        signed.unlink()
        fresh = Updater(self.up.root, self.pub)
        state = pub.status(fresh)
        self.assertTrue(state["pending"])
        self.assertFalse(state["can_rollback"])
        with self.assertRaises(UpgradeError):
            pub.rollback(fresh, self.prior)
        self.assertEqual(self.index.read_bytes(), self.new)
        self.assertTrue(pub.import_approval(fresh, document)["can_rollback"])
        pub.rollback(fresh, self.prior)
        self.assertEqual(self.index.read_bytes(), self.before)

    def test_offline_failed_probe_consumes_decision(self):
        request = self.offline()
        pub.import_approval(self.up, self.sign(request))
        real = pub._check

        def check(up, t, data, files=None):
            if data == self.new:
                raise OSError()
            real(up, t, data, files)

        with patch.object(pub, "_check", check), self.assertRaises(UpgradeError):
            pub.publish(self.up, self.h)
        self.assertEqual(self.index.read_bytes(), self.before)
        self.assertFalse(pub.status(self.up)["can_publish"])
        with self.assertRaises(UpgradeError):
            pub.import_approval(self.up, self.sign(request))
