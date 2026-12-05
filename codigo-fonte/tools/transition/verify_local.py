"""Ensaio descartável de uma pasta Transicao previamente conferida.

Use Python 3.12 sem privilégios. O verificador executa código da entrega.
Confira antes a procedência do pacote por canal independente. Só usa portas
locais, chaves efêmeras e diretório temporário. Não chama systemd, não configura
o proxy público e não comprova a transição de dados do servidor original.
"""

import argparse
import base64
import contextlib
import hmac
import http.client
import http.cookies
import importlib.util
import json
import os
import pty
import re
import secrets
import select
import signal
import socket
import subprocess
import sys
import tempfile
import termios
import time
import uuid
import zipfile
from pathlib import Path

HOST = "gestor.hiperapps.online"
STEP = "entrada"
RUN = """
import json, os, sys
from pathlib import Path
from control import installed
os.umask(0o077)
base = Path(sys.argv[2])
ports = tuple(map(int, sys.argv[3:]))
if sys.argv[1] == "serve":
    installed.serve(base, ports)
else:
    print(json.dumps(installed.probe(base, ports)))
"""


def require(ok):
    if not ok:
        raise RuntimeError()


def load_installer(folder):
    sys.dont_write_bytecode = True
    spec = importlib.util.spec_from_file_location(
        "local_installer", folder / "tools/transition/install.py"
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def approve(inst, folder, tmp):
    """Troca exclusivamente a assinatura do manifesto para o operador do ensaio."""
    private, public = tmp / "private.pem", tmp / "public.pem"
    manifest, package = tmp / "manifest.json", tmp / "operator.zip"
    openssl = "/usr/bin/openssl"
    inst.command(openssl, "genpkey", "-algorithm", "ED25519", "-out", private)
    inst.command(openssl, "pkey", "-in", private, "-pubout", "-out", public)
    with zipfile.ZipFile(folder / "releases" / inst.PACKAGE) as original:
        inst.write(manifest, original.read("manifest.json"), 0o600)
        signature = inst.command(
            openssl, "pkeyutl", "-sign", "-inkey", private, "-rawin", "-in", manifest
        )
        private.unlink()
        with zipfile.ZipFile(package, "x", allowZip64=False) as signed:
            for info in original.infolist():
                body = (
                    signature
                    if info.filename == "manifest.sig"
                    else original.read(info)
                )
                signed.writestr(info, body)
    return inst.approved(folder, public, inst.sha(public.read_bytes()), package)


@contextlib.contextmanager
def process(args, inst, base, *, terminal=None):
    # O ensaio usa um pseudoterminal privado. Nunca registra o diálogo.
    io = terminal if terminal is not None else subprocess.DEVNULL
    with subprocess.Popen(
        args,
        cwd=base / "backend",
        env=inst.ENV,
        start_new_session=True,
        stdin=io,
        stdout=io,
        stderr=io,
    ) as child:
        try:
            yield child
        finally:
            if child.poll() is None:
                if terminal is not None:
                    os.killpg(child.pid, signal.SIGTERM)
                else:
                    child.terminate()
                try:
                    child.wait(20)
                except subprocess.TimeoutExpired:
                    with contextlib.suppress(ProcessLookupError):
                        os.killpg(child.pid, signal.SIGKILL)
                    child.wait(10)


def code(seed, step):
    digest = hmac.digest(seed, step.to_bytes(8, "big"), "sha1")
    offset = digest[-1] & 15
    n = int.from_bytes(digest[offset : offset + 4], "big") & 0x7FFFFFFF
    return f"{n % 1_000_000:06d}"


def initialize(inst, base, python, owner):
    args = [
        python,
        "-B",
        "-m",
        "control.installed",
        "prepare",
        "--owner",
        owner,
        "--generate-password",
    ]
    with contextlib.ExitStack() as stack:
        master, slave = pty.openpty()
        stack.callback(os.close, master)
        stack.callback(os.close, slave)
        original = termios.tcgetattr(slave)[3]
        child = stack.enter_context(process(args, inst, base, terminal=slave))
        received = bytearray()
        deadline = time.monotonic() + 90
        while b"(1/3, entrada oculta) > " not in received:
            timeout = max(0, deadline - time.monotonic())
            require(child.poll() is None)
            if not select.select([master], [], [], min(1, timeout))[0]:
                require(time.monotonic() < deadline)
                continue
            chunk = os.read(master, 1024)
            require(chunk and len(received) < 8192)
            received.extend(chunk)
        require(not termios.tcgetattr(slave)[3] & (termios.ECHO | termios.ECHONL))
        password = re.search(rb"\nSenha +([A-Za-z0-9_-]{43})\r?\n", received)[1].decode(
            "ascii"
        )
        seed = base64.b32decode(
            re.search(rb"\nChave +([A-Z2-7]{32})\r?\n", received)[1]
        )
        step = int(time.time()) // 30
        require(os.write(master, (code(seed, step) + "\n").encode()) == 7)
        require(child.wait(timeout=150) == 0)
        require(termios.tcgetattr(slave)[3] == original)
        return password, seed, step


def ports():
    with contextlib.ExitStack() as stack:
        sockets = [stack.enter_context(socket.socket()) for _ in range(3)]
        for sock in sockets:
            sock.bind(("127.0.0.1", 0))
        return [str(sock.getsockname()[1]) for sock in sockets]


def wait_ready(inst, child, python, base, selected, digest):
    deadline = time.monotonic() + 80
    while time.monotonic() < deadline:
        require(child.poll() is None)
        try:
            response = inst.command(
                python,
                "-B",
                "-c",
                RUN,
                "probe",
                base,
                *selected,
                cwd=base / "backend",
                timeout=25,
            )
        except inst.Blocked:
            time.sleep(0.4)
            continue
        require(
            json.loads(response)
            == {
                "ok": True,
                "version": "0.3.2",
                "sha256": digest,
                "local_routes": True,
            }
        )
        return
    raise RuntimeError()


def post(port, action, body, headers=None):
    # A origem identifica o host virtual do adaptador. A conexão é sempre
    # numérica em loopback, sem proxy, resolução do domínio ou redirecionamento.
    conn = http.client.HTTPConnection("127.0.0.1", int(port), timeout=10)
    try:
        conn.request(
            "POST",
            "/gestor-admin/api/" + action,
            json.dumps(body),
            {
                "Host": HOST,
                "Origin": "https://" + HOST,
                "Content-Type": "application/json",
                "X-Request-ID": str(uuid.uuid4()),
                **(headers or {}),
            },
        )
        response = conn.getresponse()
        require(response.status == 200)
        return json.loads(response.read()), response.getheader("Set-Cookie")
    finally:
        conn.close()


def access(port, owner, password, seed, previous, marker, write):
    # Espera um código novo sem alterar o relógio, reutilizar sessão ou
    # desabilitar MFA. O segundo acesso acontece após reiniciar os processos.
    deadline = time.monotonic() + 40
    while (step := int(time.time()) // 30) <= previous:
        require(time.monotonic() < deadline)
        time.sleep(0.2)
    identity, header = post(
        port,
        "auth.login",
        {
            "username": owner,
            "password": password,
            "otp": code(seed, step),
        },
    )
    require(identity["username"] == owner and identity["role"] == "owner" and identity["fresh"])
    cookies = http.cookies.SimpleCookie()
    cookies.load(header)
    cookie = cookies["__Secure-gestor_m_admin"]
    require(
        cookie["secure"] and cookie["httponly"] and cookie["path"] == "/gestor-admin/"
    )
    headers = {"Cookie": cookie.key + "=" + cookie.value, "X-CSRF": identity["csrf"]}
    if write:
        post(port, "saas.settings", {"message": marker}, headers)
    data, _ = post(port, "saas.read", {}, headers)
    require(
        data["settings"]["message"] == marker
        and data["settings"]["base_domain"] == HOST
    )
    post(port, "auth.logout", {}, headers)
    return step


def verify(folder, expected):
    global STEP
    require(os.getuid() != 0 and os.geteuid() != 0 and sys.version_info[:2] == (3, 12))
    os.umask(0o077)
    STEP = "manifesto"
    inst = load_installer(folder)
    manifest = inst.sha(inst.read(folder / "SHA256SUMS"))
    entries = inst.verify_tree(folder, expected if expected is not None else manifest)
    with tempfile.TemporaryDirectory(prefix="gestor-ensaio-") as directory:
        tmp = Path(directory)
        STEP = "assinatura temporária"
        public, package = approve(inst, folder, tmp)
        digest = inst.sha(package)
        STEP = "preparo da árvore"
        base = tmp / "saas-control"
        inst.stage(folder, base, entries, public, package, [], os.getuid(), os.getgid())
        STEP = "dependências offline"
        inst.provision(base, inst.command)
        python = base / "python/bin/python"
        STEP = "conferência do runtime"
        inst.command(
            python, "-B", "-m", "control.installed", "verify", cwd=base / "backend"
        )
        STEP = "inicialização e MFA"
        owner = "superadminwebstream"
        password, seed, previous = initialize(inst, base, python, owner)
        marker = uuid.uuid4().hex
        selected = ports()
        for first in (True, False):
            STEP = "saúde inicial" if first else "saúde após reinício"
            with process(
                [python, "-B", "-c", RUN, "serve", base, *selected], inst, base
            ) as child:
                wait_ready(inst, child, python, base, selected, digest)
                STEP = (
                    "acesso e gravação local" if first else "novo acesso e persistência"
                )
                previous = access(
                    selected[-1], owner, password, seed, previous, marker, first
                )
                require(child.poll() is None)
            require(child.returncode == 0)
        STEP = "limpeza"
    return {
        "ok": True,
        "version": "0.3.2",
        "manifest_sha256": manifest,
        "files": len(entries),
        "offline_install": True,
        "non_root": True,
        "loopback_only": True,
        "generated_owner_password": True,
        "hidden_otp_input": True,
        "mfa_logins": 2,
        "runtime_probes": 2,
        "persisted_after_restart": True,
        "systemd_tested": False,
        "production_tested": False,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "folder", type=Path, help="Pasta Transicao extraída e previamente conferida."
    )
    parser.add_argument(
        "--manifest-sha256", help="Referência independente do manifesto."
    )
    args = parser.parse_args()
    try:
        result = verify(args.folder.resolve(strict=True), args.manifest_sha256)
    except (Exception, KeyboardInterrupt):  # noqa: BLE001
        # Nunca incluir a exceção, saídas dos processos ou cabeçalhos de sessão.
        parser.exit(
            1, json.dumps({"ok": False, "stage": STEP}, ensure_ascii=False) + "\n"
        )
    print(json.dumps(result))


if __name__ == "__main__":
    main()
