"""Pedidos 0.3.2 em Chromium e API local, sem contato com o provedor."""

import contextlib
import os
import secrets
import shutil
import socket
import tempfile
import threading
import time
from pathlib import Path

import uvicorn
from playwright.sync_api import expect, sync_playwright

from browser_022_admin import BACKEND, seed_db
from control import auth, web


def exercise(page, origin, role, credentials, db_path):
    failures = []
    page.on("pageerror", lambda exc: failures.append(type(exc).__name__))

    def local(route):
        req = route.request
        if not req.url.startswith(origin + "/") or req.url.endswith(
            "/api/payment.reconcile"
        ):
            failures.append("Saída externa ou conciliação inesperada.")
            route.abort()
            return
        route.continue_()

    page.route("**/*", local)

    def field(name):
        return page.locator('[name="' + name + '"]')

    def button(name):
        return page.get_by_role("button", name=name, exact=True)

    page.set_default_timeout(8000)
    page.goto(origin + "/#pedidos")
    password, seed = credentials
    field("username").fill("test-" + role)
    field("password").fill(password)
    field("otp").fill(auth.totp(seed, auth.now() // 30))
    button("Entrar").click()
    body = page.locator("main")
    rows = body.locator("tbody tr")
    expect(body).to_contain_text("201 pedidos · Página 1 de 11")
    if role == "owner":
        button("Rever pagamento").first.click()
        expect(page.get_by_role("dialog")).to_contain_text("divergências posteriores")
        button("Cancelar").click()
    else:
        expect(button("Rever pagamento")).to_have_count(0)
    button("Ver pendências").click()
    expect(field("order_status")).to_have_value("outstanding")
    expect(field("order_direction")).to_have_value("asc")
    expect(body).to_contain_text("195 pedidos · Página 1 de 10")
    expect(rows.first.locator("td").first).to_have_text("1")
    expect(button("Conciliar")).to_have_count(20 if role == "owner" else 0)
    with page.expect_download() as event:
        button("Exportar totais CSV").click()
    download = event.value
    csv = download.path().read_text(encoding="utf-8-sig")
    download.delete()
    assert csv.splitlines() == [
        "Ambiente;Situação;Pedidos;Valor nominal em centavos",
        "Produção;Pendente;194;22500",
        "Produção;Em revisão;1;10000",
    ]
    page.get_by_role("button", name="Em revisão · 1").click()
    expect(field("order_mode")).to_have_value("live")
    expect(field("order_status")).to_have_value("review")
    expect(rows).to_have_count(1)
    expect(rows).to_contain_text("Revisão manual necessária")
    button("Ver pendências").click()
    button("Próxima página").click()
    expect(body).to_contain_text("Página 2 de 10")
    button("Atualizar dados").click()
    expect(body).to_contain_text("Página 2 de 10")
    expect(field("order_status")).to_have_value("outstanding")
    expect(field("order_mode")).to_have_value("live")
    expect(rows.first.locator("td").first).to_have_text("21")
    assert page.evaluate(
        "document.documentElement.scrollWidth<=document.documentElement.clientWidth"
    )
    if role == "owner":
        # Reduzir a seleção entre duas consultas testa o retorno à última página disponível.
        with contextlib.closing(auth.dbopen(db_path)) as db:
            db.execute("UPDATE portal_orders SET status='paid' WHERE status='pending'")
        button("Atualizar dados").click()
        expect(body).to_contain_text("1 pedido · Página 1 de 1")
        expect(rows).to_have_count(1)
        expect(button("Página anterior")).to_be_disabled()
    assert not failures, failures


def main():
    with tempfile.TemporaryDirectory() as directory, socket.socket() as sock:
        root = Path(directory)
        release = root / "releases" / ("0" * 64)
        shutil.copytree(BACKEND.parent / "frontend" / "superadmin", release)
        (root / "current").symlink_to(release)
        path = root / "control.sqlite"
        key = secrets.token_bytes(32)
        logins, _, _ = seed_db(path, key)
        sock.bind(("127.0.0.1", 0))
        origin = "http://127.0.0.1:" + str(sock.getsockname()[1])
        app = web.app_for(path, key, origin, root, root / "unused.sock")
        server = uvicorn.Server(
            uvicorn.Config(app, log_level="error", access_log=False)
        )
        thread = threading.Thread(
            target=server.run, kwargs={"sockets": [sock]}, daemon=True
        )
        thread.start()
        try:
            for _ in range(100):
                if server.started:
                    break
                time.sleep(0.05)
            assert server.started
            with sync_playwright() as pl:
                browser = pl.chromium.launch(
                    executable_path=os.environ.get("CHROMIUM"), headless=True
                )
                try:
                    for role, width, height in (
                        ("viewer", 375, 812),
                        ("owner", 1360, 900),
                    ):
                        page = browser.new_page(
                            viewport=dict(width=width, height=height)
                        )
                        try:
                            exercise(page, origin, role, logins[role], path)
                            print(
                                f"Pedidos e pendências OK • Chromium {browser.version} • {role} • {width}×{height}"
                            )
                        finally:
                            page.close()
                finally:
                    browser.close()
        finally:
            server.should_exit = True
            thread.join(timeout=5)
            assert not thread.is_alive()


if __name__ == "__main__":
    main()
