"""Verifica a ordem das etapas e a retirada do complemento sem chamar systemd."""

import contextlib, errno, io, os, struct, tempfile, unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
from transition import install as t

REAL_HEALTH = t.backup._health


class Deployment(unittest.TestCase):
    def setUp(self):
        stack = contextlib.ExitStack()
        self.addCleanup(stack.close)
        location = (
            os.environ.get("GESTOR_TEST_ACL_DIR", str(Path.cwd()))
            if self._testMethodName.endswith("_with_acl")
            else None
        )
        self.folder = Path(
            stack.enter_context(tempfile.TemporaryDirectory(dir=location))
        )
        self.root = self.folder / "domain-v1"
        self.root.mkdir()
        self.legacy = self.root / "public"
        self.legacy.mkdir()
        (self.legacy / "index.html").write_text("existing")
        self.db = self.root / "data"
        self.db.mkdir()
        (self.db / "preserve").write_text("unchanged")
        self.events = []
        self.bad = False
        self.backup_ok = True
        self.args = SimpleNamespace(
            confirm_window=True,
            precopy=False,
            backup=self.folder / "copy",
            owner="owner",
            notify_host=[],
            manifest_sha256="a" * 64,
        )

        def system(*a):
            self.events.append(a)
            if a[0] == "show":
                return {
                    "FragmentPath": str(t.SERVICE),
                    "DropInPaths": "",
                    "ActiveState": "inactive",
                }[a[3]]
            if a[0] == "is-enabled":
                return "enabled"
            return ""

        def backup(*a, **options):
            self.assertEqual(t.BASE.exists(), t.prepared())
            self.backup_options = options
            self.events.append(("backup",))
            return dict(
                backup_verified=self.backup_ok,
                reused_files=4,
                isolated_restore_verified=True,
                service_active=True,
                manifest_sha256="c" * 64,
            )

        def probe():
            self.events.append(("probe",))
            if self.bad:
                raise t.Blocked()
            return dict(ok=True)

        stack.enter_context(
            patch.multiple(
                t,
                ROOT=self.root,
                ACCOUNT="gestor-controle",
                BASE=self.root / "gestor-control",
                SERVICE=self.folder / t.UNIT,
                account=lambda: SimpleNamespace(pw_uid=os.getuid(), pw_gid=os.getgid()),
                service_absent=lambda: None,
                ports_free=lambda: None,
                as_service=lambda *a, **kw: None,
                system=system,
                wait_ready=probe,
                runtime=lambda *a, **kw: self.events.append(a),
                provision=lambda *a: self.events.append(("provision",)),
            )
        )
        stack.enter_context(
            patch.multiple(t.backup, backup=backup, _health=lambda p: p == 19201)
        )
        stack.enter_context(patch("sys.stdin.isatty", return_value=True))
        stack.enter_context(contextlib.redirect_stdout(io.StringIO()))
        stack.enter_context(patch("sys.stdout.isatty", return_value=True))

    def perform(self):
        return t.apply(self.args, {}, b"public", b"package")

    def unchanged(self):
        self.assertEqual((self.legacy / "index.html").read_text(), "existing")
        self.assertEqual((self.db / "preserve").read_text(), "unchanged")
        self.assertFalse(t.SERVICE.exists())
        self.assertFalse(t.BASE.exists())

    def test_requires_backup_and_window(self):
        self.args.confirm_window = False
        with self.assertRaises(t.Blocked):
            self.perform()
        self.assertEqual(self.events, [])
        self.args.confirm_window = True
        self.backup_ok = False
        with self.assertRaises(t.Blocked):
            self.perform()
        self.unchanged()

    def test_activation_then_retirement(self):
        self.assertTrue(self.perform()["ok"])
        self.assertEqual(self.events[0], ("backup",))
        self.assertLess(
            self.events.index(("probe",)), self.events.index(("enable", t.UNIT))
        )
        self.assertIn(b"NoNewPrivileges=yes", t.SERVICE.read_bytes())
        t.retire(True)
        self.unchanged()

    def test_failed_health_automatically_retires_only_supplement(self):
        self.bad = True
        with self.assertRaises(t.Blocked):
            self.perform()
        self.assertIn(("disable", "--now", t.UNIT), self.events)
        self.assertNotIn(("enable", t.UNIT), self.events)
        self.assertEqual(len(list(self.root.glob("gestor-control-retirado-*"))), 1)
        self.unchanged()

    def test_existing_install_or_changed_unit_preserved(self):
        self.perform()
        t.SERVICE.write_bytes(b"other")
        with self.assertRaises(t.Blocked):
            self.perform()
        with self.assertRaises(t.Blocked):
            t.retire(True)
        self.assertEqual(t.SERVICE.read_bytes(), b"other")
        self.assertTrue(t.BASE.exists())

    def prepare(self):
        t.profile("prepared")
        t.BASE.mkdir(mode=0o750)
        return t.identity(t.BASE)

    def test_prepared_reuses_path_account_and_restores_inode_with_acl(self):
        previous = self.prepare()
        acl_name = "system.posix_acl_access"
        acl = struct.pack("<I", 2) + b"".join(
            struct.pack("<HHI", tag, perm, uid)
            for tag, perm, uid in [
                (1, 7, 0xFFFFFFFF),
                (2, 1, os.getuid()),
                (4, 0, 0xFFFFFFFF),
                (16, 1, 0xFFFFFFFF),
                (32, 0, 0xFFFFFFFF),
            ]
        )
        for d in (t.ROOT, t.BASE):
            try:
                os.setxattr(d, acl_name, acl)
            except OSError as ex:
                if ex.errno == errno.ENOTSUP:
                    self.skipTest(
                        "Defina GESTOR_TEST_ACL_DIR em sistema de arquivos Linux com ACL POSIX."
                    )
                raise
        self.args.precopy = True
        result = self.perform()
        self.assertEqual(self.backup_options, {"precopy": True})
        self.assertEqual(result["backup_metrics"]["reused_files"], 4)
        self.assertEqual(result["account"], "gestorcontrol")
        self.assertIn(b"User=gestorcontrol", t.SERVICE.read_bytes())
        self.assertIn(b"/saas-control/state", t.SERVICE.read_bytes())
        self.assertFalse((self.root / "gestor-control").exists())
        self.assertEqual(os.getxattr(t.preserved(previous), acl_name), acl)
        self.assertEqual(os.getxattr(t.ROOT, acl_name), acl)
        (t.BASE / "state" / "test").write_text("preserve")
        retired = t.retire(True)
        self.assertTrue(retired["preparation_restored"])
        self.assertEqual(
            (t.ROOT / retired["retired"] / "state" / "test").read_text(), "preserve"
        )
        self.assertEqual(t.identity(t.BASE), previous)
        self.assertEqual(os.getxattr(t.BASE, acl_name), acl)
        self.assertEqual(os.getxattr(t.ROOT, acl_name), acl)
        self.assertFalse(t.reserve().exists())
        self.assertEqual(list(t.BASE.iterdir()), [])

    def test_prepared_failed_health_restores_empty_folder(self):
        previous = self.prepare()
        self.bad = True
        with self.assertRaises(t.Blocked):
            self.perform()
        self.assertEqual(t.identity(t.BASE), previous)
        self.assertFalse(t.reserve().exists())
        self.assertFalse(t.SERVICE.exists())
        self.assertEqual(list(t.BASE.iterdir()), [])
        self.assertEqual((self.db / "preserve").read_text(), "unchanged")

    def test_prepared_refuses_contents_other_profile_or_pending_reservation(self):
        previous = self.prepare()
        sentinel = t.BASE / ".preserve"
        sentinel.write_text("unchanged")
        with self.assertRaises(t.Blocked):
            self.perform()
        self.assertEqual(sentinel.read_text(), "unchanged")
        sentinel.unlink()
        t.profile("original")
        with self.assertRaises(t.Blocked):
            self.perform()
        t.BASE.mkdir()
        t.profile("prepared")
        with self.assertRaises(t.Blocked):
            self.perform()
        (self.root / "gestor-control").rmdir()
        t.reserve().mkdir()
        with self.assertRaises(t.Blocked):
            self.perform()
        self.assertEqual(t.identity(t.BASE), previous)
        self.assertEqual(self.events, [])

    def test_031_reservation_blocks_new_transition_before_backup(self):
        previous = self.prepare()
        old = t.ROOT / ".gestor-preparo-031"
        old.mkdir()
        (old / "saved").write_text("unchanged")
        with self.assertRaisesRegex(t.Blocked, "reserva"):
            self.perform()
        self.assertEqual(self.events, [])
        self.assertEqual(t.identity(t.BASE), previous)
        self.assertEqual((old / "saved").read_text(), "unchanged")

    def test_prepared_rejects_missing_symlink_public_write(self):
        t.profile("prepared")
        with self.assertRaises(t.Blocked):
            self.perform()
        t.BASE.symlink_to(self.db)
        with self.assertRaises(t.Blocked):
            self.perform()
        t.BASE.unlink()
        t.BASE.mkdir()
        t.BASE.chmod(0o777)
        with self.assertRaises(t.Blocked):
            self.perform()
        self.assertEqual(self.events, [])

    def test_change_during_backup_preserved(self):
        previous = self.prepare()

        def changed(*a):
            (t.BASE / "new").write_text("changed")
            return dict(
                backup_verified=True,
                isolated_restore_verified=True,
                service_active=True,
                manifest_sha256="d" * 64,
            )

        with patch.object(t.backup, "backup", changed), self.assertRaises(t.Blocked):
            self.perform()
        self.assertEqual(t.identity(t.BASE), previous)
        self.assertEqual((t.BASE / "new").read_text(), "changed")
        self.assertFalse(t.reserve().exists())
        self.assertFalse(t.SERVICE.exists())

    def test_no_exchange_support_preserves_original_preparation(self):
        previous = self.prepare()
        with (
            patch.object(t, "rename", side_effect=t.Blocked),
            self.assertRaises(t.Blocked),
        ):
            self.perform()
        self.assertEqual(t.identity(t.BASE), previous)
        self.assertFalse(t.reserve().exists())
        self.assertFalse(t.SERVICE.exists())

    def test_reservation_mismatch_blocks_retirement_before_disable(self):
        previous = self.prepare()
        self.perform()
        t.preserved(previous).rename(self.folder / "saved")
        (t.reserve() / t.BASE.name).mkdir()
        with self.assertRaises(t.Blocked):
            t.retire(True)
        self.assertNotIn(("disable", "--now", t.UNIT), self.events)
        self.assertTrue(t.SERVICE.exists())

    def test_effective_access_check_blocks_before_backup(self):
        self.prepare()
        (self.db / "data.db").touch()

        def permission(*args, **kwargs):
            if args[-1] == self.db / "data.db" and "-r" in args:
                raise t.Blocked()

        with patch.object(t, "as_service", permission), self.assertRaises(t.Blocked):
            self.perform()
        self.assertEqual(self.events, [])

    def test_cli_check_reports_prepared_without_creating_files_or_stopping(self):
        import json

        previous = self.prepare()
        out = io.StringIO()
        old_mask = os.umask(0o022)
        self.addCleanup(os.umask, old_mask)
        argv = [
            "install.py",
            "check",
            "--profile",
            "prepared",
            "--precopy",
            "--manifest-sha256",
            "b" * 64,
        ]
        with (
            patch("sys.argv", argv),
            patch.object(t, "verify_tree", return_value={}),
            patch.object(t.os, "geteuid", return_value=0),
            patch.object(t.platform, "machine", return_value="x86_64"),
            patch.object(t.platform, "libc_ver", return_value=("glibc", "2.34")),
            patch.object(t.backup, "preflight", return_value={"service_active": True}),
            contextlib.redirect_stdout(out),
        ):
            t.main()
        report = json.loads(out.getvalue())
        self.assertTrue(report["precopy_requested"])
        self.assertEqual(report["account"], "gestorcontrol")
        self.assertEqual(report["directory"], str(self.root / "saas-control"))
        self.assertEqual(report["operator_package"], "pending")
        self.assertEqual(t.identity(t.BASE), previous)
        self.assertFalse(t.reserve().exists())
        self.assertFalse(t.SERVICE.exists())
        self.assertEqual(self.events, [])

    def initialized(self):
        import sys

        with patch.object(sys, "path", [str(t.SOURCE / "backend"), *sys.path]):
            from control import web, auth, portal

            t.BASE.mkdir(exist_ok=True)
            old = t.BASE / "state"
            old.mkdir()
            db = old / "control.sqlite"
            web.setup(db)
            with contextlib.closing(auth.dbopen(db)) as conn:
                portal.init(conn)
            (old / "data.key").write_bytes(os.urandom(32))
            env = t.BASE / ".venv"
            (env / "bin").mkdir(parents=True)
            (env / "lib").mkdir()
            (env / "pyvenv.cfg").write_text("version = 3.12.3")
            (env / "bin/python3").symlink_to("/usr/bin/python3")
            (env / "bin/python").symlink_to("python3")
            (env / "lib64").symlink_to("lib")
            self.args.preserve_prepared = True
            return db

    def locked(self):
        path = t.BASE / t.LOCK_PATH
        path.parent.mkdir(exist_ok=True)
        pins = t.fixed_packages(
            (t.SOURCE / "tools/transition/preparation.lock").read_bytes()
        )
        text = "\r\n".join(
            k.upper().replace("-", "_") + "==" + v[0]
            for k, v in reversed(list(pins.items()))
        )
        path.write_bytes(("# Referência local\r\n" + text + "\r\n").encode("utf-8-sig"))
        return path

    def test_pins_reserved_with_unchanged_original_and_private_receipt_counts(self):
        self.prepare()
        self.initialized()
        path = self.locked()
        original = path.read_bytes()
        check = t.inspect_preparation(t.BASE)
        self.assertEqual(check["locked_dependencies"], 20)
        self.assertEqual(check["preparation_counts"]["dependency_files"], 1)
        self.assertEqual(path.read_bytes(), original)
        path.write_bytes((t.SOURCE / "tools/transition/preparation.lock").read_bytes())
        self.assertEqual(t.inspect_preparation(t.BASE)["locked_dependencies"], 20)

    def test_pins_refuse_wrong_path_and_unconfirmed_material(self):
        self.prepare()
        self.initialized()
        path = self.locked()
        original = path.read_bytes()
        renamed = path.with_name("outro.txt")
        path.rename(renamed)
        with self.assertRaisesRegex(t.Blocked, "config/outro.txt"):
            t.inspect_preparation(t.BASE)
        renamed.rename(path)
        for bad in [
            b"",
            original + b"uVicOrN==0.52.1",
            original + b"-r arquivo",
            original + b"--index-url local",
            original.replace(b"0.52.1", b"0.52.0"),
            original.replace(b"0.52.1", b"0.52.1 --hash=sha256:" + b"0" * 64),
            original + b"\xff",
            b"#" * 65537,
        ]:
            path.write_bytes(bad)
            with self.assertRaisesRegex(t.Blocked, "config/requirements-locked.txt"):
                t.inspect_preparation(t.BASE)
            self.assertEqual(path.read_bytes(), bad)
        self.assertFalse(self.events)

    def test_unknown_materials_list_all_relative_paths_without_content(self):
        self.prepare()
        self.initialized()
        for name in ["x.txt", "y.txt"]:
            (t.BASE / name).write_text("CONTEUDO_PRIVADO")
        with self.assertRaises(t.Blocked) as caught:
            t.inspect_preparation(t.BASE)
        self.assertIn("x.txt", str(caught.exception))
        self.assertIn("y.txt", str(caught.exception))
        self.assertNotIn("CONTEUDO_PRIVADO", str(caught.exception))

    def test_official_content_requires_matching_relative_path_and_digest(self):
        self.prepare()
        self.initialized()
        p = t.BASE / "origem" / "releases/base-022.sha256"
        p.parent.mkdir(parents=True)
        p.write_bytes((t.SOURCE / "releases/base-022.sha256").read_bytes())
        self.assertEqual(
            t.inspect_preparation(t.BASE)["preparation_counts"]["official"], 1
        )
        wrong = p.parent.parent / p.name
        p.rename(wrong)
        with self.assertRaises(t.Blocked):
            t.inspect_preparation(t.BASE)
        wrong.rename(p)
        p.write_bytes(p.read_bytes() + b"\n")
        with self.assertRaises(t.Blocked):
            t.inspect_preparation(t.BASE)

    def test_report_all_independent_blocks_before_any_backup(self):
        import sqlite3

        self.prepare()
        db = self.initialized()
        with contextlib.closing(sqlite3.connect(db)) as conn:
            conn.execute("INSERT INTO admins VALUES ('admin','owner','x',X'00',0,1)")
            conn.commit()
        lock = self.locked()
        lock.write_bytes(
            lock.read_bytes()
            .replace(b"0.52.1", b"0.52.0")
            .replace(b"13.0.0", b"13.0.1")
            + b"invalid\n"
        )
        for n in range(48):
            (t.BASE / f"divergente-{n}.txt").write_text("oculto")
        self.args.action = "check"
        self.args.profile = "prepared"
        self.args.package = self.args.key_sha256 = self.args.operator_key = None
        self.args.backup = None
        with (
            patch.object(t, "no_prepared_service"),
            patch.object(t, "ports_free", side_effect=t.Blocked("portas ocupadas")),
            patch.object(
                t.backup, "preflight", side_effect=t.backup.TransitionError("SubState")
            ),
            self.assertRaises(t.Blocked) as error,
        ):
            t.precheck(self.args)
        message = str(error.exception)
        for n in range(48):
            self.assertIn(f"divergente-{n}.txt", message)
        for term in (
            "administrador cadastrado",
            "pillow",
            "uvicorn",
            "linha",
            "portas ocupadas",
            "SubState",
        ):
            self.assertIn(term, message)
        self.assertNotIn("oculto", message)
        self.assertFalse(self.events)
        self.assertTrue(db.is_file())
        self.assertFalse(t.reserve().exists())

    def test_prepared_initial_schema_and_venv_real_files_preserved(self):
        old = self.prepare()
        db = self.initialized()
        body = db.read_bytes()
        key = (db.parent / "data.key").read_bytes()
        captured = {}

        def copy(*args, **kwargs):
            captured.update(
                t.backup._copy(t.ROOT, self.folder / "backup", t.backup._tree(t.ROOT))
            )
            return dict(
                backup_verified=True,
                isolated_restore_verified=True,
                service_active=True,
                manifest_sha256="a" * 64,
            )

        with (
            patch.object(t, "no_prepared_service"),
            patch.object(t.backup, "backup", copy),
            patch.object(t.backup, "_manifest", return_value=(captured, None)),
        ):
            report = self.perform()
        self.assertEqual(report["admins"], 0)
        self.assertTrue(report["legacy_key_reserved"] and report["legacy_environment"])
        self.assertEqual((t.preserved(old) / "state/control.sqlite").read_bytes(), body)
        self.assertFalse((t.BASE / "state/data.key").exists())
        t.retire(True)
        self.assertEqual(db.read_bytes(), body)
        self.assertEqual((db.parent / "data.key").read_bytes(), key)
        self.assertTrue((t.BASE / ".venv/bin/python").is_symlink())
        copy = self.folder / "backup" / "saas-control/.venv/bin/python"
        self.assertFalse(copy.is_symlink())
        self.assertEqual(copy.read_text(), "python3")

    def test_prepared_blocks_accounts_settings_unknown_files_and_schema(self):
        import sqlite3

        self.prepare()
        db = self.initialized()
        original = db.read_bytes()
        for sql in [
            "INSERT INTO admins VALUES ('admin', 'owner','x',X'00',0,1)",
            "UPDATE saas_settings SET data='{}'",
            "CREATE TABLE extra(a)",
        ]:
            with contextlib.closing(sqlite3.connect(db)) as conn:
                conn.execute(sql)
                conn.commit()
            with self.assertRaises(t.Blocked):
                t.inspect_preparation(t.BASE)
            db.write_bytes(original)
        private = t.BASE / ".env"
        private.touch()
        with self.assertRaises(t.Blocked):
            t.inspect_preparation(t.BASE)
        self.assertTrue(private.exists())

    def test_prepared_companion_wal_checked_without_opening_original_for_writes(self):
        import sqlite3

        self.prepare()
        db = self.initialized()
        with contextlib.closing(sqlite3.connect(db)) as conn:
            conn.execute("PRAGMA journal_mode=WAL")
            conn.execute("UPDATE saas_settings SET data='{}'")
            conn.commit()
            wal = Path(str(db) + "-wal")
            original = wal.read_bytes()
            with self.assertRaises(t.Blocked):
                t.inspect_preparation(t.BASE)
            self.assertEqual(wal.read_bytes(), original)

    def test_prepared_active_process_and_unit_guard(self):
        self.prepare()
        with (
            patch.object(
                t, "system", return_value="User=gestorcontrol\nWorkingDirectory=/"
            ),
            self.assertRaises(t.Blocked),
        ):
            t.no_prepared_service(41289)
        with (
            patch.object(
                t,
                "system",
                return_value="User=other\nWorkingDirectory=" + str(t.BASE / "backend"),
            ),
            self.assertRaises(t.Blocked),
        ):
            t.no_prepared_service(41289)
        with (
            patch.object(t, "system", return_value="User=other\nWorkingDirectory=/"),
            self.assertRaises(t.Blocked),
        ):
            t.no_prepared_service(os.getuid())

    def test_prepared_refuses_unknown_links_and_unverified_content(self):
        self.prepare()
        self.initialized()
        link = t.BASE / ".venv/bin/python"
        link.unlink()
        link.symlink_to("/other")
        with self.assertRaises(t.backup.TransitionError):
            t.inspect_preparation(t.BASE)
        link.unlink()
        link.symlink_to("python3")
        with (
            patch.object(t, "no_prepared_service"),
            patch.object(t.backup, "_manifest", return_value=({}, None)),
            self.assertRaises(t.Blocked),
        ):
            self.perform()
        self.assertFalse(t.reserve().exists())
        self.assertFalse(t.SERVICE.exists())

    def test_generated_password_requires_private_terminal_before_backup(self):
        self.args.owner = "superadminwebstream"
        with (
            patch("sys.stderr.isatty", return_value=False),
            self.assertRaises(t.Blocked),
        ):
            self.perform()
        self.assertEqual(self.events, [])

    @unittest.skipUnless(
        os.environ.get("GESTOR_TEST_POCKETBASE"), "Use PocketBase do laboratório"
    )
    def test_preserved_preparation_with_real_pocketbase_precopy_and_restore(self):
        from test_transition_backup import Lab

        binary = Path(os.environ["GESTOR_TEST_POCKETBASE"]).resolve(strict=True)
        base = self.folder / "isolated"
        base.mkdir(mode=0o700)
        lab = Lab(base, binary)
        t.backup._health = REAL_HEALTH
        lab.start()
        self.addCleanup(lab.stop)
        t.ROOT = lab.root
        t.profile("prepared")
        db = self.initialized()
        details = t.inspect_preparation(t.BASE)
        target = base / "copy"
        result = t.backup._backup(lab.root, target, lab, precopy=True)
        self.assertTrue(result["isolated_restore_verified"])
        t.matching_backup(target, result, details)
        restored = base / "restored"
        t.backup.restore_copy(target, restored, result["manifest_sha256"])
        folder = restored / "payload/saas-control"
        self.assertEqual(
            (folder / "state/control.sqlite").read_bytes(), db.read_bytes()
        )
        self.assertFalse((folder / ".venv/lib64").is_symlink())
        self.assertEqual((folder / ".venv/lib64").read_text(), "lib")
