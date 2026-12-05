"""Portal por caminho em localhost, sem DNS, cadastro externo ou mensagens reais.

Execute na raiz do projeto com python backend/tests/browser_portal_paths.py.
Requer o build do portal, dependências Python, Playwright e Chromium.
"""

import io
import os
import re
import secrets
import socket
import sys
import tempfile
import threading
import time
import uuid
from contextlib import closing, contextmanager
from pathlib import Path
from unittest.mock import patch
from urllib.parse import urlsplit

import uvicorn
from PIL import Image
from playwright.sync_api import expect, sync_playwright

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND))
from control import auth, invites, mount, portal, saas


@contextmanager
def listen():
    with closing(socket.socket()) as sock:
        sock.bind(("127.0.0.1", 0))
        yield sock, sock.getsockname()[1]


@contextmanager
def serve(app, sock):
    config = uvicorn.Config(
        app,
        access_log=False,
        log_level="error",
        proxy_headers=False,
        server_header=False,
    )
    server = uvicorn.Server(config)
    thread = threading.Thread(
        target=server.run, kwargs={"sockets": [sock]}, daemon=True
    )
    thread.start()
    try:
        for _ in range(200):
            if server.started:
                break
            time.sleep(0.05)
        assert server.started
        yield
    finally:
        server.should_exit = True
        thread.join(10)
        assert not thread.is_alive()


def setup(db, key):
    auth.init(db)
    saas.init(db)
    portal.init(db)

    def write(action, values):
        return saas.dispatch(
            db, key, "ensaio", "saas." + action, values, str(uuid.uuid4())
        )

    write("settings", {"base_domain": "localhost"})
    plan = write(
        "plan", {"name": "Plano local", "amount_cents": 1000, "duration_days": 30}
    )["id"]
    return write(
        "company",
        {
            "name": "Empresa convidada",
            "email": "convite@example.test",
            "slug": "convidada",
            "plan_id": plan,
        },
    )["id"]


