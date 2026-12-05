"""Ensaio local do formato de busctl e da unidade. Sem acesso ao gerenciador do host."""

import ctypes as c
import hashlib
import json
import os
import socketserver
import subprocess
import sys
import tempfile
import threading
import uuid
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent / "transition"))
import install

backup = install.backup
UNIT = "gestor-saas-domain-v1.service"
NAME = "org.freedesktop.systemd1"
OBJECT = "/org/freedesktop/systemd1/unit/gestor_2dsaas_2ddomain_2dv1_2eservice"
FIELDS = ("ExecStartPre", "ExecStartPost", "ExecStop", "ExecStopPost", "ExecCondition")
SIG = "a(sasbttttuii)"
CLIENT = "/usr/bin/busctl"
ANALYZE = "/usr/bin/systemd-analyze"
LIBRARY = "/usr/lib/x86_64-linux-gnu/libsystemd.so.0"
ENV = {"PATH": "/usr/bin:/bin", "LANG": "C", "SYSTEMD_COLORS": "0"}
P, I, S, U = c.c_void_p, c.c_int, c.c_char_p, c.c_uint64


class Id(c.Union):
    _fields_ = [("words", U * 2), ("bytes", c.c_ubyte * 16)]


library = c.CDLL(LIBRARY)


def bind(name, *args, out=I):
    fn = getattr(library, "sd_bus_" + name)
    fn.argtypes = args
    fn.restype = out
    return fn


handler = c.CFUNCTYPE(I, P, P, P)
new = bind("new", c.POINTER(P))
set_fd = bind("set_fd", P, I, I)
set_server = bind("set_server", P, I, Id)
anonymous = bind("set_anonymous", P, I)
start = bind("start", P)
process = bind("process", P, P)
wait = bind("wait", P, U)
close = bind("flush_close_unref", P, out=P)
add_filter = bind("add_filter", P, P, handler, P)
member = bind("message_get_member", P, out=S)
interface = bind("message_get_interface", P, out=S)
path = bind("message_get_path", P, out=S)
respond = bind("reply_method_return", P, S)
read = bind("message_read", P, S)
guid = Id.from_buffer_copy(uuid.uuid4().bytes)


class Peer(socketserver.BaseRequestHandler):
    """Responde somente com os valores de ensaio. Não encaminha mensagens ou executa ações."""

    held = False

    def reply(self, m, _data, _err):
        ident = (path(m), interface(m), member(m))
        if ident == (b"/org/freedesktop/DBus", b"org.freedesktop.DBus", b"Hello"):
            return respond(m, b"s", S(b":1.1"))
        if ident == (
            b"/org/freedesktop/systemd1",
            b"org.freedesktop.systemd1.Manager",
            b"RefUnit",
        ):
            name = S()
            if read(m, b"s", c.byref(name)) <= 0 or name.value != UNIT.encode():
                return -22
            self.held = True
            self.server.reference.set()
            return respond(m, b"")
        if ident != (OBJECT.encode(), b"org.freedesktop.DBus.Properties", b"Get"):
            return -22
        iface, field = S(), S()
        if read(m, b"ss", c.byref(iface), c.byref(field)) <= 0:
            return -22
        if (iface.value, field.value) == ((NAME + ".Unit").encode(), b"Id"):
            name = b"outra.service" if self.server.mode == "id" else UNIT.encode()
            return respond(m, b"v", S(b"s"), S(name))
        if iface.value != (NAME + ".Service").encode() or field.value not in [
            k.encode() for k in FIELDS
        ]:
            return -22
        if field.value == b"ExecStartPre":
            if self.server.mode == "type":
                return respond(m, b"v", S(b"as"), I(0))
            if self.server.mode == "nonempty":
                # Apenas o texto do comando compõe a propriedade de ensaio.
                text = S(b"/ensaio/inexistente")
                return respond(
                    m,
                    b"v",
                    S(SIG.encode()),
                    I(1),
                    text,
                    I(1),
                    text,
                    I(0),
                    U(0),
                    U(0),
                    U(0),
                    U(0),
                    I(0),
                    I(0),
                    I(0),
                )
        return respond(m, b"v", S(SIG.encode()), I(0))

    def handle(self):
        bus = P()
        callback = handler(self.reply)
        assert new(c.byref(bus)) >= 0
        try:
            fd = self.request.dup().detach()
            assert set_fd(bus, fd, fd) >= 0
            assert set_server(bus, 1, guid) >= 0
            assert anonymous(bus, 1) >= 0
            assert add_filter(bus, None, callback, None) >= 0
            assert start(bus) >= 0
            while True:
                status = process(bus, None)
                if status < 0 or (status == 0 and wait(bus, 30000000) <= 0):
                    return
        finally:
            close(bus)
            if self.held:
                self.server.disconnected.set()


