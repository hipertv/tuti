"""Cadastro no domínio base e acesso por subdomínio em loopback com Chromium."""

import os
import re
import secrets
import socket
import sys
import tempfile
from contextlib import closing
from pathlib import Path
from unittest.mock import patch
from urllib.parse import urlsplit

from playwright.sync_api import expect, sync_playwright

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend"))
from control import auth, mount, notify, portal, web
from test_mount import server, setup


def run(root, sock):
    sock.bind(("127.0.0.1", 0))
    port = sock.getsockname()[1]
    origin = f"http://localhost:{port}"
    target = f"http://time-um-2.localhost:{port}/"
    db, key, password, seed = setup(root, "localhost")
    admin = web.app_for(db, key, origin, root, root / "queue")
    company = portal.app_for(db, key, origin, ROOT / "frontend/portal/dist")
    mailbox = []
    with (
        patch.dict(os.environ, GESTOR_PATH_MODE="YES", GESTOR_PORTAL_ORIGIN=origin),
        patch.object(notify, "enabled", return_value=True),
        patch.object(notify, "send", side_effect=lambda *a: mailbox.append(a[-1])),
        server(admin) as a,
        server(company) as b,
        sync_playwright() as p,
    ):
        mounted = mount.app_for(origin, a, b)

        async def gateway(scope, receive, send):
            host = dict(scope["headers"])[b"host"].split(b":")[0]
            app = mounted if host == b"localhost" else company
            await app(scope, receive, send)

        with server(gateway, sock):
            browser = p.chromium.launch(executable_path=os.environ.get("CHROMIUM"))
            try:
                page = browser.new_page(service_workers="block")
                page.set_default_timeout(10000)

                def local(route):
                    u = urlsplit(route.request.url)
                    if u.port == port and u.hostname in (
                        "localhost",
                        "time-um-2.localhost",
                    ):
                        return route.continue_()
                    return route.abort()

                page.route("**/*", local)

                def fill(name, value):
                    page.locator(f"input[name={name}]").fill(value)

                def click(name):
                    page.get_by_role("button", name=name, exact=True).click()

                page.goto(origin + mount.ADMIN)
                fill("username", "operador")
                fill("password", password)
                fill("otp", auth.totp(seed, auth.now() // 30))
                click("Entrar")
                page.locator('nav a[href="/gestor-admin/#configuracoes"]').click()
                preference = page.locator("[name=prefer_subdomains]")
                expect(preference).not_to_be_checked()
                preference.click()
                page.locator("[name=reserved_subdomains]").fill("intranet")
                click("Salvar configurações")
                page.get_by_text("Configurações salvas.", exact=True).wait_for()
                page.reload()
                expect(preference).to_be_checked()
                expect(page.locator("[name=reserved_subdomains]")).to_have_value(
                    "intranet"
                )
                page.set_viewport_size({"width": 390, "height": 844})
                page.goto(origin + mount.PORTAL)
                click("Escolher plano")
                fill("name", "São João")
                status = page.locator("#address-result")
                expect(status).to_contain_text(f"http://sao-joao.localhost:{port}/")
                fill("slug", "intranet")
                expect(status).to_contain_text("reservado")
                fill("slug", "time-um")
                click("Usar sugestão")
                expect(page.locator("input[name=slug]")).to_have_value("time-um-2")
                expect(status).to_contain_text(target)
                assert page.evaluate(
                    "document.documentElement.scrollWidth<=innerWidth+1"
                )
                fill("responsible", "Titular")
                fill("email", "cadastro@example.test")
                fill("username", "novotitular")
                pw = secrets.token_urlsafe(24)
                page.locator("input[autocomplete=new-password]").fill(pw)
                click("Solicitar código de confirmação")
                page.locator("input[name=otp]").wait_for()
                fill("otp", re.search(r"\b[0-9]{6}\b", mailbox[-1])[0])
                click("Confirmar código")
                link = page.get_by_role("link", name="Ir ao painel")
                expect(link).to_have_attribute("href", target)
                assert target in mailbox[-1]
                link.click()
                page.wait_for_url(target)
                fill("username", "novotitular")
                fill("password", pw)
                click("Entrar")
                page.get_by_role("heading", name="Dashboard", exact=True).wait_for()
                print(
                    "OK · subdomínio em localhost, opção no Superadmin, reserva, sugestão, confirmação e entrada no painel a 390 px"
                )
            finally:
                browser.close()


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as temp, closing(socket.socket()) as sock:
        run(Path(temp), sock)
