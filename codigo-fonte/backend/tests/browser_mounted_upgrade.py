"""Troca completa pelo Superadmin montado, em loopback e sem instalação existente.

Na raiz, com Python 3.12, dependências da central, Playwright e Chromium, execute
    python -B backend/tests/browser_mounted_upgrade.py releases --chrome /caminho/do/chromium

O teste confirma a assinatura de 0.3.2 com a pública fornecida na distribuição.
Essa conferência de consistência pressupõe que o operador já verificou a origem
dos arquivos por outro canal. Uma cópia recebe assinatura efêmera. A versão
seguinte existe apenas no diretório temporário e altera os hashes dos dois
módulos das APIs por meio de comentários, sem modificar o código distribuído.
"""

import argparse
import http.client
import json
import os
import secrets
import socket
import sys
import tempfile
import time
from contextlib import closing
from pathlib import Path
from unittest.mock import patch
from urllib.parse import urlsplit
from zipfile import ZipFile

from cryptography.hazmat.primitives import serialization as pem
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from playwright.sync_api import expect, sync_playwright

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent), str(HERE)]
from browser_full import (
    Release,
    Services,
    button,
    catalog,
    create_account,
    database,
    digest,
)
from control import auth, mount, resign, upgrade
from test_mount import server

BASE = "0.3.2"
NEXT = "0.3.3"


def packages(source, base):
    raw = (source / f"GESTOR-XUI-UPGRADE-{BASE}.zip").read_bytes()
    authority = source / "assinatura-032.pem"
    manifest, files = upgrade._verify(raw, resign._public(authority))
    assert (manifest["version"], manifest["product"], manifest["format"]) == (
        BASE,
        upgrade.FULL,
        3,
    )

    key = Ed25519PrivateKey.generate()
    private, public = base / "sign.pem", base / "verify.pem"
    private.write_bytes(
        key.private_bytes(pem.Encoding.PEM, pem.PrivateFormat.PKCS8, pem.NoEncryption())
    )
    private.chmod(0o600)
    public.write_bytes(
        key.public_key().public_bytes(
            pem.Encoding.PEM, pem.PublicFormat.SubjectPublicKeyInfo
        )
    )
    public.chmod(0o444)
    copy = base / f"GESTOR-XUI-UPGRADE-{BASE}.zip"
    resign.resign(
        source / copy.name,
        authority,
        digest(raw),
        private,
        public,
        copy,
        allow_backend=True,
    )
    assert upgrade._verify(copy.read_bytes(), key.public_key()) == (manifest, files)
    # Só são materializados nomes já conferidos pelo verificador da distribuição.
    www, backend = base / "web", base / "modules"
    for name, data in files.items():
        target = (
            backend / Path(name).name if name.startswith("runtime/") else www / name
        )
        assert target.resolve().is_relative_to(base)
        target.parent.mkdir(parents=True, exist_ok=True)
        if name in ("runtime/web.py", "runtime/portal.py"):
            data += b"\n# Marcador exclusivo da atualizacao local em loopback.\n"
        target.write_bytes(data)
    candidate = upgrade.pack(
        www,
        key,
        NEXT,
        BASE,
        "Ensaio temporário de atualização por caminho.",
        manifest["migrations"],
        backend=backend,
    )
    (base / f"GESTOR-XUI-UPGRADE-{NEXT}.zip").write_bytes(candidate)
    old, new = (Release.read(base, version, True) for version in (BASE, NEXT))
    assert old.sha != digest(raw)
    assert all(new.modules[role] != old.modules[role] for role in ("admin", "portal"))
    return public, old, new, digest(raw)


class MountedServices(Services):
    """As APIs têm portas internas distintas e uma única origem pública."""

    def __init__(self, root, db, key, pub, origin):
        super().__init__(root, db, key, pub)
        self.admin = self.portal = origin

    def healthy(self, role, port, release):
        with closing(http.client.HTTPConnection("127.0.0.1", port, timeout=4)) as conn:
            conn.request(
                "GET", "/health/runtime", headers={"Host": urlsplit(self.admin).netloc}
            )
            response = conn.getresponse()
            return response.status == 200 and json.loads(response.read(4096)) == {
                "ok": True,
                "version": release.version,
                "sha256": release.sha,
                "backend": True,
                "module_sha256": release.modules[role],
            }

    def verify(self, release):
        deadline = time.monotonic() + 30
        while time.monotonic() < deadline:
            assert all(p.poll() is None for p in self.procs.values()), (
                "Um serviço encerrou durante o ensaio."
            )
            try:
                if (
                    self.queue.is_dir()
                    and self.healthy("admin", self.admin_port, release)
                    and self.healthy("portal", self.portal_port, release)
                ):
                    return
            except (OSError, http.client.HTTPException, ValueError):
                pass
            time.sleep(0.1)
        raise AssertionError(
            "As duas APIs não confirmaram os módulos da versão " + release.version
        )


class Observe:
    """Registra só caminhos GET bem-sucedidos do adaptador ASGI real."""

    def __init__(self, app):
        self.app = app
        self.paths = set()

    async def __call__(self, scope, receive, send):
        async def record(event):
            if (
                scope.get("method") == "GET"
                and event["type"] == "http.response.start"
                and event["status"] == 200
            ):
                self.paths.add(scope["path"])
            await send(event)

        await self.app(scope, receive, record)

    def check_worker(self, release):
        # Conferir antes de recarregar a aba. Nenhum GET do navegador deve ser
        # necessário para obter os assets da versão promovida nesta verificação.
        prefix = mount.ADMIN + "releases/" + release.sha + "/"
        expected = {mount.ADMIN, prefix + "app.js", prefix + "styles.css", mount.PORTAL}
        with ZipFile(release.archive) as z:
            for path in z.namelist():
                if (
                    path.startswith("public/portal/")
                    and path != "public/portal/index.html"
                ):
                    expected.add(mount.PORTAL + path.removeprefix("public/portal/"))
        assert any(path.startswith(mount.PORTAL + "assets/") for path in expected)
        assert expected <= self.paths, (
            "Sonda montada incompleta",
            expected - self.paths,
        )


