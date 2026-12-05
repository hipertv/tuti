"""Testes do comprovante e ensaio explícito com os pacotes extraídos do Ubuntu."""

import contextlib
import ctypes
import hashlib
import io
import json
import os
import socketserver
import subprocess
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

if __package__:
    from . import check_host_compatibility as check
else:
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import check_host_compatibility as check

t = check.backup
VERSION = "255.4-1ubuntu8.19"
LIB = "usr/lib/x86_64-linux-gnu/"
PINNED = {
    "usr/bin/systemctl": "f79de86cdda039e58e70c00dcaac1004826ac4d56a9d65af6a987b5dbb785eb2",
    "usr/bin/busctl": "a2097279e86e5d56942faf65dc296c151efe1bb35a8966b5a014e227f1291b99",
    "usr/bin/systemd-analyze": "d3650e04250d1ad7e3fc67ec2a6d93811f37f347a5b5f0aab92afae3a2240be2",
    LIB
    + "libsystemd.so.0": "b5a4dfe246bfe8a13a465791369e754cd90e6e2bfcc86f69f874e884e2b1e64a",
    LIB
    + "systemd/libsystemd-core-255.so": "00b37aa7a5abbe4ac4ba3f2f0d71037f19a4f2cdc932027053c5b7e72d86c1e4",
    LIB
    + "systemd/libsystemd-shared-255.so": "ca3e4300337aae298c8f131abd04b8de4bd79b7efef0c13580ae8ac252220eb2",
}


class Diagnostic(unittest.TestCase):
    def test_mutating_actions_refused_before_execution(self):
        with patch.object(t._System, "_run") as run:
            for action in ("start", "stop", "restart", "daemon-reload", "show"):
                with self.assertRaises(t.TransitionError):
                    check.ReadUnit()._run(action)
            run.assert_not_called()

    def run_cli(self, raw, *, bus=None, profile=None, manager=VERSION):
        stream = io.StringIO()
        versions = {"systemctl": VERSION, "busctl": VERSION, "manager": manager}
        with (
            patch.object(sys, "argv", ["check"]),
            patch.object(check, "_versions", return_value=versions),
            patch.object(t._System, "_run", return_value=raw),
            patch.object(t._System, "_bus", side_effect=bus) as reads,
            patch.object(t, "_profile", side_effect=profile) as active,
            patch.object(t._System, "hold", side_effect=AssertionError),
            contextlib.redirect_stdout(stream),
        ):
            status = check.main()
        self.assertNotIn("NUNCA_EXIBIR", stream.getvalue())
        data = json.loads(stream.getvalue())
        self.assertFalse(data["installation_authorized"])
        return status, data, reads, active

    @staticmethod
    def output(exclude=()):
        values = dict.fromkeys(t.FIELDS, "")
        values.update(
            Id=t.UNIT, ExecStart="NUNCA_EXIBIR", WorkingDirectory="/NUNCA_EXIBIR"
        )
        return "".join(
            k + "=" + v + "\n" for k, v in values.items() if k not in exclude
        )

    def test_17_report_and_confirmation(self):
        replies = [f's "{t.UNIT}"\n'.encode()] + [b"a(sasbttttuii) 0\n"] * 5
        code, data, reads, active = self.run_cli(
            self.output(t.OPTIONAL_COMMANDS), bus=replies
        )
        self.assertEqual(code, 0)
        self.assertEqual(data["systemctl_fields"], 17)
        self.assertEqual(data["empty_confirmed_by_dbus"], list(t.OPTIONAL_COMMANDS))
        self.assertEqual(reads.call_count, 6)
        active.assert_called_once()

    def test_missing_required_and_ambiguous_optional_block(self):
        code, d, reads, active = self.run_cli(self.output(["MainPID"]))
        self.assertEqual(
            (code, d["blocking"]),
            (2, {"fields": ["MainPID"], "reason": "campo_ausente"}),
        )
        reads.assert_not_called()
        active.assert_not_called()
        for value, reason in (
            (b"as 0\n", "lista_nao_confirmada"),
            (b"a(sasbttttuii) 1 NUNCA_EXIBIR\n", "acao_configurada"),
            (
                t.TransitionError("ExecStop sem confirmação por D-Bus. NUNCA_EXIBIR"),
                "consulta_dbus_falhou",
            ),
        ):
            code, d, _, active = self.run_cli(
                self.output(["ExecStop"]), bus=[f's "{t.UNIT}"\n'.encode(), value]
            )
            self.assertEqual(
                (code, d["blocking"]), (2, {"fields": ["ExecStop"], "reason": reason})
            )
            self.assertFalse(d["empty_confirmed_by_dbus"])
            active.assert_not_called()

    def test_exceptions_and_unrecognized_names_redacted(self):
        code, d, _, _ = self.run_cli(self.output(), profile=OSError("NUNCA_EXIBIR"))
        self.assertEqual((code, d["blocking"]["reason"]), (2, "consulta_indisponivel"))
        code, d, _, _ = self.run_cli(self.output() + "NUNCA_EXIBIR=1\n")
        self.assertEqual(code, 2)
        self.assertEqual(d["blocking"]["fields"], [])

    def test_combined_diagnostics_stay_separate(self):
        raw = self.output(["MainPID", "FragmentPath"]).replace(
            "ExecStop=\n", "ExecStop=NUNCA_EXIBIR\n"
        )
        code, d, _, _ = self.run_cli(raw)
        self.assertEqual(code, 2)
        self.assertEqual(
            d["blockers"],
            [
                {"fields": ["MainPID"], "reason": "campo_ausente"},
                {"fields": ["FragmentPath"], "reason": "campo_ausente"},
                {"fields": ["ExecStop"], "reason": "acao_ou_dependencia_configurada"},
            ],
        )

    def test_unknown_manager_distinct(self):
        code, d, reads, active = self.run_cli(self.output(), manager=None)
        self.assertEqual(code, 3)
        self.assertEqual(d["unknown_versions"], ["manager"])
        self.assertTrue(d["active_profile_ok"])
        reads.assert_not_called()
        active.assert_called_once()

    def test_version_allowlist(self):
        good = subprocess.CompletedProcess(
            [], 0, f"systemd 255 ({VERSION})\n".encode(), b""
        )
        manager = subprocess.CompletedProcess([], 0, f's "{VERSION}"\n'.encode(), b"")
        bad = subprocess.CompletedProcess([], 0, b's "NUNCA_EXIBIR"\n', b"")
        with patch.object(
            check.subprocess, "run", side_effect=[good, good, manager, good, good, bad]
        ):
            self.assertEqual(check._versions()["manager"], VERSION)
            self.assertIsNone(check._versions()["manager"])


