"""Ensaio isolado da criação interativa, upgrade real web e retomada do laboratório."""

import base64
import fcntl
import hashlib
import hmac
import http.client
import json
import os
import pty
import re
import secrets
import select
import shutil
import signal
import socket
import sqlite3
import subprocess
import sys
import tempfile
import termios
import time
import uuid
from contextlib import closing, contextmanager
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from cryptography.hazmat.primitives import serialization as ser
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from playwright.sync_api import expect, sync_playwright

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND))
from control import auth, bundle, lab, portal, resign, saas, upgrade, web


class Dialogue:
    def __init__(self, fd):
        self.fd = fd
        self.buf = b""

    def until(self, pattern, timeout=45):
        end = time.monotonic() + timeout
        while time.monotonic() < end:
            hit = re.search(pattern, self.buf)
            if hit:
                self.buf = self.buf[hit.end() :]
                return hit
            if not select.select([self.fd], [], [], 0.2)[0]:
                continue
            try:
                data = os.read(self.fd, 65536)
            except OSError:
                break
            if not data:
                break
            self.buf += data
        # Não imprimir a saída do pseudo-terminal. Ela contém a inscrição TOTP.
        raise AssertionError("Etapa do terminal não confirmada: " + repr(pattern))

    def send(self, value):
        os.write(self.fd, value.encode() + b"\n")


@contextmanager
def start(args):
    master, slave = pty.openpty()
    proc = subprocess.Popen(
        [sys.executable, str(Path(__file__).resolve()), "--terminal", *args],
        cwd=BACKEND,
        stdin=slave,
        stdout=slave,
        stderr=slave,
        start_new_session=True,
    )
    os.close(slave)
    try:
        yield proc, Dialogue(master)
    finally:
        if proc.poll() is None:
            proc.send_signal(signal.SIGINT)
            proc.wait(timeout=35)
        os.close(master)


def check_http(port, host, expected=True):
    with closing(http.client.HTTPConnection("127.0.0.1", port, timeout=3)) as client:
        try:
            client.request("GET", "/", headers={"Host": host + ":" + str(port)})
            response = client.getresponse()
            assert expected and response.status == 200 and response.read()
        except ConnectionRefusedError:
            assert not expected


def runtime(folder, admin, portal, version, backend):
    digest = (folder / "managed/current").resolve().name
    for port, host in [(admin, "127.0.0.1"), (portal, "localhost")]:
        with closing(
            http.client.HTTPConnection("127.0.0.1", port, timeout=5)
        ) as client:
            client.request(
                "GET", "/health/runtime", headers={"Host": host + ":" + str(port)}
            )
            response = client.getresponse()
            assert response.status == 200
            data = json.loads(response.read())
            assert data["ok"] and data["version"] == version
            assert data["sha256"] == digest and data["backend"] is backend


def reject(args):
    res = subprocess.run(
        [sys.executable, "-m", "control.lab", *args],
        cwd=BACKEND,
        check=False,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        timeout=10,
    )
    assert res.returncode != 0


def packages(base):
    releases = base / "releases"
    releases.mkdir()
    source = BACKEND.parent / "releases"
    shutil.copyfile(source / lab.HISTORY, releases / lab.HISTORY)
    if (source / lab.BASE).exists():
        for name in (lab.BASE, lab.PEM):
            shutil.copyfile(source / name, releases / name)
        print("Ensaio com a distribuição 0.3.2 fornecida.", flush=True)
    else:
        sk = Ed25519PrivateKey.generate()
        signing = base / "ephemeral.pem"
        signing.write_bytes(
            sk.private_bytes(
                ser.Encoding.PEM, ser.PrivateFormat.PKCS8, ser.NoEncryption()
            )
        )
        signing.chmod(0o600)
        (releases / lab.PEM).write_bytes(
            sk.public_key().public_bytes(
                ser.Encoding.PEM, ser.PublicFormat.SubjectPublicKeyInfo
            )
        )
        bundle.build(
            BACKEND.parent / "frontend",
            signing,
            releases,
            version="0.3.2",
            minimum="0.0.0",
            notes="Ensaio temporário do iniciador",
            backend=BACKEND / "control",
        )
        print("Ensaio com uma distribuição 0.3.2 temporária.", flush=True)
    print("SHA-256 ensaiado", lab.sha((releases / lab.BASE).read_bytes()), flush=True)
    return releases