def exercise(page, services, observer, up, old, new, seed, password, after_install=None):
    failures = []
    root = services.admin + mount.ADMIN
    page.on("pageerror", lambda err: failures.append(type(err).__name__))
    page.set_default_timeout(20000)

    def local(route):
        if route.request.url.startswith(root):
            route.continue_()
        else:
            failures.append("Requisição fora do Superadmin montado")
            route.abort()

    page.route("**/*", local)
    page.goto(root + "#upgrades")
    page.fill("[name=username]", "ensaio")
    page.fill("[name=password]", password)
    page.fill("[name=otp]", auth.totp(seed, auth.now() // 30))
    button(page, "Entrar").click()

    def current(release):
        expect(page.locator("[name=package]")).to_be_visible()
        assert page.url == root + "#upgrades"
        assert (
            page.evaluate("document.baseURI") == root + "releases/" + release.sha + "/"
        )
        assert page.evaluate(
            "Array.from(document.styleSheets).some(s=>s.href===new URL('styles.css', document.baseURI).href)"
        )
        expect(page.locator("main")).to_contain_text(release.sha)
        cookies = page.context.cookies()
        assert cookies and all(
            c["httpOnly"] and c["path"] == mount.ADMIN for c in cookies
        )
        services.verify(release)
        database(services.db, True)
        status = catalog(up, release)
        assert status["backend_active"]
        return status

    def confirm(action):
        observer.paths.clear()
        with page.expect_response(
            root + "api/upgrade." + action, timeout=60000
        ) as result:
            button(page, "Confirmar").click()
        assert result.value.ok, "O serviço recusou a operação " + action

    initial = current(old)
    page.set_input_files("[name=package]", new.archive)
    page.fill("[name=expected_sha256]", new.sha)
    with page.expect_response(root + "api/upgrade.preview") as preview:
        button(page, "Validar pacote").click()
    assert preview.value.ok
    button(page, "Instalar versão").click()
    expect(page.locator("dialog[open]")).to_contain_text(new.sha)
    confirm("install")
    back = button(page, "Voltar à versão " + old.version)
    expect(back).to_be_visible(timeout=45000)
    observer.check_worker(new)
    services.verify(new)
    button(page, "Reabrir versão ativa").click()
    active = current(new)
    assert (
        active["previous"] == old.version
        and active["backups"][1:] == initial["backups"]
    )
    if after_install:
        after_install(page, root, services, seed, password)
        current(new)
    back.click()
    expect(page.locator("dialog[open]")).to_contain_text(NEXT + " → " + BASE)
    confirm("rollback")
    expect(page.locator("main")).to_contain_text("Versão alterada.", timeout=45000)
    observer.check_worker(old)
    services.verify(old)
    button(page, "Reabrir versão ativa").click()
    final = current(old)
    assert final["backups"][1:] == active["backups"]
    button(page, "Sair").click()
    expect(page.locator("[name=username]")).to_be_visible()
    assert not failures, failures


def run(source, chrome):
    if os.geteuid() == 0:
        raise RuntimeError("Execute com conta comum.")
    clean = {k: v for k, v in os.environ.items() if not k.startswith("GESTOR_")}
    clean["PYTHONDONTWRITEBYTECODE"] = "1"
    with (
        patch.dict(os.environ, clean, clear=True),
        tempfile.TemporaryDirectory() as tmp,
        closing(socket.socket()) as sock,
    ):
        base = Path(tmp)
        public, old, new, original = packages(source, base)
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
        origin = f"http://localhost:{port}"
        root, db, key = base / "managed", base / "control.sqlite", base / "data.key"
        key.write_bytes(secrets.token_bytes(32))
        key.chmod(0o600)
        seed, password = create_account(db, key.read_bytes())
        up = upgrade.Updater(root, public, db_path=db, backend=True)
        up.install(old.archive.read_bytes(), old.sha)
        services = MountedServices(root, db, key, public, origin)
        observer = Observe(
            mount.app_for(origin, services.admin_port, services.portal_port)
        )
        os.environ.update(
            GESTOR_RUNTIME_KEY=str(public),
            GESTOR_PATH_MODE="YES",
            GESTOR_PORTAL_ORIGIN=origin,
            GESTOR_MOUNT_PORT=str(port),
        )
        with server(observer, sock), services.running(old), sync_playwright() as pl:
            browser = pl.chromium.launch(executable_path=chrome, headless=True)
            try:
                page = browser.new_page(
                    service_workers="block", viewport={"width": 1360, "height": 900}
                )
                exercise(page, services, observer, up, old, new, seed, password)
                print(
                    "OK • Chromium",
                    browser.version,
                    "• /gestor-admin/ • 0.3.2 → 0.3.3 de ensaio → 0.3.2 • duas APIs, sondas montadas e backups",
                )
            finally:
                browser.close()
        assert digest((source / old.archive.name).read_bytes()) == original


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "packages", type=Path, nargs="?", default=HERE.parents[1] / "releases"
    )
    parser.add_argument("--chrome", default=os.environ.get("CHROMIUM"))
    args = parser.parse_args()
    run(args.packages.resolve(), args.chrome)
