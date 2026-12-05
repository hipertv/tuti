"""Regressão da interface 0.2.2 e da consulta completa da 0.3.0, sem provedores.

Use CHROMIUM para escolher o executável do navegador. Todos os registros,
incluindo estados de pedidos e medições, existem apenas no banco temporário.
"""

from __future__ import annotations

import base64
import contextlib
import os
import secrets
import shutil
import socket
import sys
import tempfile
import threading
import time
import uuid
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import uvicorn
from playwright.sync_api import expect, sync_playwright

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND))
from control import ai, auth, portal, saas, web

BR = ZoneInfo("America/Sao_Paulo")
DAY = "2033-04-12"
AFTER = "2033-04-13"
MIDNIGHT = int(datetime.fromisoformat(DAY).replace(tzinfo=BR).timestamp())


def seed_db(path, key):
    web.setup(path)
    logins = {}
    with contextlib.closing(auth.dbopen(path)) as db:
        portal.init(db)
        for role in ("owner", "viewer"):
            password, seed = secrets.token_urlsafe(25), secrets.token_bytes(20)
            auth.add(
                db,
                key,
                {
                    "username": "test-" + role,
                    "password": password,
                    "role": role,
                    "seed": base64.b32encode(seed).decode(),
                    "otp": auth.totp(seed, auth.now() // 30 - 1),
                },
            )
            logins[role] = (password, seed)

        def create(action, **payload):
            return saas.dispatch(
                db, key, "test-owner", "saas." + action, payload, str(uuid.uuid4())
            )["id"]

        capped = create(
            "plan", name="Com limite", amount_cents=1299, duration_days=30, ai_limit=2
        )
        free = create("plan", name="Livre", amount_cents=2500, duration_days=30)
        tenants = {}
        for slug, plan, offset in (
            ("alfa", capped, 0),
            ("beta", free, 86399),
            ("gama", free, 86400),
        ):
            cid = create(
                "company",
                name="Ensaio " + slug,
                slug=slug,
                email=slug + "@example.test",
                plan_id=plan,
                trial=slug == "beta",
            )
            tenants[slug] = cid
            db.execute(
                "UPDATE saas_companies SET expires_at=? WHERE id=?",
                (MIDNIGHT + offset, cid),
            )
        now = int(time.time())
        for slug, rid, state, tokens, at in [
            ("alfa", "one", "answered", 23, now),
            ("alfa", "two", "uncertain", None, now),
            ("beta", "one", "reserved", None, now),
            ("gama", "old", "answered", 777, now - 40 * 86400),
        ]:
            db.execute(
                "INSERT INTO portal_ai_usage VALUES(?,?,?,?,?,?,?)",
                (tenants[slug], rid, ai._month(at), at, "gemini", state, tokens),
            )

        # Uma linha que ficaria no relatório sem o corte real do backend.
        # As outras 200 cobrem viradas de dia, três estados e dois ambientes.
        sample = [("alfa", "live", "paid", 999999, -400)]
        sample.extend(("gama", "live", "pending", 100, -200 + i) for i in range(193))
        sample.extend(
            [
                ("alfa", "live", "paid", 500, -1),
                ("alfa", "live", "paid", 1299, 0),
                ("alfa", "live", "paid", 701, 86399),
                ("alfa", "sandbox", "paid", 222, 3600),
                ("alfa", "live", "review", 10000, 7200),
                ("beta", "live", "pending", 3200, 8100),
                ("beta", "live", "paid", 7700, 86400),
            ]
        )
        for cycle, (slug, mode, status, amount, offset) in enumerate(sample):
            created = MIDNIGHT + offset
            db.execute(
                """INSERT INTO portal_orders(id,company_id,plan_id,plan_name,amount_cents,days,cycle,merchant,mode,created_at,status,paid_at)
                VALUES(?,?,?,?,?,30,?,?,?,?,?,?)""",
                (
                    str(cycle),
                    tenants[slug],
                    capped if slug == "alfa" else free,
                    "Ensaio",
                    amount,
                    cycle,
                    "local",
                    mode,
                    created,
                    status,
                    created + 172800 if status == "paid" else None,
                ),
            )
    return logins, tenants, capped


def exercise(page, origin, role, credentials, tenants, capped):
    legacy = role == "viewer"
    failures = []
    requests = []
    page.on("pageerror", lambda e: failures.append(type(e).__name__))
    page.set_default_timeout(8000)

    def intercept(route):
        url = route.request.url
        if not url.startswith(origin + "/"):
            failures.append("saída externa")
            route.abort()
            return
        if url.startswith(origin + "/api/"):
            requests.append(url.split("/api/")[1])
        # Omitir só o marcador novo reproduz o contrato da 0.2.2 no segundo
        # percurso. Os dados e o corte de 200 pedidos vêm da API real.
        if legacy and url.endswith("/api/saas.read"):
            response = route.fetch()
            payload = response.json()
            payload.pop("order_report", None)
            route.fulfill(response=response, json=payload)
            return
        route.continue_()

    page.route("**/*", intercept)

    def f(name):
        return page.locator('[name="' + name + '"]')

    def b(name):
        return page.get_by_role("button", name=name, exact=True)

    def fits():
        assert page.evaluate(
            "document.documentElement.scrollWidth <= document.documentElement.clientWidth"
        )

    rows = page.locator("main tbody tr")
    body = page.locator("main")
    page.goto(origin + "/#empresas")
    password, seed = credentials
    f("username").fill("test-" + role)
    f("password").fill(password)
    f("otp").fill(auth.totp(seed, auth.now() // 30))
    b("Entrar").click()
    expect(rows).to_have_count(3)
    expect(b("Cadastrar empresa")).to_have_count(int(role == "owner"))
    expect(b("Licença")).to_have_count(3 if role == "owner" else 0)
    if role == "viewer":
        b("Alternar tema claro e escuro").click()
    fits()
    today = datetime.now(BR).date()
    b("Próximos 7 dias").click()
    expect(f("expiry_from")).to_have_value(today.isoformat())
    expect(f("expiry_to")).to_have_value((today + timedelta(days=6)).isoformat())
    b("Todo o período").click()
    f("expiry_to").fill(DAY)
    expect(rows).to_have_count(2)
    f("expiry_from").fill(DAY)
    f("license_sort").select_option("asc")
    expect(rows.first).to_contain_text("Ensaio alfa")
    expect(rows.last).to_contain_text("Ensaio beta")
    f("license_sort").select_option("desc")
    expect(rows.first).to_contain_text("Ensaio beta")
    f("license_holder").select_option("false")
    f("license_plan").select_option(capped)
    expect(rows).to_have_count(1)
    f("status").select_option("trial")
    expect(rows).to_have_count(0)
    expect(b("Exportar resumo CSV")).to_be_disabled()
    f("status").select_option("active")
    with page.expect_download() as download:
        b("Exportar resumo CSV").click()
    summary = download.value.path().read_text(encoding="utf-8-sig")
    assert summary.splitlines()[-1] == "Total;1;0;1" and "alfa" not in summary
    download.value.delete()
    f("expiry_from").fill(AFTER)
    expect(page.get_by_role("alert")).to_contain_text("data inicial")
    expect(b("Exportar resumo CSV")).to_have_count(0)
    b("Limpar filtros").click()
    expect(rows).to_have_count(3)
    if b("Menu").is_visible():
        b("Menu").click()
    page.get_by_role("link", name="Relatórios", exact=True).click()
    expect(f("report")).to_have_value("ai")
    expect(rows).to_have_count(3)
    expect(body).to_contain_text("1 de 3 reservas")
    expect(body).not_to_contain_text("777")
    expect(page.locator("main .metrics strong")).to_have_text(
        ["2 de 3", "3", "2", "23"]
    )
    expect(rows.first).to_contain_text("Cota atingida")
    f("ai_scope").select_option("partial")
    expect(rows).to_have_count(2)
    f("report_company").select_option(tenants["beta"])
    expect(rows).to_have_count(1)
    expect(page.locator("main .metrics strong").last).to_have_text("Indisponível")
    f("ai_scope").select_option("full")
    expect(rows).to_have_count(0)
    f("report_company").select_option("")
    expect(rows).to_have_count(1)
    expect(rows).to_contain_text("alfa")
    f("ai_scope").select_option("missing")
    expect(rows).to_have_count(1)
    expect(rows).to_contain_text("gama")
    expect(rows).to_contain_text("Sem medição")
    fits()
    f("report").select_option("orders")
    if legacy:
        expect(body).to_contain_text("amostra de até 200")
        expect(page.locator("main .value")).to_have_text(["R$ 102,00", "R$ 2,22"])
    else:
        expect(body).to_contain_text("Histórico completo")
        expect(body).to_contain_text("201 pedidos")
        expect(page.locator("main .value")).to_have_text(["R$ 10.101,99", "R$ 2,22"])
    f("created_from").fill(DAY)
    f("created_to").fill(DAY)
    expect(rows).to_have_count(3)
    expect(body).to_contain_text("5 pedidos")
    expect(page.locator("main .value")).to_have_text(["R$ 20,00", "R$ 2,22"])
    f("report_company").select_option(tenants["alfa"])
    f("order_mode").select_option("live")
    expect(rows).to_have_count(1)
    expect(rows.locator("td").nth(2)).to_have_text("3")
    expect(rows.locator("td").nth(3)).to_have_text("2")
    f("order_status").select_option("review")
    expect(page.locator("main .value")).to_have_text(["R$ 0,00", "Sem pedidos"])
    f("created_from").fill(AFTER)
    expect(page.get_by_role("alert")).to_contain_text("data inicial")
    expect(rows).to_have_count(0)
    b("Últimos 7 dias").click()
    expect(f("created_from")).to_have_value((today - timedelta(days=6)).isoformat())
    expect(f("created_to")).to_have_value(today.isoformat())
    b("Todo o período").click()
    expect(rows).to_have_count(1)
    fits()
    assert set(requests) == {"auth.me", "auth.login", "saas.read"}, requests
    if legacy:
        assert requests.count("saas.read") == 2
    else:
        assert requests.count("saas.read") > 2
    assert not failures, failures


def main():
    with tempfile.TemporaryDirectory() as directory, socket.socket() as sock:
        root = Path(directory)
        release = root / "releases" / ("0" * 64)
        shutil.copytree(BACKEND.parent / "frontend" / "superadmin", release)
        (root / "current").symlink_to(release)
        path = root / "control.sqlite"
        key = secrets.token_bytes(32)
        logins, tenants, capped = seed_db(path, key)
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
                            exercise(page, origin, role, logins[role], tenants, capped)
                            print(
                                f"Regressão 0.2.2 e relatórios OK • Chromium {browser.version} • {role} • {width}×{height}"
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