def _properties(peer, lab):
    """Resposta GetAll com as 22 propriedades, inclusive as cinco listas vazias."""
    S, I, U = peer.S, peer.I, peer.U
    data = []
    values = lab.show()
    for field in t.FIELDS:
        data.append(S(field.encode()))
        if field in t.OPTIONAL_COMMANDS:
            data.extend((S(peer.SIG.encode()), I(0)))
        elif field in t.BLOCKING:
            data.extend((S(b"as"), I(0)))
        elif field in ("NeedDaemonReload", "RefuseManualStart", "RefuseManualStop"):
            data.extend((S(b"b"), I(0)))
        elif field == "MainPID":
            data.extend((S(b"u"), I(int(values[field]))))
        elif field == "ExecStart":
            argv = lab.argv
            data.extend(
                (
                    S(peer.SIG.encode()),
                    I(1),
                    S(argv[0].encode()),
                    I(len(argv)),
                    *(S(x.encode()) for x in argv),
                    I(0),
                    U(0),
                    U(0),
                    U(0),
                    U(0),
                    I(0),
                    I(0),
                    I(0),
                )
            )
        else:
            data.extend((S(b"s"), S(values[field].encode())))
    return data


def _fixture(v, lab):
    class Peer(v.Peer):
        def reply(self, m, data, error):
            ident = (v.path(m), v.interface(m), v.member(m))
            if ident == (
                v.OBJECT.encode(),
                b"org.freedesktop.DBus.Properties",
                b"GetAll",
            ):
                return v.respond(m, b"a{sv}", v.I(len(t.FIELDS)), *_properties(v, lab))
            if self.server.mode == "query_error" and ident == (
                v.OBJECT.encode(),
                b"org.freedesktop.DBus.Properties",
                b"Get",
            ):
                # A primeira consulta confirma a identidade. A seguinte falha.
                self.server.queries += 1
                if self.server.queries == 2:
                    return -5
            return super().reply(m, data, error)

    return Peer