def exercise(page, origin, path, key, mailbox, invited):
    base = origin + "/gestor-saas/"
    first = base + "empresa/carteira/"
    second = base + "empresa/convidada/"
    errors = []
    requests = set()
    page.set_default_timeout(14000)
    page.on("pageerror", lambda e: errors.append(type(e).__name__))

    def local(route):
        url = route.request.url
        if not url.startswith(base):
            errors.append("Destino fora do portal montado")
            return route.abort()
        requests.add(urlsplit(url).path)
        return route.continue_()

    page.route("**/*", local)

    def button(name):
        return page.get_by_role("button", name=name, exact=True)

    def fill(name, value):
        page.locator(f"input[name={name}]").fill(value)

    def code():
        return re.search(r"(?<!\d)\d{6}(?!\d)", mailbox[-1])[0]

    def login(name, password):
        fill("username", name)
        fill("password", password)
        button("Entrar").click()

    def landing():
        page.get_by_role("heading", name="Dashboard", exact=True).wait_for()
        assert page.evaluate("document.documentElement.scrollWidth<=innerWidth+1")

    page.goto(base)
    button("Escolher plano").click()
    fill("name", "Empresa da carteira")
    fill("responsible", "Responsável do ensaio")
    fill("email", "carteira@example.test")
    fill("username", "titular01")
    fill("slug", "carteira")
    password = secrets.token_urlsafe(24)
    page.locator("input[autocomplete=new-password]").fill(password)
    button("Solicitar código de confirmação").click()
    page.locator("input[name=otp]").wait_for()
    fill("otp", code())
    button("Confirmar código").click()
    link = page.get_by_role("link", name="Ir ao painel")
    expect(link).to_have_attribute("href", first)

    # O login comercial também deve apontar para a URL por empresa.
    page.goto(base + "?retorno=1")
    login("titular01", password)
    expect(link).to_have_attribute("href", first)
    link.click()
    login("titular01", password)
    landing()
    page.goto(first + "#perfil")
    page.get_by_text(
        urlsplit(origin).netloc + "/gestor-saas/empresa/carteira/", exact=True
    ).wait_for()
    image = io.BytesIO()
    Image.new("RGB", (90, 90), "navy").save(image, format="PNG")
    page.get_by_label("Logotipo público").set_input_files(
        {"name": "icone.png", "mimeType": "image/png", "buffer": image.getvalue()}
    )
    button("Salvar identidade").click()
    page.get_by_text("Identidade atualizada.", exact=True).wait_for()
    mark = page.get_by_alt_text("Logotipo da empresa")
    mark.wait_for()
    assert mark.evaluate("async i=>{await i.decode(); return i.naturalWidth>0}")
    page.reload()
    mark.wait_for()

    with closing(auth.dbopen(path)) as db:
        assert invites.invite(db, key, invited, "ensaio", str(uuid.uuid4()))["sent"]
    invitation = mailbox[-1].splitlines()[-1]
    assert invitation.startswith(second + "#convite=")
    page.goto(invitation)
    page.get_by_role("heading", name="Aceitar convite").wait_for()
    assert page.url == second
    page.get_by_label("Nome do responsável").fill("Responsável do convite")
    page.locator("input[autocomplete=username]").fill("titular02")
    other = secrets.token_urlsafe(24)
    page.locator("input[autocomplete=new-password]").fill(other)
    button("Receber código por e-mail").click()
    field = page.get_by_label("Código de seis dígitos")
    field.wait_for()
    field.fill(code())
    button("Confirmar titularidade").click()
    button("Entrar no painel").click()
    button("Entrar").wait_for()
    assert page.url == second
    login("titular02", other)
    landing()
    page.goto(second + "#perfil")
    page.get_by_text("Empresa convidada", exact=True).first.wait_for()
    expect(mark).to_have_count(0)
    button("Sair").click()
    button("Entrar").wait_for()
    # A saída da segunda empresa deve preservar o acesso da primeira.
    page.goto(first + "#perfil")
    mark.wait_for()
    button("Sair").click()
    button("Entrar").wait_for()
    for stem in ("", "empresa/carteira/", "empresa/convidada/"):
        prefix = "/gestor-saas/" + stem
        assert prefix + "api/catalog" in requests
        assert prefix + "api/login" in requests
        assert any(
            p.startswith(prefix + "assets/") and p.endswith(".js") for p in requests
        )
        assert any(
            p.startswith(prefix + "assets/") and p.endswith(".css") for p in requests
        )
    assert "/gestor-saas/empresa/convidada/api/accept" in requests
    assert any(p.startswith("/gestor-saas/empresa/carteira/marca/") for p in requests)
    assert not errors, errors


def main():
    root = BACKEND.parent / "frontend" / "portal" / "dist"
    assert (root / "index.html").is_file()
    with (
        tempfile.TemporaryDirectory() as tmp,
        listen() as (front, port),
        listen() as (internal, portal_port),
        listen() as (_, unused),
    ):
        origin = f"http://localhost:{port}"
        path = Path(tmp) / "control.sqlite"
        key = secrets.token_bytes(32)
        mailbox = []
        env = {k: v for k, v in os.environ.items() if not k.startswith("GESTOR_")}
        env.update(GESTOR_PATH_MODE="YES", GESTOR_PORTAL_ORIGIN=origin)
        with (
            patch.dict(os.environ, env, clear=True),
            patch.object(portal.notify, "enabled", return_value=True),
            patch.object(
                portal.notify, "send", side_effect=lambda *a: mailbox.append(a[-1])
            ),
        ):
            with closing(auth.dbopen(path)) as db:
                invited = setup(db, key)
            with (
                serve(portal.app_for(path, key, origin, root), internal),
                serve(
                    mount.app_for(origin, admin_port=unused, portal_port=portal_port),
                    front,
                ),
                sync_playwright() as pw,
            ):
                browser = pw.chromium.launch(
                    executable_path=os.environ.get("CHROMIUM") or None
                )
                try:
                    page = browser.new_page(
                        viewport={"width": 390, "height": 844}, service_workers="block"
                    )
                    exercise(page, origin, path, key, mailbox, invited)
                finally:
                    browser.close()
    print(
        "OK · portal montado, cadastro, redirecionamento, marca, convite e duas empresas no mesmo navegador"
    )


if __name__ == "__main__":
    main()
