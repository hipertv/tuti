"""Ensaios offline em diretórios privados descartáveis. Nenhuma chave real de operação."""

import io
import json
import os
import shutil
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest.mock import patch

from cryptography.hazmat.primitives import serialization as pem
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from control import bundle
from control import resign as r
from control import upgrade as up


class Resign(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)
        self.source = Ed25519PrivateKey.generate()
        self.operator = Ed25519PrivateKey.generate()
        for name, key in (("source", self.source), ("operator", self.operator)):
            up._write(
                self.base / (name + ".pem"),
                key.public_key().public_bytes(
                    pem.Encoding.PEM, pem.PublicFormat.SubjectPublicKeyInfo
                ),
            )
            up._write(
                self.base / (name + ".private"),
                key.private_bytes(
                    pem.Encoding.PEM, pem.PrivateFormat.PKCS8, pem.NoEncryption()
                ),
            )
        self.content = self.base / "web"
        self.content.mkdir()
        (self.content / "index.html").write_text(
            '<html><head></head><body><script src="app.js"></script></body></html>'
        )
        (self.content / "app.js").write_text('"use strict"')
        self.admin = self.pack()
        for name in ("gestor", "portal"):
            folder = self.content / name
            (folder / "assets").mkdir(parents=True)
            (folder / "assets" / "app.js").write_text("export const version=1")
            (folder / "index.html").write_text(
                '<script type="module" src="/assets/app.js"></script>'
            )
        self.package = self.base / "origin.zip"
        self.package.write_bytes(self.pack())
        self.out = self.base / "local.zip"
        self.private = self.base / "operator.private"
        self.public = self.base / "operator.pem"
        self.args = {
            "package": self.package,
            "source_key": self.base / "source.pem",
            "sha256": up._file_hash(self.package),
            "private_key": self.private,
            "operator_key": self.public,
            "out": self.out,
        }

    def pack(self):
        return up.pack(
            self.content,
            self.base / "source.private",
            "0.2.2",
            "0.0.0",
            "Conferência da distribuição",
            [up.INDEX],
        )

    def assert_same_payload(self, src):
        with zipfile.ZipFile(src) as original, zipfile.ZipFile(self.out) as local:
            self.assertEqual(original.namelist(), local.namelist())
            different = [
                n for n in local.namelist() if original.read(n) != local.read(n)
            ]
            self.assertEqual(different, ["manifest.sig"])

    def test_readback_and_install_using_existing_public_key(self):
        result = r.resign(**self.args)
        self.assert_same_payload(self.package)
        self.assertEqual(self.out.stat().st_mode & 0o777, 0o600)
        self.assertEqual(result["source_sha256"], up._file_hash(self.package))
        self.assertEqual(result["sha256"], up._file_hash(self.out))
        self.assertNotEqual(result["sha256"], result["source_sha256"])
        worker = up.Updater(self.base / "worker", self.public)
        with self.assertRaises(up.UpgradeError):
            worker.preview(self.package.read_bytes())
        self.assertEqual(
            worker.preview(self.out.read_bytes())["sha256"], result["sha256"]
        )
        self.assertEqual(
            worker.install(self.out.read_bytes(), result["sha256"])["version"], "0.2.2"
        )

    def test_encrypted_cli(self):
        password = os.urandom(32).hex()
        self.private.write_bytes(
            self.operator.private_bytes(
                pem.Encoding.PEM,
                pem.PrivateFormat.PKCS8,
                pem.BestAvailableEncryption(password.encode()),
            )
        )
        argv = ["resign", "--encrypted-key"]
        for key, val in self.args.items():
            argv.extend(["--" + key.replace("_", "-"), str(val)])
        with (
            patch("sys.argv", argv),
            patch.object(r.getpass, "getpass", return_value=password),
            patch("sys.stdout", new_callable=io.StringIO) as output,
        ):
            r.main()
        self.assertNotIn(password, output.getvalue())
        self.assertEqual(
            json.loads(output.getvalue())["sha256"], up._file_hash(self.out)
        )
        self.assert_same_payload(self.package)

    def test_source_required_before_unlock(self):
        raw = self.package.read_bytes()
        for key, sha, data in (
            (self.public, up._digest(raw), raw),
            (self.args["source_key"], "0" * 64, raw),
            (self.args["source_key"], up._digest(raw[:-1]), raw[:-1]),
        ):
            self.package.write_bytes(data)
            self.private.unlink(missing_ok=True)
            with self.assertRaises(up.UpgradeError):
                r.resign(**dict(self.args, source_key=key, sha256=sha))
            self.assertFalse(self.out.exists())

    def test_refuse_legacy_and_standalone_admin(self):
        manifest, files = up._verify(
            self.package.read_bytes(), self.source.public_key()
        )
        old = up._json(dict(manifest, format=1, product="gestor-web-suite-v1"))
        prior = up._zip(old, self.source.sign(old), files)
        up._verify(prior, self.source.public_key(), historical=True)
        for package in (prior, self.admin):
            self.package.write_bytes(package)
            with self.assertRaises(up.UpgradeError):
                r.resign(**dict(self.args, sha256=up._digest(package)))
            self.assertFalse(self.out.exists())

    def test_private_key_must_match_pin_and_be_private(self):
        for override in (
            {"private_key": self.base / "source.private"},
            {
                "operator_key": self.args["source_key"],
                "private_key": self.base / "source.private",
            },
        ):
            with self.assertRaises(up.UpgradeError):
                r.resign(**(self.args | override))
        self.private.chmod(0o644)
        with self.assertRaises(up.UpgradeError):
            r.resign(**self.args)
        self.assertFalse(self.out.exists())

    def test_no_replacement_even_if_destination_appears_during_save(self):
        original = self.package.read_bytes()
        with self.assertRaises(up.UpgradeError):
            r.resign(**dict(self.args, out=self.package))
        self.assertEqual(self.package.read_bytes(), original)
        link = os.link

        def concurrent(src, dst):
            self.out.write_bytes(b"preserve")
            return link(src, dst)

        with (
            patch.object(r.os, "link", side_effect=concurrent),
            self.assertRaises(FileExistsError),
        ):
            r.resign(**self.args)
        self.assertEqual(self.out.read_bytes(), b"preserve")
        self.assertFalse(list(self.base.glob(".gestor-assinatura-*")))

    def test_readback_failure_has_no_final_output(self):
        verify = up._verify

        def fail_output(data, key):
            if r._fingerprint(key) == r._fingerprint(self.operator.public_key()):
                raise up.UpgradeError("Falha de conferência")
            return verify(data, key)

        with (
            patch.object(up, "_verify", side_effect=fail_output),
            self.assertRaises(up.UpgradeError),
        ):
            r.resign(**self.args)
        self.assertFalse(self.out.exists())
        self.assertFalse(list(self.base.glob(".gestor-assinatura-*")))

    def test_distribution_022_with_ephemeral_operator(self):
        releases = Path(__file__).resolve().parents[2] / "releases"
        package = releases / "GESTOR-XUI-UPGRADE-0.2.2.zip"
        if not package.is_file():
            self.skipTest("Distribuição final 0.2.2 ausente neste checkout.")
        # Exercita compatibilidade do artefato. A confiança de operação requer uma referência independente.
        result = r.resign(
            **dict(
                self.args,
                package=package,
                source_key=releases / "assinatura-022.pem",
                sha256=up._file_hash(package),
            )
        )
        self.assertEqual(result["version"], "0.2.2")
        self.assert_same_payload(package)
        up._verify(self.out.read_bytes(), self.operator.public_key())

    def full(self, version="0.3.0"):
        runtime = Path(__file__).resolve().parents[1] / "control"
        self.package.write_bytes(
            up.pack(
                self.content,
                self.source,
                version,
                "0.0.0",
                "Conferência integral",
                [up.INDEX],
                backend=runtime,
            )
        )
        self.args.update(sha256=up._file_hash(self.package), allow_backend=True)
        return runtime

    def frontend(self):
        front = self.base / "frontend"
        shutil.copytree(
            self.content,
            front / "superadmin",
            ignore=shutil.ignore_patterns("gestor", "portal"),
        )
        for name, target in (
            ("gestor", front / "dist"),
            ("portal", front / "portal" / "dist"),
        ):
            shutil.copytree(self.content / name, target)
        return front

    def test_full_requires_review_and_preserves_runtime_and_web(self):
        runtime = self.full()
        with self.assertRaises(up.UpgradeError):
            r.resign(**dict(self.args, allow_backend=False))
        self.assertFalse(self.out.exists())
        with self.assertRaises(up.UpgradeError):
            r.resign(
                **dict(self.args, encrypted_key=True),
                confirm=lambda _: False,
                prompt=lambda: self.fail("Senha solicitada antes de autorizar"),
            )
        self.assertFalse(self.out.exists())
        result = r.resign(**self.args)
        self.assertEqual(result["runtime_files"], len(up.runtime_files(runtime)))
        self.assert_same_payload(self.package)
        worker = up.Updater(self.base / "worker", self.public, backend=True)
        self.assertEqual(
            worker.preview(self.out.read_bytes())["sha256"], result["sha256"]
        )
        with self.assertRaises(up.UpgradeError):
            worker.preview(self.package.read_bytes())

    def test_full_runtime_difference_rejected_before_private_access(self):
        self.full()
        manifest, contents = up._verify(
            self.package.read_bytes(), self.source.public_key()
        )
        name = next(path for path in contents if path.startswith("runtime/"))
        contents[name] += b"\n"
        raw = up._json(manifest)
        self.package.write_bytes(up._zip(raw, self.source.sign(raw), contents))
        self.args.update(sha256=up._file_hash(self.package))
        self.private.unlink()
        with self.assertRaises(up.UpgradeError):
            r.resign(**self.args)
        self.assertFalse(self.out.exists())

    def test_persistent_encrypted_organization_pair_for_two_versions(self):
        password = os.urandom(24).hex()
        dest = self.base / "organization"
        with (
            patch("sys.argv", ["resign", "--create-key", str(dest)]),
            patch.object(r.getpass, "getpass", return_value=password),
            patch("sys.stdout", new_callable=io.StringIO) as output,
        ):
            r.main()
        self.assertNotIn(password, output.getvalue())
        created = json.loads(output.getvalue())
        key = dest / created["private_file"]
        public = dest / created["public_file"]
        with self.assertRaises(TypeError):
            pem.load_pem_private_key(key.read_bytes(), password=None)
        self.assertIsInstance(
            pem.load_pem_private_key(key.read_bytes(), password=password.encode()),
            Ed25519PrivateKey,
        )
        self.assertEqual(key.stat().st_mode & 0o777, 0o600)
        self.assertEqual(dest.stat().st_mode & 0o777, 0o700)
        with self.assertRaises(up.UpgradeError):
            r.create_key(dest, lambda _: password)
        self.args.update(private_key=key, operator_key=public, encrypted_key=True)
        for version in ("0.3.0", "0.3.1", "0.3.2"):
            self.full(version)
            self.out = self.base / (version + ".zip")
            self.args.update(out=self.out)

            def approve(summary, version=version):
                self.assertEqual(
                    summary["operator_key_spki_sha256"],
                    created["operator_key_spki_sha256"],
                )
                self.assertEqual(summary["version"], version)
                self.assertEqual(summary["runtime_files"], len(up.RUNTIME))
                return True

            result = r.resign(
                **self.args, prompt=lambda: password.encode(), confirm=approve
            )
            self.assert_same_payload(self.package)
            self.assertEqual(result["sha256"], up._file_hash(self.out))

    def test_key_creation_refuses_short_or_mismatched_password(self):
        dest = self.base / "organization"
        for values in ([""], [os.urandom(24).hex(), os.urandom(24).hex()]):
            with self.assertRaises(up.UpgradeError):
                r.create_key(dest, lambda _, values=values: values.pop(0))
            self.assertFalse(dest.exists())

    def test_bundle_legacy_web_and_full_with_encrypted_key(self):
        frontend = self.frontend()
        target = self.base / "packages"
        with patch("sys.stdout", new_callable=io.StringIO):
            bundle.build(frontend, self.private, target)
        old = target / "GESTOR-XUI-UPGRADE-0.2.2.zip"
        manifest, _ = up._verify(old.read_bytes(), self.operator.public_key())
        self.assertEqual(manifest["format"], 2)
        password = os.urandom(24).hex()
        encrypted = self.base / "encrypted.pem"
        up._write(
            encrypted,
            self.operator.private_bytes(
                pem.Encoding.PEM,
                pem.PrivateFormat.PKCS8,
                pem.BestAvailableEncryption(password.encode()),
            ),
        )
        notes = self.base / "notes"
        notes.write_text("Conferência dos módulos Python")
        runtime = Path(__file__).resolve().parents[1] / "control"
        args = [
            "bundle",
            "--frontend",
            str(frontend),
            "--backend",
            str(runtime),
            "--version",
            "0.3.0",
            "--minimum",
            "0.2.2",
            "--notes-file",
            str(notes),
            "--key",
            str(encrypted),
            "--encrypted-key",
            "--operator-key",
            str(self.public),
            "--out",
            str(target),
        ]
        with (
            patch("sys.argv", args),
            patch.object(r.getpass, "getpass", return_value=password),
            patch("sys.stdout", new_callable=io.StringIO) as output,
        ):
            bundle.main()
        full = target / "GESTOR-XUI-UPGRADE-0.3.0.zip"
        self.assertEqual(output.getvalue().split()[0], up._file_hash(full))
        manifest, files = up._verify(full.read_bytes(), self.operator.public_key())
        self.assertEqual((manifest["product"], manifest["format"]), (up.FULL, 3))
        self.assertEqual(
            {n: b for n, b in files.items() if n.startswith("runtime/")},
            up.runtime_files(runtime),
        )
        with self.assertRaises(up.UpgradeError):
            bundle.build(frontend, self.private, target, backend=runtime)
        with self.assertRaises(up.UpgradeError):
            bundle.build(
                frontend,
                self.private,
                target,
                backend=runtime,
                version="0.3.1",
                minimum="0.2.2",
                notes="Revisão",
                operator_key=self.args["source_key"],
            )

    def test_distribution_030_with_ephemeral_operator(self):
        releases = Path(__file__).resolve().parents[2] / "releases"
        package = releases / "GESTOR-XUI-UPGRADE-0.3.0.zip"
        if not package.is_file():
            self.skipTest("Distribuição final 0.3.0 ausente neste checkout.")
        result = r.resign(
            **dict(
                self.args,
                package=package,
                source_key=releases / "assinatura-030.pem",
                sha256=up._file_hash(package),
                allow_backend=True,
            )
        )
        self.assertEqual((result["version"], result["format"]), ("0.3.0", 3))
        self.assert_same_payload(package)
        up._verify(self.out.read_bytes(), self.operator.public_key())

    @unittest.skipUnless(
        os.getenv("GESTOR_TEST_TK") == "1", "Exige sessão gráfica de teste com Tk."
    )
    def test_desktop_signature_on_isolated_display(self):
        import tkinter as tk
        from tkinter import messagebox, simpledialog

        self.full()
        password = os.urandom(24).hex()
        self.private.write_bytes(
            self.operator.private_bytes(
                pem.Encoding.PEM,
                pem.PrivateFormat.PKCS8,
                pem.BestAvailableEncryption(password.encode()),
            )
        )
        root = tk.Tk()
        self.addCleanup(root.destroy)
        r._window(root)
        root.update()
        form = root.children["form"].children
        for field in (
            "package",
            "source_key",
            "sha256",
            "private_key",
            "operator_key",
            "out",
        ):
            form[field].insert(0, str(self.args[field]))
        with (
            patch.object(messagebox, "askyesno", side_effect=[False, True]),
            patch.object(simpledialog, "askstring", return_value=password) as unlock,
            patch.object(messagebox, "showerror") as error,
        ):
            form["sign"].invoke()
            self.assertFalse(self.out.exists())
            self.assertEqual(unlock.call_count, 0)
            self.assertEqual(error.call_count, 1)
            form["sign"].invoke()
            self.assertEqual(unlock.call_count, 1)
            self.assertEqual(error.call_count, 1)
        self.assert_same_payload(self.package)
        self.assertEqual(form["digest"].get(), up._file_hash(self.out))
        form["sha256"].delete(0, "end")
        self.assertEqual(form["digest"].get(), "")
        self.assertTrue(form["copy"].instate(["disabled"]))