def legacy(folder, admin, portal_port, password, *, migrated=True):
    # Reconstitui o layout original usando os dois pacotes públicos, dados e autenticação efêmeros.
    source = BACKEND.parent / "releases"
    (first,) = source.rglob("Gestor-Web-0.2.0.zip")
    source = first.parent
    folder.mkdir(mode=0o700)
    (folder / "queue").mkdir(mode=0o700)
    key = secrets.token_bytes(32)
    (folder / "data.key").write_bytes(key)
    trust = folder / "trust.pem"
    history = json.loads((BACKEND.parent / "releases" / lab.HISTORY).read_text())
    packages = [
        (source / ("Gestor-Web-" + v + ".zip")).read_bytes() for v in ("0.2.0", "0.2.1")
    ]
    pinned = history[lab.sha(packages[0])].encode()
    trust.write_bytes(pinned)
    dbpath = folder / "control.sqlite"
    web.setup(dbpath)
    seed = secrets.token_bytes(20)
    nonce = secrets.token_hex(24)
    with closing(auth.dbopen(dbpath)) as db:
        portal.init(db)
        auth.add(
            db,
            key,
            {
                "username": "test-owner",
                "role": "owner",
                "password": password,
                "seed": base64.b32encode(seed).decode(),
                "otp": auth.totp(seed, auth.now() // 30 - 1),
            },
        )

        def write(action, **data):
            return saas.dispatch(
                db, key, "test-owner", "saas." + action, data, str(uuid.uuid4())
            )["id"]

        write("settings", base_domain="localhost")
        plan = write("plan", name="Plano local", amount_cents=100, duration_days=30)
        write(
            "company",
            name="Empresa local",
            slug="laboratorio",
            email="local@example.org",
            plan_id=plan,
            brand="Marca preservada",
            color="#13579b",
        )
        db.execute("CREATE TABLE lab_identity(nonce TEXT PRIMARY KEY)")
        db.execute("INSERT INTO lab_identity VALUES(?)", (nonce,))
    up = upgrade.Updater(folder / "managed", trust, db_path=dbpath)
    for raw in packages:
        up.install(raw, lab.sha(raw))
    drill = folder / "managed" / "drills" / secrets.token_hex(32)
    drill.parent.mkdir(mode=0o700)
    up.restore_copy(up.backup()["backups"][0], drill)
    lab.write_marker(
        folder, folder, admin, portal_port, lab.sha(packages[0]), lab.sha(pinned), nonce
    )
    if not migrated:
        return seed
    # Reconstitui o marcador da transição anterior, inclusive o nome antigo preservado.
    old_marker = (folder / "lab.json").read_bytes()
    (folder / "lab-anterior.json").write_bytes(old_marker)
    (package,) = (BACKEND.parent / "releases").rglob("GESTOR-XUI-UPGRADE-0.2.2.zip")
    raw = package.read_bytes()
    previous = history[lab.sha(raw)].encode()
    prior_pins = lab.canonical(
        {h: pem for h, pem in history.items() if h != lab.sha(raw)}
    )
    data = dict(
        json.loads(old_marker)["data"],
        previous_public=lab.sha(pinned),
        public=lab.sha(previous),
        history=lab.sha(prior_pins),
        approved_package=lab.sha(raw),
    )
    trust, pins = lab.trust_files(folder, data)
    lab.retain(trust, previous)
    lab.retain(pins, prior_pins)
    tag = hmac.digest(key, lab.canonical(data), "sha256").hex()
    (folder / "lab.json").write_bytes(lab.canonical({"data": data, "tag": tag}))
    lab.set_history(pins)
    try:
        upgrade.Updater(folder / "managed", trust, db_path=dbpath).install(
            raw, lab.sha(raw)
        )
    finally:
        lab.set_history(None)
    return seed


def transition(base, releases, admin, portal_port):
    folder = base / "old"
    password = secrets.token_urlsafe(24)
    seed = legacy(folder, admin, portal_port, password)
    old_marker = (folder / "lab.json").read_bytes()
    key_hash = lab.sha((folder / "data.key").read_bytes())
    origin = lab.origin(admin)
    resume = ["--lab", folder]
    approve = [
        *resume,
        "--releases",
        releases,
        "--aprovar-transicao-032",
        "--key-sha256",
        lab.sha((releases / lab.PEM).read_bytes()),
        "--base-sha256",
        lab.sha((releases / lab.BASE).read_bytes()),
        "--history-sha256",
        lab.sha((releases / lab.HISTORY).read_bytes()),
    ]
    with start(resume) as (_, io):
        io.until("Laboratório pronto • versão 0.2.2".encode())
        assert (folder / "lab.json").read_bytes() == old_marker
    reject([*resume, "--key-sha256", approve[-5]])
    reject([*resume, "--aprovar-transicao-032"])
    for index in (-1, -3, -5):
        bad = approve.copy()
        bad[index] = "0" * 64
        reject(bad)
        assert (folder / "lab.json").read_bytes() == old_marker
    original = (releases / lab.HISTORY).read_bytes()
    (releases / lab.HISTORY).write_bytes(b"{}")
    reject([*approve[:-1], lab.sha(b"{}")])
    (releases / lab.HISTORY).write_bytes(original)
    assert (folder / "lab.json").read_bytes() == old_marker
    # A falha da prova de restauração não pode ativar a nova chave.
    options = SimpleNamespace(
        releases=releases,
        key_sha256=approve[-5],
        base_sha256=approve[-3],
        history_sha256=approve[-1],
        operator_public_key=None,
        package=None,
    )
    with (
        patch.dict(os.environ),
        patch.object(
            upgrade.Updater,
            "restore_copy",
            side_effect=upgrade.UpgradeError("ensaio interrompido"),
        ) as restore,
    ):
        try:
            lab.transition(folder, json.loads(old_marker)["data"], options, "0.2.2")
        except upgrade.UpgradeError:
            pass
        else:
            raise AssertionError("Transição sem restauração confirmada.")
        restore.assert_called_once()
    assert (folder / "lab.json").read_bytes() == old_marker
    with start(approve) as (_, io):
        io.until("Cópia restaurada e verificada".encode())
        io.until("Laboratório pronto • versão 0.2.2".encode())
        assert (
            folder / ("lab-anterior-" + lab.sha(old_marker) + ".json")
        ).read_bytes() == old_marker
        assert (folder / "lab-anterior.json").is_file()
        runtime(folder, admin, portal_port, "0.2.2", False)
        assert lab.sha((folder / "data.key").read_bytes()) == key_hash
        data = json.loads((folder / "lab.json").read_bytes())["data"]
        trust, history = lab.trust_files(folder, data)
        assert (
            lab.sha(trust.read_bytes()) == approve[-5]
            and lab.sha(history.read_bytes()) == approve[-1]
        )
        assert (
            folder / "managed" / "backups" / data["trust_backup"] / "control.sqlite"
        ).is_file()
        assert (folder / "managed" / "current").resolve().name in json.loads(original)
    # A confiança adotada precisa sobreviver à retomada sem parâmetros e sem depender dos arquivos de origem.
    with start(resume) as (_, io):
        io.until("Laboratório pronto • versão 0.2.2".encode())
        with sync_playwright() as pl:
            browser = pl.chromium.launch(
                executable_path=os.environ.get("CHROMIUM"), headless=True
            )
            try:
                page = browser.new_page(service_workers="block")
                page.route(
                    "**/*",
                    lambda r: (
                        r.continue_()
                        if r.request.url.startswith(origin + "/")
                        else r.abort()
                    ),
                )
                page.goto(origin + "/#upgrades")
                page.fill("[name=username]", "test-owner")
                page.fill("[name=password]", password)
                page.fill("[name=otp]", auth.totp(seed, auth.now() // 30))

                def click(label):
                    page.get_by_role("button", name=label, exact=True).first.click()

                click("Entrar")
                page.set_input_files("[name=package]", releases / lab.BASE)
                click("Validar pacote")
                click("Instalar versão")
                click("Confirmar")
                expect(
                    page.get_by_role("button", name="Voltar à versão 0.2.2")
                ).to_be_visible(timeout=30000)
                page.reload()
                expect(
                    page.get_by_role("button", name="Voltar à versão 0.2.2")
                ).to_be_visible(timeout=30000)
            finally:
                browser.close()
    with start(resume) as (_, io):
        io.until("Laboratório pronto • versão 0.3.2".encode())
        check_http(admin, "127.0.0.1")
        check_http(portal_port, "localhost")
        runtime(folder, admin, portal_port, "0.3.2", True)
    assert lab.sha((folder / "data.key").read_bytes()) == key_hash
    with closing(auth.dbopen(folder / "control.sqlite")) as db:
        c = saas.company(db, db.execute("SELECT id FROM saas_companies").fetchone()[0])
        assert c["brand"] == "Marca preservada" and c["color"] == "#13579b"
    history.chmod(0o600)
    history.write_bytes(b"{}")
    reject(resume)
    history.write_bytes(original)
    lab.set_history(history)
    try:
        up = upgrade.Updater(
            folder / "managed", trust, db_path=folder / "control.sqlite", backend=True
        )
        # Simula interrupção após trocar current e antes de confirmar o catálogo.
        old_digest = (folder / "managed/current").resolve().name
        prior = next(
            path
            for path in up.archives.glob("*.zip")
            if up._load(path.stem)[0]["version"] == "0.2.2"
        )
        with closing(sqlite3.connect(up.catalog)) as db, db:
            db.execute("UPDATE state SET pending=?", (prior.stem,))
        up._pause()
        up._switch(prior.stem)
        (up.root / (".switch-" + uuid.uuid4().hex)).symlink_to("releases/" + prior.stem)
        with start(resume) as (_, io):
            io.until("Versão anterior recuperada".encode())
            io.until("Laboratório pronto • versão 0.3.2".encode())
            runtime(folder, admin, portal_port, "0.3.2", True)
            assert up.status()["sha256"] == old_digest and not up.status()["pending"]
        assert up.rollback()["version"] == "0.2.2"
    finally:
        lab.set_history(None)
    with start(resume) as (_, io):
        io.until("Laboratório pronto • versão 0.2.2".encode())
        runtime(folder, admin, portal_port, "0.2.2", False)


def operator(base, folder, releases, admin, portal):
    # Chaves efêmeras exclusivas deste ensaio. Nenhuma chave da distribuição é necessária.
    key = Ed25519PrivateKey.generate()
    private = base / "signing.pem"
    private.write_bytes(
        key.private_bytes(ser.Encoding.PEM, ser.PrivateFormat.PKCS8, ser.NoEncryption())
    )
    public = base / "operator.pem"
    public.write_bytes(lab.pem(key.public_key()))
    signed = base / "operator.zip"
    original = releases / lab.BASE
    old_hash = lab.sha(original.read_bytes())
    resign.resign(
        original,
        releases / lab.PEM,
        old_hash,
        private,
        public,
        signed,
        allow_backend=True,
    )
    options = [
        "--operator-public-key",
        public,
        "--package",
        signed,
        "--key-sha256",
        lab.sha(public.read_bytes()),
        "--base-sha256",
        lab.sha(signed.read_bytes()),
    ]
    resume = ["--lab", folder]
    pins = (releases / lab.HISTORY).read_bytes()
    approve = [
        *resume,
        "--releases",
        releases,
        "--aprovar-transicao-032",
        "--history-sha256",
        lab.sha(pins),
    ]
    reject([*resume, *options])
    reject([*approve, *options[:2]])
    marker = (folder / "lab.json").read_bytes()
    manifest, payload = upgrade._verify(signed.read_bytes(), key.public_key())
    raw = upgrade._json({**manifest, "notes": "Manifesto diferente"})
    other = base / "other.zip"
    other.write_bytes(upgrade._zip(raw, key.sign(raw), payload))
    reject([*approve, *options[:3], other, *options[4:-1], lab.sha(other.read_bytes())])
    assert (folder / "lab.json").read_bytes() == marker
    with start([*approve, *options]) as (_, io):
        io.until("Laboratório pronto • versão 0.3.2".encode())
        runtime(folder, admin, portal, "0.3.2", True)
    assert (releases / lab.HISTORY).read_bytes() == pins
    data = json.loads((folder / "lab.json").read_bytes())["data"]
    trust, history = lab.trust_files(folder, data)
    assert (
        json.loads(history.read_bytes())[old_hash].encode()
        == (releases / lab.PEM).read_bytes()
    )
    assert data["approved_history"] == lab.sha(pins)
    # Uma versão superior assinada pela chave estável deve voltar à versão anterior fixada.
    raw = upgrade._json(
        {**manifest, "version": "0.3.3", "minimum": "0.3.2", "notes": "Ensaio isolado"}
    )
    future = upgrade._zip(raw, key.sign(raw), payload)
    lab.set_history(history)
    try:
        up = upgrade.Updater(
            folder / "managed", trust, db_path=folder / "control.sqlite", backend=True
        )
        assert up.install(future, lab.sha(future))["version"] == "0.3.3"
        assert (
            up.restore_copy(data["trust_backup"], base / "drill")["version"] == "0.3.2"
        )
        with start(resume) as (_, io):
            io.until("Laboratório pronto • versão 0.3.3".encode())
            runtime(folder, admin, portal, "0.3.3", True)
        assert up.rollback()["sha256"] == old_hash
    finally:
        lab.set_history(None)
    with start(resume) as (_, io):
        io.until("Laboratório pronto • versão 0.3.2".encode())
        runtime(folder, admin, portal, "0.3.2", True)
    fresh = base / "operator-new"
    with start(
        [
            "--lab",
            fresh,
            "--admin-port",
            str(admin),
            "--portal-port",
            str(portal),
            *options,
        ]
    ) as (_, io):
        register(io, secrets.token_urlsafe(24))
        runtime(fresh, admin, portal, "0.3.2", True)
        assert (fresh / "managed/current").resolve().name == lab.sha(
            signed.read_bytes()
        )

    direct = base / "operator-old"
    legacy(direct, admin, portal, secrets.token_urlsafe(24), migrated=False)
    with start(["--lab", direct, *approve[2:], *options]) as (_, io):
        io.until("Laboratório pronto • versão 0.2.1".encode())
        runtime(direct, admin, portal, "0.2.1", False)
    data = json.loads((direct / "lab.json").read_bytes())["data"]
    trust, history = lab.trust_files(direct, data)
    lab.set_history(history)
    try:
        up = upgrade.Updater(
            direct / "managed", trust, db_path=direct / "control.sqlite", backend=True
        )
        try:
            up.preview(original.read_bytes())
        except upgrade.UpgradeError:
            pass
        else:
            raise AssertionError("Uma importação nova exige a assinatura do operador.")
        assert (
            up.install(signed.read_bytes(), lab.sha(signed.read_bytes()))["version"]
            == "0.3.2"
        )
        assert up.rollback()["version"] == "0.2.1"
    finally:
        lab.set_history(None)


def register(io, password):
    io.until(b"Superadmin > ")
    io.send("test-owner")
    seed = base64.b32decode(io.until(rb"\b([A-Z2-7]{32})\b")[1])
    io.until(b"Senha administrativa: ")
    io.send(password)
    io.until(b"Repita a senha: ")
    io.send(password)
    io.until("Código atual: ".encode())
    io.send(auth.totp(seed, auth.now() // 30 - 1))
    io.until("Laboratório pronto • versão 0.3.2".encode())
    return seed


def run(base):
    os.umask(0o077)
    lab.set_history(None)
    folder = base / "lab"
    releases = packages(base)
    trust = releases / lab.PEM
    keyhash = hashlib.sha256(trust.read_bytes()).hexdigest()
    digest = hashlib.sha256((releases / lab.BASE).read_bytes()).hexdigest()
    password = secrets.token_urlsafe(24)
    with socket.socket() as a, socket.socket() as p:
        a.bind(("127.0.0.1", 0))
        p.bind(("127.0.0.1", 0))
        admin, portal = a.getsockname()[1], p.getsockname()[1]
    boot = [
        "--lab",
        folder,
        "--releases",
        releases,
        "--admin-port",
        str(admin),
        "--portal-port",
        str(portal),
    ]
    for key, base_hash in [("0" * 64, digest), (keyhash, "0" * 64)]:
        with start([*boot, "--key-sha256", key, "--base-sha256", base_hash]) as (
            proc,
            io,
        ):
            assert proc.wait(timeout=10) != 0
        assert not folder.exists()

    original = trust.read_bytes()
    other_key = (
        Ed25519PrivateKey.generate()
        .public_key()
        .public_bytes(ser.Encoding.PEM, ser.PublicFormat.SubjectPublicKeyInfo)
    )
    trust.write_bytes(other_key)
    with start(
        [
            *boot,
            "--key-sha256",
            hashlib.sha256(other_key).hexdigest(),
            "--base-sha256",
            digest,
        ]
    ) as (proc, io):
        assert proc.wait(timeout=10) != 0
    trust.write_bytes(original)
    assert not folder.exists()
    with start(boot) as (proc, io):
        io.until(b"PEM > ")
        io.send(keyhash)
        io.until(b"0.3.2 > ")
        io.send(digest)
        seed = register(io, password)
        runtime(folder, admin, portal, "0.3.2", True)
        check_http(admin, "127.0.0.1")
        check_http(portal, "localhost")
        reject(["--lab", folder])
        with closing(sqlite3.connect(folder / "control.sqlite")) as db:
            assert db.execute("SELECT COUNT(*) FROM saas_companies").fetchone() == (0,)
            assert db.execute("SELECT COUNT(*) FROM saas_plans").fetchone() == (0,)
        with sync_playwright() as pl:
            browser = pl.chromium.launch(
                executable_path=os.environ.get("CHROMIUM"), headless=True
            )
            try:
                page = browser.new_page(service_workers="block")
                origin = lab.origin(admin)
                page.route(
                    "**/*",
                    lambda r: (
                        r.continue_()
                        if r.request.url.startswith(origin + "/")
                        else r.abort()
                    ),
                )
                page.goto(origin + "/#upgrades")
                page.fill("[name=username]", "test-owner")
                page.fill("[name=password]", password)
                page.fill("[name=otp]", auth.totp(seed, auth.now() // 30))

                def click(label):
                    page.get_by_role("button", name=label, exact=True).first.click()

                click("Entrar")
                expect(
                    page.get_by_role("heading", name="Central de upgrades")
                ).to_be_visible()
                expect(page.locator("[name=package]")).to_be_visible()
                assert (folder / "managed" / "current").resolve().name == digest
            finally:
                browser.close()
    assert proc.returncode == 0
    check_http(admin, "127.0.0.1", False)
    check_http(portal, "localhost", False)
    with start(["--lab", folder]) as (proc, io):
        io.until("Laboratório pronto • versão 0.3.2".encode())
        check_http(admin, "127.0.0.1")
        check_http(portal, "localhost")
        proc.terminate()
        assert proc.wait(timeout=30) == 0
    check_http(admin, "127.0.0.1", False)
    check_http(portal, "localhost", False)

    with socket.socket() as occupied:
        occupied.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        occupied.bind(("127.0.0.1", admin))
        occupied.listen()
        reject(["--lab", folder])
        assert occupied.getsockname()[1] == admin
    other = base / "unrelated"
    other.mkdir()
    reject(["--lab", other])
    assert not list(other.iterdir())
    alias = base / "alias"
    alias.symlink_to(folder, target_is_directory=True)
    reject(["--lab", alias])
    operator(base, folder, releases, admin, portal)
    (folder / "lab.json").write_bytes(b"{}")
    reject(["--lab", folder])
    transition(base, releases, admin, portal)
    print(
        "Laboratório OK • criação 0.3.2, MFA, retomada 0.2.2, transições de assinatura, chave própria, restauração, upgrade pelo navegador, APIs, marca preservada, recuperação e reversão"
    )


if __name__ == "__main__":
    if sys.argv[1:2] == ["--terminal"]:
        fcntl.ioctl(0, termios.TIOCSCTTY, 0)
        os.execv(sys.executable, [sys.executable, "-m", "control.lab", *sys.argv[2:]])
    with tempfile.TemporaryDirectory() as temp:
        run(Path(temp))
