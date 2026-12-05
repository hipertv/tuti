"""Teste Chromium do Superadmin por caminho, sem publicação ou conexões externas."""

import os
import socket
import sys
import tempfile
from contextlib import closing
from pathlib import Path
from unittest.mock import patch
from urllib.parse import urlsplit

from playwright.sync_api import expect, sync_playwright

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent), str(HERE)]
from control import auth, mount, web
from test_mount import server, setup


def run(root, sock):
    sock.bind(("127.0.0.1", 0))
    port = sock.getsockname()[1]
    origin = f"http://localhost:{port}"
    db, key, password, seed = setup(root, "localhost")
    admin = web.app_for(db, key, origin, root, root / "queue")
    with (
        server(admin) as inner,
        server(mount.app_for(origin, inner, 19372 if inner != 19372 else 19374), sock),
        sync_playwright() as p,
    ):
        browser = p.chromium.launch(
            executable_path=os.environ.get("CHROMIUM"), headless=True
        )
        try:
            context = browser.new_context(service_workers="block")
            page = context.new_page()
            blocked = []

            def scope(route):
                url = route.request.url
                if url == origin + "/gestor-admin" or url.startswith(
                    origin + mount.ADMIN
                ):
                    route.continue_()
                else:
                    blocked.append(urlsplit(url).path)
                    route.abort()

            page.route("**/*", scope)
            page.goto(origin + "/gestor-admin")
            assert page.url == origin + mount.ADMIN
            page.fill("[name=username]", "operador")
            page.fill("[name=password]", password)
            page.fill("[name=otp]", auth.totp(seed, auth.now() // 30))
            page.get_by_role("button", name="Entrar", exact=True).click()
            page.locator('nav a[href="/gestor-admin/#empresas"]').click()
            expect(page.locator("main")).to_contain_text("Empresa time-um")
            expect(page.locator("main")).to_contain_text(
                "/gestor-saas/empresa/time-um/"
            )
            assert page.url == origin + mount.ADMIN + "#empresas"
            assert all(
                c["path"] == mount.ADMIN and c["httpOnly"] for c in context.cookies()
            )
            page.reload()
            expect(page.locator("main")).to_contain_text("Empresa time-dois")
            page.get_by_role("button", name="Sair", exact=True).click()
            expect(page.locator("[name=username]")).to_be_visible()
            assert not context.cookies()
            assert not blocked
        finally:
            browser.close()


if __name__ == "__main__":
    with (
        tempfile.TemporaryDirectory() as temp,
        closing(socket.socket()) as sock,
        patch.dict(os.environ, GESTOR_PATH_MODE="YES"),
    ):
        run(Path(temp), sock)
    print(
        "Superadmin por caminho confirmado em Chromium. Login, empresas, endereços, retomada e saída."
    )
