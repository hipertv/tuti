import contextlib, io, os, secrets, subprocess, sys, tempfile, unittest
from pathlib import Path
from unittest.mock import patch
from cryptography.hazmat.primitives import serialization as pem

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE / "transition"))
import assist, make_cat


class Assistant(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.root = Path(t.name)
        (self.root / "releases").mkdir()
        # O formato 3 anterior também conserva bytes e posições de assinatura.
        package = HERE.parent / "releases/GESTOR-XUI-UPGRADE-0.3.0.zip"
        (self.root / "releases" / assist.inst.PACKAGE).write_bytes(package.read_bytes())
        self.target = self.root / "operator"

    def test_encrypted_key_and_exact_resign(self):
        phrase = secrets.token_hex(22).encode()
        pub, package = assist.sign(self.root, self.target, phrase)
        private = self.target / "release-private.pem"
        self.assertEqual(private.stat().st_mode & 0o777, 0o600)
        self.assertEqual(self.target.stat().st_mode & 0o777, 0o700)
        with self.assertRaises(TypeError):
            pem.load_pem_private_key(private.read_bytes(), None)
        key = pem.load_pem_private_key(private.read_bytes(), phrase)
        self.assertEqual(
            key.public_key().public_bytes(
                pem.Encoding.PEM, pem.PublicFormat.SubjectPublicKeyInfo
            ),
            pub.read_bytes(),
        )
        saved = package.read_bytes()
        self.assertEqual(assist.sign(self.root, self.target, phrase), (pub, package))
        self.assertEqual(saved, package.read_bytes())
        with self.assertRaises(assist.inst.Blocked):
            assist.sign(self.root, self.target, secrets.token_hex(20).encode())
        self.assertEqual(saved, package.read_bytes())

    def test_031_approval_blocks_new_local_key_but_allows_external_approval(self):
        previous = self.root / "assinatura-031"
        previous.mkdir()
        sentinel = previous / "release-public.pem"
        sentinel.write_bytes(b"unchanged")
        with self.assertRaisesRegex(assist.inst.Blocked, "0.3.1"):
            assist.approvals(self.root, self.root)
        target = self.root / "assinatura-032"
        self.assertEqual(list(target.iterdir()), [])
        # Assinatura temporária de teste. A aprovação externa é aceita só depois
        # da comparação da pública, do manifesto e de todos os bytes do pacote.
        public, package = assist.sign(self.root, target, secrets.token_hex(22).encode())
        (target / "release-private.pem").unlink()
        with contextlib.redirect_stdout(io.StringIO()):
            args = assist.approvals(self.root, self.root)
        self.assertIn(str(public), args)
        self.assertIn(str(package), args)
        self.assertEqual(sentinel.read_bytes(), b"unchanged")

    def exercise(self, answers, fail=False):
        calls = []

        def record(folder, manifest, op, *args):
            calls.append((op, args))
            if fail:
                raise assist.inst.Blocked("SubState")

        with (
            patch.object(assist.inst, "verify_tree"),
            patch.object(assist, "invoke", side_effect=record),
            patch.object(assist, "approvals", return_value=["--package", "approved"]),
            patch("builtins.input", side_effect=answers),
            contextlib.redirect_stdout(io.StringIO()),
        ):
            if fail:
                with self.assertRaisesRegex(assist.inst.Blocked, "SubState"):
                    assist.run(self.root, "hash", self.target)
            else:
                assist.run(self.root, "hash", self.target)
        return calls

    def test_no_apply_without_two_checks_and_explicit_window(self):
        self.assertEqual(len(self.exercise([], True)), 1)
        self.assertEqual(len(self.exercise([""])), 1)
        self.assertEqual(
            [op for op, _ in self.exercise(["PREPARAR", ""])], ["check", "check"]
        )
        calls = self.exercise(["PREPARAR", "INSTALAR"])
        self.assertEqual([op for op, _ in calls], ["check", "check", "apply", "status"])
        args = calls[2][1]
        for option in (
            "superadminwebstream",
            "--precopy",
            "--preserve-prepared",
            "--confirm-window",
        ):
            self.assertIn(option, args)

    def test_cat_shell_and_zip_pin(self):
        package = HERE.parent / "releases/GESTOR-XUI-TRANSICAO-0.3.0.zip"
        cat = make_cat.render(package)
        self.assertIn(assist.inst.sha(package.read_bytes()), cat)
        subprocess.run(["/bin/bash", "-n"], input=cat.encode(), check=True)
        compile("\n".join(cat.splitlines()[1:-2]), "cat", "exec")

    def test_check_only_command_has_no_path_to_apply(self):
        package = HERE.parent / "releases/GESTOR-XUI-TRANSICAO-0.3.0.zip"
        cat = make_cat.render(package, check_only=True)
        self.assertIn('manifest,"--check-only"]', cat)
        self.assertNotIn("--check-only", make_cat.render(package))
        subprocess.run(["/bin/bash", "-n"], input=cat.encode(), check=True)
        with (
            patch.object(assist.inst, "verify_tree"),
            patch.object(assist, "invoke") as invoke,
            patch.object(assist, "approvals", side_effect=AssertionError),
            patch("builtins.input", side_effect=AssertionError),
        ):
            assist.run(self.root, "a" * 64, self.target, check_only=True)
        invoke.assert_called_once_with(
            self.root, "a" * 64, "check", "--precopy", "--preserve-prepared"
        )

    def test_blocked_check_saves_all_findings_privately(self):
        import json

        folder = self.root / "Transicao"
        folder.mkdir()
        answer = subprocess.CompletedProcess([], 1, b"", b"bloqueio 1\nbloqueio 2\n")
        with (
            patch.object(assist.subprocess, "run", return_value=answer),
            contextlib.redirect_stderr(io.StringIO()),
            self.assertRaises(assist.inst.Blocked),
        ):
            assist.invoke(folder, "a" * 64, "check")
        (path,) = self.root.glob("bloqueios-*.json")
        self.assertEqual(path.stat().st_mode & 0o777, 0o600)
        self.assertEqual(
            json.loads(path.read_text())["diagnostics"], ["bloqueio 1", "bloqueio 2"]
        )

    def test_preflight_receipt_records_only_typed_summary(self):
        import json

        folder = self.root / "Transicao"
        folder.mkdir()
        summary = dict(
            systemctl_fields=17,
            empty_confirmed_by_dbus=list(assist.inst.backup.OPTIONAL_COMMANDS),
            operator_package="pending",
            profile="prepared",
            unrelated="ignore",
        )
        answer = subprocess.CompletedProcess([], 0, json.dumps(summary).encode())
        version = "systemd 255 (255.4-1ubuntu8.19)"
        with (
            patch.object(assist.subprocess, "run", return_value=answer),
            patch.object(assist.inst, "command", return_value=version.encode()),
            contextlib.redirect_stdout(io.StringIO()),
        ):
            assist.invoke(folder, "a" * 64, "check")
        f = self.root / "conferencia-pending.json"
        got = json.loads(f.read_bytes())
        self.assertEqual(f.stat().st_mode & 0o777, 0o600)
        self.assertEqual(got["systemd"], version)
        self.assertEqual(got["systemctl_fields"], 17)
        self.assertEqual(len(got["empty_confirmed_by_dbus"]), 5)
        self.assertNotIn("unrelated", got)

    def test_cat_extracts_only_verified_bytes_in_private_sandbox(self):
        # Exerce o comando Bash em diretório temporário, sem sudo ou gerenciador.
        # Troca apenas os caminhos do laboratório, titular e destino final pelo verificador.
        import shutil

        package = HERE.parent / "releases/GESTOR-XUI-TRANSICAO-0.3.0.zip"
        staged = self.root / "GESTOR-XUI-TRANSICAO-0.3.2.zip"
        shutil.copyfile(package, staged)
        args = (
            make_cat.render(package)
            .replace("sudo /usr/bin/python3.12", sys.executable)
            .replace("/usr/bin/python3.12", sys.executable)
        )
        args = args.replace(
            "os.geteuid()==0", "os.geteuid()==" + str(os.geteuid())
        ).replace("st.st_uid==0", "st.st_uid==" + str(os.geteuid()))
        (self.root / "var").mkdir()
        args = args.replace("/var", str(self.root / "var")).replace(
            'tools/transition/assist.py"),', 'tools/transition/install.py"),"verify",'
        )
        r = subprocess.run(
            ["/bin/bash"], cwd=self.root, input=args.encode(), capture_output=True
        )
        self.assertEqual(r.returncode, 0)
        self.assertIn(b'"verified": true', r.stdout)
        staged.write_bytes(b"no")
        r = subprocess.run(
            ["/bin/bash"], cwd=self.root, input=args.encode(), capture_output=True
        )
        self.assertNotEqual(r.returncode, 0)
        self.assertIn(b"SHA-256", r.stderr)