def exercise(v, kit, lab, env, server):
    """Adapta apenas endereços do transporte, executáveis e caminhos do laboratório."""
    address = "tcp:host=127.0.0.1,port=" + str(server.server_address[1])
    calls = []

    def run(args, **kwargs):
        assert args[1] == "--system"
        assert kwargs.pop("env")["LANG"] == "C"
        if args[0] == "/usr/bin/systemctl":
            assert args[2:] == [
                "--no-pager",
                "--no-ask-password",
                "show",
                "--property=" + ",".join(t.FIELDS),
                "--all",
                t.UNIT,
            ]
            # O contêiner não tem systemd como PID 1. Este modo usa o barramento privado.
            args = [kit / "usr/bin/systemctl", "--user", *args[2:]]
            calls.append("show")
        else:
            assert args[0] == "/usr/bin/busctl" and args[-5] == "get-property"
            args = [kit / "usr/bin/busctl", "--address=" + address, *args[2:]]
            calls.append(args[-1])
        return subprocess.run(
            args,
            check=kwargs.pop("check"),
            env={**env, "DBUS_SESSION_BUS_ADDRESS": address},
            **kwargs,
        )

    def library(name):
        assert name == "/usr/lib/x86_64-linux-gnu/libsystemd.so.0"
        lib = ctypes.CDLL(str(kit / name[1:]))
        native = lib.sd_bus_set_address
        native.argtypes = [v.P, v.S]
        native.restype = v.I

        def redirect(handle, original):
            assert original == b"unix:path=/run/dbus/system_bus_socket"
            return native(handle, address.encode())

        lib.sd_bus_set_address = redirect
        return lib

    unit = check.ReadUnit()
    unit.root, unit.port = lab.root, lab.port
    with (
        patch.object(t, "ctypes", SimpleNamespace(**{**vars(ctypes), "CDLL": library})),
        patch.object(
            t, "subprocess", SimpleNamespace(**{**vars(subprocess), "run": run})
        ),
    ):
        with unit.hold():
            assert server.reference.is_set()
            t._active(lab.root, unit)
            assert not server.disconnected.is_set()
        assert server.disconnected.wait(3)
        assert unit.returned == [k for k in t.FIELDS if k not in t.OPTIONAL_COMMANDS]
        assert unit.confirmed == t.OPTIONAL_COMMANDS
        assert calls == ["show", "Id", *t.OPTIONAL_COMMANDS]
        fields = unit.returned
        confirmed = list(unit.confirmed)
        blocked = {}
        for mode, reason in (
            ("id", "identidade_dbus_divergente"),
            ("type", "lista_nao_confirmada"),
            ("nonempty", "acao_configurada"),
            ("query_error", "consulta_dbus_falhou"),
        ):
            server.mode = mode
            server.queries = 0
            try:
                t._active(lab.root, unit)
            except t.TransitionError as exc:
                refusal = check._refusal(exc)
                assert refusal["reason"] == reason, refusal
                blocked[mode] = refusal
            else:
                raise AssertionError("Cenário incompatível aceito")
        assert lab.calls == ["start"]
    return {
        "properties_sent": len(t.FIELDS),
        "systemctl_fields": len(fields),
        "returned_fields": fields,
        "empty_confirmed_by_dbus": confirmed,
        "rejected": blocked,
        "refunit_fixture": True,
        "active_profile_ok": True,
    }


def ubuntu(root, binary):
    if not __debug__ or os.geteuid() == 0:
        raise SystemExit("Execute sem privilégios e sem otimização.")
    import verify_systemd_bus as v
    from test_transition_backup import Lab

    kit = Path(root).resolve(strict=True)
    pb = Path(binary).resolve(strict=True)
    for rel, digest in PINNED.items():
        file = (kit / rel).resolve(strict=True)
        assert (
            file.is_relative_to(kit)
            and hashlib.sha256(file.read_bytes()).hexdigest() == digest
        )
    assert t._digest(pb) == t.PB_SHA256
    libs = kit / LIB
    env = {**v.ENV, "LD_LIBRARY_PATH": str(libs) + ":" + str(libs / "systemd")}
    versions = {}
    for name in ("systemctl", "busctl", "systemd-analyze"):
        first = subprocess.check_output(
            [kit / "usr/bin" / name, "--version"], env=env, text=True, timeout=8
        ).splitlines()[0]
        assert first == f"systemd 255 ({VERSION})"
        versions[name] = first
    with (
        patch.object(v, "ANALYZE", str(kit / "usr/bin/systemd-analyze")),
        patch.object(v, "ENV", env),
    ):
        v.check_units()
    with tempfile.TemporaryDirectory() as tmp:
        lab = Lab(Path(tmp).resolve(), pb)
        env["XDG_RUNTIME_DIR"] = tmp
        try:
            lab.start()
            with socketserver.ThreadingTCPServer(
                ("127.0.0.1", 0), _fixture(v, lab)
            ) as server:
                server.mode = "empty"
                server.reference = threading.Event()
                server.disconnected = threading.Event()
                thread = threading.Thread(target=server.serve_forever, daemon=True)
                thread.start()
                try:
                    observed = exercise(v, kit, lab, env, server)
                finally:
                    server.shutdown()
                    thread.join()
        finally:
            lab.stop()
    print(
        json.dumps(
            dict(
                versions=versions,
                sha256=PINNED,
                pocketbase_sha256=t.PB_SHA256,
                static_units=["original", "prepared"],
                transport="private_dbus_fixture_systemctl_user",
                system_manager_tested=False,
                production_tested=False,
                **observed,
            ),
            indent=2,
        )
    )


if __name__ == "__main__":
    if len(sys.argv) == 4 and sys.argv[1] == "--ubuntu":
        ubuntu(*sys.argv[2:])
    else:
        unittest.main()
