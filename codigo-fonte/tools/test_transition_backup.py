"""Somente árvore efêmera e processo PocketBase local. Nenhum acesso ao systemd real."""

import base64
import contextlib
import errno
import json
import os
import socket
import sqlite3
import statistics
import struct
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

if __package__:
    from . import transition_backup as t
else:
    import transition_backup as t


class Lab:
    hold = staticmethod(contextlib.nullcontext)

    def __init__(self, base, binary):
        self.root = base / "domain-v1"
        self.cwd = base
        self.binary = binary
        self.fragment = base / t.UNIT
        self.fragment.write_text("Metadados locais do ensaio de ciclo de vida.")
        for name in (*t.PATHS, "migrations"):
            (self.root / name).mkdir(parents=True)
        (self.root / "public/index.html").write_text("<html></html>")
        (self.root / "hooks/README").write_text("Sem hooks executáveis.")
        (self.root / "local-extra").write_bytes(os.urandom(64))
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            self.port = sock.getsockname()[1]
        self.argv = [
            str(binary),
            "serve",
            "--http",
            f"127.0.0.1:{self.port}",
            "--dir=domain-v1/data",
            "--hooksDir",
            str(self.root / "hooks"),
            "--publicDir=./domain-v1/public",
            "--migrationsDir",
            "domain-v1/migrations",
            "--hooksWatch=false",
            "--dev=false",
        ]
        self.calls = []
        self.proc = None
        self.override = {}

    def start(self):
        self.calls.append("start")
        self.proc = subprocess.Popen(
            self.argv,
            cwd=self.cwd,
            env={"HOME": str(self.cwd), "PATH": "/usr/bin:/bin"},
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        for _ in range(120):
            if self.proc.poll() is not None:
                break
            if t._health(self.port):
                return
            time.sleep(0.05)
        raise AssertionError("O processo descartável não confirmou saúde.")

    def stop(self):
        self.calls.append("stop")
        if self.proc and self.proc.poll() is None:
            self.proc.terminate()
            try:
                self.proc.wait(timeout=8)
            except subprocess.TimeoutExpired:
                self.proc.kill()
                self.proc.wait()
                raise

    def show(self):
        active = self.proc is not None and self.proc.poll() is None
        row = dict.fromkeys(t.FIELDS, "")
        row.update(
            Id=t.UNIT,
            LoadState="loaded",
            ActiveState="active" if active else "inactive",
            SubState="running" if active else "dead",
            MainPID=str(self.proc.pid if active else 0),
            WorkingDirectory=str(self.cwd),
            FragmentPath=str(self.fragment),
            NeedDaemonReload="no",
            RefuseManualStart="no",
            RefuseManualStop="no",
            ExecStart="{ path="
            + str(self.binary)
            + " ; argv[]="
            + " ".join(self.argv)
            + " ; ignore_errors=no ; pid=0 ; }",
        )
        return row | self.override


class LocalOnly(unittest.TestCase):
    def test_other_root_never_requests_service_metadata(self):
        with (
            tempfile.TemporaryDirectory() as tmp,
            patch.object(t._System, "show") as show,
        ):
            with self.assertRaises(t.TransitionError):
                t.preflight(Path(tmp))
            show.assert_not_called()

    def test_unit_commands_are_fixed_and_output_is_not_echoed(self):
        rows = "".join(f"{k}=\n" for k in t.FIELDS)
        result = subprocess.CompletedProcess([], 0, stdout=rows.encode())
        with patch.object(t.subprocess, "run", return_value=result) as call:
            unit = t._System()
            self.assertEqual(set(unit.show()), set(t.FIELDS))
            unit.stop()
            unit.start()
        self.assertEqual(
            [c.args[0][4] for c in call.call_args_list], ["show", "stop", "start"]
        )
        self.assertTrue(all(c.args[0][-1] == t.UNIT for c in call.call_args_list))

    def test_cli_stop_requires_confirmation(self):
        with (
            patch(
                "sys.argv", ["transition_backup", "backup", "--destination", "/unused"]
            ),
            patch.object(t, "backup") as backup,
            patch("sys.stderr"),
        ):
            with self.assertRaises(SystemExit):
                t.main()
            backup.assert_not_called()

    def test_cli_precopy_requires_confirmation_and_passes_option(self):
        argv = ["transition_backup", "backup", "--destination", "/unused", "--precopy"]
        with (
            patch.object(t, "backup", return_value={}) as run,
            patch("sys.stderr"),
            patch("sys.stdout"),
        ):
            with patch("sys.argv", argv), self.assertRaises(SystemExit):
                t.main()
            run.assert_not_called()
            with patch("sys.argv", argv + ["--confirm-stop"]):
                t.main()
            run.assert_called_once_with(t.ROOT, Path("/unused"), precopy=True)

    def test_unhandled_attributes_and_default_acl_block(self):
        with tempfile.TemporaryDirectory() as tmp:
            for name in ("user.other", "system.posix_acl_default"):
                with (
                    patch.object(t.os, "listxattr", return_value=[name]),
                    self.assertRaises(t.TransitionError),
                ):
                    t._tree(Path(tmp))


@unittest.skipUnless(
    os.environ.get("GESTOR_TEST_POCKETBASE"),
    "Defina GESTOR_TEST_POCKETBASE para o binário oficial 0.40.6.",
)
class RealPocketBase(unittest.TestCase):
    def setUp(self):
        binary = Path(os.environ["GESTOR_TEST_POCKETBASE"]).resolve(strict=True)
        self.assertEqual(t._digest(binary), t.PB_SHA256)
        self.assertNotEqual(
            os.geteuid(), 0, "Execute o laboratório em conta sem privilégios."
        )
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.base = Path(temp.name).resolve()
        self.lab = Lab(self.base, binary)
        self.root = self.lab.root
        self.target = self.base / "backup"
        self.addCleanup(self.lab.stop)
        self.lab.start()
        self.lab.calls.clear()

    def backup(self, *, precopy=False):
        with patch.object(t, "_System", return_value=self.lab):
            return t.backup(self.root, self.target, precopy=precopy)

    @contextlib.contextmanager
    def ubuntu_shape(
        self, *, omitted=t.OPTIONAL_COMMANDS, extra="", altered=None, bus=None
    ):
        """Forma relatada no Ubuntu. Caminhos, PID e argumentos pertencem ao laboratório."""
        direct = self.lab.show
        system = t._System()
        reads = []

        def raw(*args):
            return (
                "".join(
                    f"{k}={v}\n"
                    for k, v in (direct() | (altered or {})).items()
                    if k not in omitted
                )
                + extra
            )

        def reply(args, **kwargs):
            field = args[-1]
            reads.append(field)
            self.assertEqual(args[0], "/usr/bin/busctl")
            self.assertEqual(
                args[-5:-2], ["get-property", "org.freedesktop.systemd1", t.UNIT_OBJECT]
            )
            self.assertEqual(
                args[-2], t.SYSTEMD + (".Unit" if field == "Id" else ".Service")
            )
            self.assertEqual(kwargs["stdin"], subprocess.DEVNULL)
            self.assertTrue(kwargs["capture_output"])
            if bus and field in bus:
                value = bus[field]
                if isinstance(value, BaseException):
                    raise value
                if isinstance(value, subprocess.CompletedProcess):
                    return value
            else:
                value = (
                    f's "{t.UNIT}"\n'.encode()
                    if field == "Id"
                    else b"a(sasbttttuii) 0\n"
                )
            return subprocess.CompletedProcess(args, 0, value, b"")

        def show():
            result = system.show()
            self.lab.confirmed = system.confirmed
            return result

        # Só o adaptador de metadados e as leituras systemctl/busctl são substituídos.
        # A saúde e o processo continuam sendo do PocketBase local.
        original_run = t.subprocess.run

        def dispatch(args, **kwargs):
            if args[0] == "/usr/bin/busctl":
                return reply(args, **kwargs)
            return original_run(args, **kwargs)

        with (
            patch.object(system, "_run", side_effect=raw),
            patch.object(self.lab, "show", side_effect=show),
            patch.object(t.subprocess, "run", side_effect=dispatch),
        ):
            yield reads

    def test_systemd_255_17_fields_confirmed_only_by_typed_dbus_and_backup(self):
        with self.ubuntu_shape() as reads:
            before = t._preflight(self.root, self.lab)
            self.assertEqual(before["systemctl_fields"], 17)
            self.assertEqual(
                before["empty_confirmed_by_dbus"], list(t.OPTIONAL_COMMANDS)
            )
            self.assertEqual(reads, ["Id", *t.OPTIONAL_COMMANDS])
            self.assertFalse(self.lab.calls)
            reads.clear()
            report = self.backup(precopy=True)
            self.assertTrue(report["isolated_restore_verified"])
            self.assertEqual(self.lab.calls, ["stop", "start"])
            self.assertGreaterEqual(reads.count("ExecStop"), 6)

    def test_full_and_partial_output_use_only_required_confirmations(self):
        for omitted in ((), ("ExecCondition",), ("ExecStartPost", "ExecStop")):
            with self.ubuntu_shape(omitted=omitted) as reads:
                result = t._preflight(self.root, self.lab)
                self.assertEqual(result["systemctl_fields"], 22 - len(omitted))
                self.assertEqual(reads, ["Id", *omitted] if omitted else [])
        self.assertFalse(self.lab.calls)

    def test_collect_independent_systemd_errors(self):
        with (
            self.ubuntu_shape(omitted=["MainPID", "ActiveState"]),
            self.assertRaises(t.TransitionError) as error,
        ):
            self.backup()
        for name in ("MainPID", "ActiveState"):
            self.assertIn(name, str(error.exception))
        with (
            self.ubuntu_shape(bus={"ExecStop": b"as 0", "ExecCondition": b"as 0"}),
            self.assertRaises(t.TransitionError) as error,
        ):
            self.backup()
        for name in ("ExecStop", "ExecCondition"):
            self.assertIn(name, str(error.exception))
        self.assertFalse(self.lab.calls)

    def test_each_required_property_missing_blocks_with_name(self):
        for field in set(t.FIELDS) - set(t.OPTIONAL_COMMANDS):
            with (
                self.subTest(field=field),
                self.ubuntu_shape(omitted=[*t.OPTIONAL_COMMANDS, field]) as reads,
                self.assertRaisesRegex(t.TransitionError, field),
            ):
                try:
                    self.backup()
                finally:
                    self.assertFalse(reads)
        self.assertFalse(self.lab.calls)

    def test_typed_lists_never_accept_ambiguous_or_nonempty_values(self):
        for field in t.OPTIONAL_COMMANDS:
            for response in (
                b"",
                b"as 0\n",
                b"a(sasbttttuii) 1 sensitive\n",
                b"a(sasbttttuii) 0\nextra\n",
                OSError("sensitive"),
                subprocess.TimeoutExpired("sensitive", 8),
                subprocess.CompletedProcess([], 1, b"a(sasbttttuii) 0\n", b"sensitive"),
                subprocess.CompletedProcess(
                    [], 0, b"a(sasbttttuii) 0\n", b"warning sensitive"
                ),
            ):
                with (
                    self.subTest(field=field),
                    self.ubuntu_shape(bus={field: response}),
                    self.assertRaisesRegex(t.TransitionError, field) as error,
                ):
                    self.backup()
                self.assertNotIn("sensitive", str(error.exception))
        self.assertFalse(self.lab.calls)
        self.assertFalse(self.target.exists())

    def test_wrong_bus_unit_duplicate_and_present_actions_block_before_stop(self):
        with (
            self.ubuntu_shape(bus={"Id": b's "another.service"\n'}),
            self.assertRaisesRegex(t.TransitionError, "Id"),
        ):
            self.backup()
        with (
            self.ubuntu_shape(extra="NeedDaemonReload=no\n"),
            self.assertRaisesRegex(t.TransitionError, "NeedDaemonReload"),
        ):
            self.backup()
        for field in t.BLOCKING:
            with (
                self.ubuntu_shape(omitted=(), altered={field: "sensitive"}),
                self.assertRaisesRegex(t.TransitionError, field) as error,
            ):
                self.backup()
            self.assertNotIn("sensitive", str(error.exception))
        self.assertFalse(self.lab.calls)

    def test_unavailable_reference_blocks_stop_and_start(self):
        with (
            patch.object(self.lab, "hold", t._System.hold),
            patch.object(t.ctypes, "CDLL", side_effect=OSError("private")),
            self.assertRaisesRegex(t.TransitionError, "RefUnit"),
        ):
            self.backup()
        self.assertFalse(self.lab.calls)
        self.assertTrue(t._health(self.lab.port))

    def test_no_restart_when_stop_rejected_and_process_still_active(self):
        with (
            patch.object(self.lab, "stop", side_effect=TimeoutError()),
            self.assertRaises(t.TransitionError),
        ):
            self.backup()
        self.assertFalse(self.lab.calls)
        self.assertTrue(t._health(self.lab.port))

    def test_changed_lifecycle_after_stop_blocks_unsafe_start(self):
        stop = self.lab.stop

        def changed():
            stop()
            self.lab.override["ExecStartPre"] = "sensitive"

        with (
            patch.object(self.lab, "stop", side_effect=changed),
            self.assertRaisesRegex(t.TransitionError, "URGENTE.*ExecStartPre") as error,
        ):
            self.backup()
        self.assertNotIn("sensitive", str(error.exception))
        self.assertEqual(self.lab.calls, ["stop"])
        self.assertFalse((self.target / "manifest.json").exists())

    def test_failed_final_metadata_check_never_stops_or_starts(self):
        direct = self.lab.show
        failed = False

        @contextlib.contextmanager
        def hold():
            nonlocal failed
            failed = True
            yield

        def show():
            return direct() | ({"NeedDaemonReload": "yes"} if failed else {})

        with (
            patch.object(self.lab, "hold", hold),
            patch.object(self.lab, "show", side_effect=show),
            self.assertRaisesRegex(t.TransitionError, "NeedDaemonReload"),
        ):
            self.backup()
        self.assertFalse(self.lab.calls)

    def test_precopy_reconciles_changes_deletions_and_sqlite_at_stop(self):
        storage = self.root / "data/storage"
        storage.mkdir()
        (storage / "unchanged").write_bytes(b"keep")
        stale = storage / "removed"
        stale.write_bytes(b"old attachment")
        edit = self.root / "public/index.html"
        before = edit.stat()
        stop = self.lab.stop
        frozen = {}

        def late_writes():
            self.assertTrue(t._health(self.lab.port))
            edit.write_bytes(b"<HTML></HTML>")
            os.utime(edit, ns=(before.st_atime_ns, before.st_mtime_ns))
            stale.unlink()
            (storage / "new").write_bytes(b"last attachment")
            stop()
            frozen.update(
                {
                    k: t._digest(self.root / k)
                    for k, row in t._tree(self.root).items()
                    if row["type"] == "file"
                }
            )

        with patch.object(self.lab, "stop", side_effect=late_writes):
            report = self.backup(precopy=True)
        entries = json.loads((self.target / "manifest.json").read_bytes())["entries"]
        self.assertEqual(
            {k: r["sha256"] for k, r in entries.items() if r["type"] == "file"}, frozen
        )
        self.assertEqual(report["mode"], "precopy")
        self.assertEqual(report["reused_files"], 2)
        self.assertEqual(
            report["reused_bytes"],
            len(b"keep") + (self.root / "hooks/README").stat().st_size,
        )
        self.assertTrue(report["isolated_restore_verified"])
        self.assertFalse((self.target / ".precopy").exists())
        self.assertEqual(self.lab.calls, ["stop", "start"])

    def test_precopy_failure_never_stops(self):
        with (
            patch.object(t, "_prepare", side_effect=OSError()),
            self.assertRaises(t.TransitionError),
        ):
            self.backup(precopy=True)
        self.assertFalse(self.lab.calls)
        self.assertFalse((self.target / "manifest.json").exists())
        self.assertTrue(t._health(self.lab.port))

    def test_precopy_damage_rejected_after_restart(self):
        original = t._prepare

        def damaged(*args):
            staged = original(*args)
            path, _, size = staged["public/index.html"]
            path.write_bytes(b"x" * size)
            return staged

        with (
            patch.object(t, "_prepare", side_effect=damaged),
            self.assertRaises(t.TransitionError),
        ):
            self.backup(precopy=True)
        self.assertEqual(self.lab.calls, ["stop", "start"])
        self.assertTrue(t._health(self.lab.port))

    def test_precopy_path_checked_before_stop(self):
        original = t._prepare

        def indirect(root, scratch, tree):
            (root / "public").rename(root / "moved")
            (root / "public").symlink_to(root / "moved")
            return original(root, scratch, tree)

        with (
            patch.object(t, "_prepare", side_effect=indirect),
            self.assertRaises(t.TransitionError),
        ):
            self.backup(precopy=True)
        self.assertFalse(self.lab.calls)

    def test_posix_access_acl_preserved_in_private_manifest(self):
        # Em alguns ambientes /tmp não aceita ACL. Use uma raiz privada no volume
        # de trabalho para ensaiar a codificação Linux com o UID mapeado atual.
        with tempfile.TemporaryDirectory(
            dir=os.environ.get("GESTOR_TEST_ACL_DIR", Path.cwd())
        ) as tmp:
            base = Path(tmp).resolve()
            lab = Lab(base, self.lab.binary)
            unused = 0xFFFFFFFF
            entries = [
                (1, 7, unused),
                (2, 1, os.geteuid()),
                (4, 0, unused),
                (16, 1, unused),
                (32, 0, unused),
            ]
            acl = struct.pack("<I", 2) + b"".join(
                struct.pack("<HHI", *entry) for entry in entries
            )
            try:
                os.setxattr(lab.root, t.ACCESS_ACL, acl)
            except OSError as exc:
                if exc.errno in (errno.ENOTSUP, errno.EOPNOTSUPP):
                    self.skipTest("O volume de trabalho não admite ACL POSIX.")
                raise
            lab.start()
            try:
                report = t._backup(lab.root, base / "copy", lab, precopy=True)
                t.restore_copy(
                    base / "copy", base / "restored", report["manifest_sha256"]
                )
                self.assertEqual(os.getxattr(lab.root, t.ACCESS_ACL), acl)
                for child in ("copy", "restored"):
                    folder = base / child
                    root = json.loads((folder / "manifest.json").read_bytes())[
                        "entries"
                    ]["."]
                    self.assertEqual(
                        base64.b64decode(root["posix_acl_access_b64"]), acl
                    )
                    self.assertNotIn(t.ACCESS_ACL, os.listxattr(folder / "payload"))
                    self.assertEqual((folder / "payload").stat().st_mode & 0o777, 0o700)
            finally:
                lab.stop()

    def test_real_stop_backup_restart_restore_and_preserve(self):
        before = self.lab.proc.pid
        with patch.object(t, "_System", return_value=self.lab):
            check = t.preflight(self.root)
        self.assertTrue(check["health"])
        self.assertFalse(self.lab.calls)
        report = self.backup()
        self.assertEqual(self.lab.calls, ["stop", "start"])
        self.assertNotEqual(before, self.lab.proc.pid)
        self.assertTrue(
            report["service_active"] and report["isolated_restore_verified"]
        )
        self.assertNotIn("local-extra", json.dumps(report))
        digest = report["manifest_sha256"]
        self.assertEqual(digest, t._digest(self.target / "manifest.json"))
        self.assertTrue(t.verify_backup(self.target, digest)["backup_verified"])
        out = self.base / "recovered"
        result = t.restore_copy(self.target, out, digest)
        self.assertGreaterEqual(result["sqlite_verified"], 1)
        for name in ("public/index.html", "hooks/README", "local-extra"):
            self.assertEqual(
                (self.root / name).read_bytes(), (out / "payload" / name).read_bytes()
            )
        records = json.loads((out / "manifest.json").read_bytes())["entries"]
        self.assertEqual(records["local-extra"]["uid"], os.geteuid())
        self.assertEqual((out / "payload/local-extra").stat().st_mode & 0o777, 0o600)
        with self.assertRaises(t.TransitionError):
            t.restore_copy(self.target, out, digest)
        self.assertTrue(t._health(self.lab.port))

    def test_incompatible_metadata_is_sanitized_before_stop(self):
        for key, value in (
            ("Id", "another.service"),
            ("ActiveState", "inactive"),
            ("ExecStart", "confidential-unexpected-input"),
            ("WorkingDirectory", str(self.root)),
            ("BoundBy", "another.service"),
            ("NeedDaemonReload", "yes"),
            ("ExecStop", "confidential-unexpected-input"),
        ):
            self.lab.override = {key: value}
            with self.assertRaises(t.TransitionError) as err:
                self.backup()
            self.assertNotIn("confidential", str(err.exception))
            self.assertFalse(self.lab.calls)
        self.lab.override = {}
        with (
            patch.object(t, "PB_SHA256", "0" * 64),
            self.assertRaises(t.TransitionError),
        ):
            self.backup()
        self.assertFalse(self.lab.calls)

    def test_unsafe_layout_and_destination_refused_before_stop(self):
        path = self.root / "public/link"
        path.symlink_to(self.root / "local-extra")
        with self.assertRaises(t.TransitionError):
            self.backup()
        path.unlink()
        os.link(self.root / "local-extra", path)
        with self.assertRaises(t.TransitionError):
            self.backup()
        path.unlink()
        self.target = self.root / "forbidden"
        with self.assertRaises(t.TransitionError):
            self.backup()
        self.target = self.base / "already"
        self.target.mkdir()
        with self.assertRaises(t.TransitionError):
            self.backup()
        self.assertFalse(self.lab.calls)

    def test_flags_require_local_port_and_all_declared_paths(self):
        args = [
            "--dir",
            "./domain-v1/data",
            "serve",
            "--hooksDir=domain-v1/hooks",
            "--publicDir",
            "domain-v1/public",
            "--http",
            f"127.0.0.1:{self.lab.port}",
        ]
        t._paths(self.root, self.base, args, self.lab.port)
        for invalid in (
            args[:-1] + ["127.0.0.1:1"],
            args[:-1] + [f"0.0.0.0:{self.lab.port}"],
            args[2:],
            args + ["--dir=domain-v1/data"],
            args + ["--migrationsDir=/outside"],
        ):
            with self.assertRaises(t.TransitionError):
                t._paths(self.root, self.base, invalid, self.lab.port)
        self.assertFalse(self.lab.calls)

    def test_disk_shortage_blocks_before_stop_and_ambiguous_stop_resumes(self):
        with patch.object(t.shutil, "disk_usage") as usage:
            usage.return_value.free = 0
            with self.assertRaises(t.TransitionError):
                self.backup()
        self.assertFalse(self.lab.calls)
        stop = self.lab.stop

        def uncertain_stop():
            stop()
            raise TimeoutError()

        with (
            patch.object(self.lab, "stop", side_effect=uncertain_stop),
            self.assertRaises(t.TransitionError),
        ):
            self.backup()
        self.assertEqual(self.lab.calls, ["stop", "start"])
        self.assertTrue(t._health(self.lab.port))

    def test_concurrent_change_discards_claim_of_success(self):
        copy = t._file
        changed = False

        def copy_and_change(src, dst, meta):
            nonlocal changed
            digest = copy(src, dst, meta)
            if not changed:
                changed = True
                (self.root / "outside-writer").touch()
            return digest

        with (
            patch.object(t, "_file", side_effect=copy_and_change),
            self.assertRaises(t.TransitionError),
        ):
            self.backup()
        self.assertEqual(self.lab.calls, ["stop", "start"])
        self.assertFalse((self.target / "manifest.json").exists())
        self.assertTrue(t._health(self.lab.port))

    def test_failed_copy_resumes_original_unit(self):
        with (
            patch.object(t, "_copy", side_effect=OSError("confidential")),
            self.assertRaises(t.TransitionError) as err,
        ):
            self.backup()
        self.assertNotIn("confidential", str(err.exception))
        self.assertEqual(self.lab.calls, ["stop", "start"])
        self.assertTrue(t._health(self.lab.port))
        self.assertFalse((self.target / "manifest.json").exists())

    def test_failed_restart_reports_urgent_without_false_success(self):
        with (
            patch.object(self.lab, "start", side_effect=OSError("confidential")),
            self.assertRaisesRegex(t.TransitionError, "URGENTE"),
        ):
            self.backup()
        self.assertTrue((self.target / "manifest.json").exists())
        self.lab.start()

    def test_conflicting_hash_payload_and_database_are_rejected(self):
        report = self.backup()
        digest = report["manifest_sha256"]
        with self.assertRaises(t.TransitionError):
            t.verify_backup(self.target, "0" * 64)
        (self.target / "payload/local-extra").write_bytes(b"changed")
        with self.assertRaises(t.TransitionError):
            t.verify_backup(self.target, digest)
        # Testa integridade estrutural em outra base descartável, sem abrir a ativa.
        scratch = self.base / "sqlite"
        (scratch / "data").mkdir(parents=True)
        (scratch / "data/data.db").write_bytes(b"invalid")
        with self.assertRaises(sqlite3.DatabaseError):
            t._sqlite(scratch, self.base)
        self.assertTrue(t._health(self.lab.port))


def benchmark():
    """Cinco pares alternados. Não utiliza a unidade do sistema nem a árvore instalada."""
    import shutil

    if os.geteuid() == 0:
        raise SystemExit("Use uma conta de laboratório sem privilégios.")
    binary = Path(os.environ["GESTOR_TEST_POCKETBASE"]).resolve(strict=True)
    if t._digest(binary) != t.PB_SHA256:
        raise SystemExit("Binário incompatível.")
    with tempfile.TemporaryDirectory(dir=Path.cwd()) as tmp:
        base = Path(tmp).resolve()
        lab = Lab(base, binary)
        storage = lab.root / "data/storage"
        storage.mkdir()
        for i in range(384):
            (storage / str(i)).write_bytes(os.urandom(128 * 1024))
        samples = []
        lab.start()
        try:
            for i in range(5):
                for precopy in (False, True) if i % 2 == 0 else (True, False):
                    output = base / "result"
                    started = time.monotonic()
                    result = t._backup(lab.root, output, lab, precopy=precopy)
                    sample = {
                        k: result[k]
                        for k in (
                            "mode",
                            "precopy_seconds",
                            "stop_to_health_seconds",
                            "reused_files",
                            "reused_bytes",
                            "isolated_restore_verified",
                            "sqlite_verified",
                        )
                    }
                    sample["total_seconds"] = round(time.monotonic() - started, 3)
                    samples.append(sample)
                    shutil.rmtree(output)
        finally:
            lab.stop()
        print(
            json.dumps(
                {
                    "pocketbase": t.VERSION,
                    "systemd": False,
                    "production": False,
                    "attachments": 384,
                    "bytes_each": 128 * 1024,
                    "medians": {
                        mode: {
                            k: statistics.median(
                                r[k] for r in samples if r["mode"] == mode
                            )
                            for k in ("stop_to_health_seconds", "total_seconds")
                        }
                        for mode in ("offline", "precopy")
                    },
                    "runs": samples,
                },
                indent=2,
            )
        )


if __name__ == "__main__":
    if sys.argv[1:] == ["--benchmark"]:
        benchmark()
    else:
        unittest.main()
