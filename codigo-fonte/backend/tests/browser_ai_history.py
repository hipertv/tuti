"""Histórico de IA no Superadmin local com navegador, API e SQLite temporário."""

import contextlib
import os
import secrets
import shutil
import socket
import tempfile
import threading
import time
from datetime import datetime
from pathlib import Path

import uvicorn
from browser_022_admin import BACKEND, BR, seed_db
from control import auth, web
from playwright.sync_api import expect, sync_playwright


def populate(path, key):
    credentials, tenants, _ = seed_db(path, key)
    with contextlib.closing(auth.dbopen(path)) as db:
        samples = [
            ("alfa", "1998-01", "gemini", "answered", 0),
            ("alfa", "1998-01", "gemini", "answered", None),
            ("beta", "1998-01", "openai", "reserved", None),
            ("alfa", "1998-02", "deepseek", "uncertain", 17),
        ]
        samples.extend(
            ("beta", f"{year}-01", "openai", "answered", 1)
            for year in range(2000, 2021)
        )
        for index, (tenant, month, provider, status, tokens) in enumerate(samples):
            at = int(datetime.fromisoformat(month + "-15T12:00:00Z").timestamp())
            db.execute(
                "INSERT INTO portal_ai_usage VALUES(?,?,?,?,?,?,?)",
                (
                    tenants[tenant],
                    f"historico-{index}",
                    month,
                    at,
                    provider,
                    status,
                    tokens,
                ),
            )
    return credentials, tenants


def exercise(page, origin, role, credentials, tenants):
    errors = []
    fail_once = False
    page.on("pageerror", lambda e: errors.append(type(e).__name__))
    page.set_default_timeout(8000)

    def intercept(route):
        nonlocal fail_once
        url = route.request.url
        if not url.startswith(origin + "/"):
            errors.append("Saída externa")
            route.abort()
        elif fail_once and url.endswith("/api/saas.read"):
            fail_once = False
            route.abort()
        else:
            route.continue_()

    def field(name):
        return page.locator(f'[name="{name}"]')

    def button(name):
        return page.get_by_role("button", name=name, exact=True)

    def fits():
        assert page.evaluate(
            "document.documentElement.scrollWidth<=document.documentElement.clientWidth"
        )

    page.route("**/*", intercept)
    page.goto(origin + "/#relatorios")
    password, seed = credentials[role]
    field("username").fill("test-" + role)
    field("password").fill(password)
    field("otp").fill(auth.totp(seed, auth.now() // 30))
    button("Entrar").click()
    field("report").select_option("ai_history")
    if role == "viewer":
        button("Alternar tema claro e escuro").click()
    body = page.locator("main")
    rows = body.locator("tbody tr")
    bars = body.locator("progress")
    expect(rows).to_have_count(20)
    expect(bars).to_have_count(12)
    fits()
    button("Próxima página").click()
    expect(body).to_contain_text("Página 2 de 2")
    expect(rows.last).to_contain_text("01/1998")
    button("Página anterior").click()
    expect(rows).to_have_count(20)
    field("history_start").fill("1998-01")
    field("history_end").fill("1998-02")
    expect(rows).to_have_count(3)
    expect(bars).to_have_count(2)
    expect(body).to_contain_text("Sem contagem em 2 reservas")
    expect(rows.first).to_contain_text("Resultado incerto")
    expect(rows.first).to_contain_text("17")
    field("report_company").select_option(tenants["alfa"])
    field("history_provider").select_option("gemini")
    field("history_status").select_option("answered")
    expect(rows).to_have_count(1)
    expect(rows.first).to_contain_text("Parcial")
    expect(rows.first.locator("td").nth(5)).to_have_text("0")
    field("history_coverage").select_option("missing")
    expect(rows.first.locator("td").nth(5)).to_have_text("Indisponível")
    field("history_coverage").select_option("reported")
    expect(rows.first).to_contain_text("Completa")
    field("history_start").fill("1998-03")
    expect(body).to_contain_text("O mês inicial deve ser anterior ou igual ao final.")
    expect(rows).to_have_count(0)
    button("Mês atual").click()
    expect(field("history_start")).to_have_value(datetime.now(BR).strftime("%Y-%m"))
    expect(rows.first.locator("td").nth(5)).to_have_text("23")
    field("history_provider").select_option("unknown")
    expect(body).to_contain_text("Nenhuma reserva registrada nesta seleção.")
    field("history_provider").select_option("gemini")
    button("Todo o período").click()
    expect(rows.last).to_contain_text("01/1998")
    fail_once = True
    button("Atualizar histórico").click()
    expect(body).to_contain_text("Histórico indisponível.")
    expect(rows).to_have_count(0)
    button("Consultar novamente").click()
    expect(rows.last).to_contain_text("01/1998")
    fits()
    field("report").select_option("ai")
    expect(body).to_contain_text("Assistente do portal · mês atual")
    assert not errors, errors


def main():
    with tempfile.TemporaryDirectory() as directory, socket.socket() as sock:
        root = Path(directory)
        release = root / "releases" / ("0" * 64)
        shutil.copytree(BACKEND.parent / "frontend" / "superadmin", release)
        (root / "current").symlink_to(release)
        path = root / "control.sqlite"
        key = secrets.token_bytes(32)
        credentials, tenants = populate(path, key)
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
                        ("owner", 1360, 900),
                        ("viewer", 375, 812),
                    ):
                        page = browser.new_page(
                            viewport={"width": width, "height": height},
                            timezone_id="Asia/Tokyo",
                        )
                        try:
                            exercise(page, origin, role, credentials, tenants)
                            print(
                                f"Histórico IA OK • Chromium {browser.version} • {role} • {width}×{height}"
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