def check_units():
    with tempfile.TemporaryDirectory() as folder:
        root = Path(folder)
        units = root / "etc/systemd/system"
        units.mkdir(parents=True)
        for target in (
            "basic",
            "sysinit",
            "shutdown",
            "multi-user",
            "network",
            "sockets",
            "paths",
            "timers",
            "local-fs",
            "swap",
        ):
            (units / (target + ".target")).write_text(
                "[Unit]\nDescription=Fixture\nDefaultDependencies=no\n"
            )
        for profile in ("original", "prepared"):
            install.profile(profile)
            (units / install.UNIT).write_bytes(install.unit_text())
            # A verificação de sintaxe pede um caminho executável, sem iniciá-lo.
            stub = root / install.BASE.relative_to("/") / "python/bin/python"
            stub.parent.mkdir(parents=True)
            stub.touch(mode=0o755)
            checked = subprocess.run(
                [
                    ANALYZE,
                    "--root=" + folder,
                    "--man=no",
                    "--generators=no",
                    "verify",
                    "/etc/systemd/system/" + install.UNIT,
                ],
                env=ENV,
                check=True,
                timeout=20,
                capture_output=True,
            )
            assert not checked.stderr, "Avisos na verificação estática da unidade."
        install.profile("original")


def check_clients(server):
    address = "tcp:host=127.0.0.1,port=" + str(server.server_address[1])

    # Transportes fechados. Toda consulta do código de produção fica limitada ao
    # próprio ensaio. Nenhum comando systemctl é delegado ao sistema operacional.
    def arguments(field):
        assert field in ("Id", *FIELDS)
        iface = NAME + (".Unit" if field == "Id" else ".Service")
        return [
            CLIENT,
            "--system",
            "--no-pager",
            "--auto-start=no",
            "--allow-interactive-authorization=no",
            "--timeout=5",
            "get-property",
            NAME,
            OBJECT,
            iface,
            field,
        ]

    def local_only(args, **kwargs):
        assert args == arguments(args[-1])
        assert kwargs.pop("check") is False
        return subprocess.run(
            [CLIENT, "--address=" + address, *args[2:]], check=False, **kwargs
        )

    def local_library(name):
        assert name == LIBRARY
        lib = c.CDLL(LIBRARY)
        native = lib.sd_bus_set_address
        native.argtypes = [P, S]
        native.restype = I

        def local_address(handle, original):
            assert original == b"unix:path=/run/dbus/system_bus_socket"
            return native(handle, address.encode())

        lib.sd_bus_set_address = local_address
        return lib

    def show(action, *_):
        assert action == "show"
        return (
            "Id="
            + UNIT
            + "\n"
            + "".join(k + "=\n" for k in backup.FIELDS if k not in ("Id", *FIELDS))
        )

    substitute = SimpleNamespace(**{**vars(c), "CDLL": local_library})
    command = SimpleNamespace(**{**vars(subprocess), "run": local_only})
    system = backup._System()
    with (
        patch.object(backup, "ctypes", substitute),
        patch.object(backup, "subprocess", command),
        patch.object(system, "_run", show),
    ):
        with system.hold():
            assert server.reference.is_set()
            values = system.show()
            assert set(system.confirmed) == set(FIELDS) and all(
                values[k] == "" for k in FIELDS
            )
            for field in ("Id", *FIELDS):
                args = arguments(field)
                proc = subprocess.run(
                    [CLIENT, "--address=" + address, "--json=short", *args[2:]],
                    env=ENV,
                    check=True,
                    timeout=8,
                    capture_output=True,
                )
                assert json.loads(proc.stdout) == (
                    {"type": "s", "data": UNIT}
                    if field == "Id"
                    else {"type": SIG, "data": []}
                )
            assert not server.disconnected.is_set()
        assert server.disconnected.wait(3)
        for mode in ("id", "type", "nonempty"):
            server.mode = mode
            if mode == "nonempty":
                assert system._bus("ExecStartPre").startswith((SIG + " 1 ").encode())
            try:
                system.show()
            except backup.TransitionError:
                continue
            raise AssertionError("Deveria bloquear o caso " + mode)


def main():
    if not __debug__ or os.geteuid() == 0:
        raise SystemExit("Execute sem privilégios e sem otimização.")
    check_units()
    with socketserver.ThreadingTCPServer(("127.0.0.1", 0), Peer) as server:
        server.mode = "empty"
        server.reference = threading.Event()
        server.disconnected = threading.Event()
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            check_clients(server)
        finally:
            server.shutdown()
            thread.join()
    versions = {
        k: subprocess.check_output([k, "--version"], env=ENV, text=True).splitlines()[0]
        for k in (CLIENT, ANALYZE)
    }
    hashes = {
        k: hashlib.sha256(Path(k).read_bytes()).hexdigest()
        for k in (CLIENT, ANALYZE, LIBRARY)
    }
    print(
        json.dumps(
            {
                "versions": versions,
                "sha256": hashes,
                "static_units": ["original", "prepared"],
                "typed_empty": list(FIELDS),
                "json_checked": True,
                "refunit_fixture": True,
                "rejected": ["wrong_id", "wrong_type", "nonempty"],
                "system_manager_tested": False,
                "production_tested": False,
            },
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
