"""Superadmin 0.2.0 e 0.2.1 em banco temporário. SMTP e transporte PB interceptados."""

import base64
import contextlib
import os
import re
import secrets
import zipfile
import socket
import sys
import tempfile
import threading
import time
import uuid
from pathlib import Path
from unittest.mock import patch

import uvicorn
from playwright.sync_api import expect, sync_playwright

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND))
from control import auth, invites, notify, pb_sync, portal, saas, web


def fixture(path, key, password, seed):
    web.setup(path)
    with contextlib.closing(auth.dbopen(path)) as db:
        portal.init(db)
        auth.add(
            db,
            key,
            dict(
                username="test-owner",
                password=password,
                role="owner",
                seed=base64.b32encode(seed).decode(),
                otp=auth.totp(seed, auth.now() // 30 - 1),
            ),
        )

        def create(action, **payload):
            return saas.dispatch(
                db, key, "test-owner", "saas." + action, payload, str(uuid.uuid4())
            )["id"]

        create("settings", base_domain="example.test")
        create(
            "integration",
            company_id="",
            provider="smtp",
            enabled=True,
            secret=secrets.token_hex(20),
            config=dict(
                host="mail.example.test",
                port="465",
                user="local",
                sender="local@example.test",
            ),
        )
        plan = create("plan", name="Ensaio", amount_cents=1500, duration_days=30)
        for i in range(21):
            create(
                "company",
                name=f"Grupo local {i}",
                slug=f"grupo-{i}",
                email=f"local{i}@example.test",
                plan_id=plan,
            )
        return create(
            "company",
            name="Empresa do convite",
            slug="convite",
            email="holder@example.test",
            plan_id=plan,
            trial=False,
        )


def exercise(page, origin, root, path, key, password, seed, company, mailbox, latest):
    errors = []
    page.on("pageerror", lambda error: errors.append(type(error).__name__))
    page.set_default_timeout(10000)
    page.route(
        "**/*",
        lambda r: (
            r.continue_() if r.request.url.startswith(origin + "/") else r.abort()
        ),
    )

    def button(label):
        return page.get_by_role("button", name=label, exact=True)

    def field(name):
        return page.locator('[name="' + name + '"]').last

    def goto(route):
        page.goto(origin + "/#" + route)
        page.locator("main .page h1").wait_for()

    page.goto(origin)
    field("username").fill("test-owner")
    field("password").fill(password)
    field("otp").fill(auth.totp(seed, auth.now() // 30))
    button("Entrar").click()
    page.get_by_role("heading", name="Visão geral").wait_for()
    goto("empresas")
    export = button("Exportar resumo CSV")
    if latest:
        field("status").select_option("trial")
        field("filter").fill("grupo local")
        with page.expect_download() as download:
            export.click()
        csv = download.value.path().read_text(encoding="utf-8-sig")
        download.value.delete()
        assert csv.splitlines() == [
            "Situação;Empresas;Com titular;Sem titular",
            "Ativas;0;0;0",
            "Em teste;21;0;21",
            "Vencidas;0;0;0",
            "Suspensas;0;0;0",
            "Total;21;0;21",
        ]
        field("filter").fill("sem-correspondencia")
        expect(export).to_be_disabled()
        field("status").select_option("")
    else:
        assert not export.count()
    field("filter").fill("Empresa do convite")
    with contextlib.closing(auth.dbopen(path)) as db:
        db.execute("UPDATE sessions SET fresh=fresh-360")
    button("Enviar convite").click()
    button("Cancelar").click()
    assert not mailbox
    button("Enviar convite").click()
    button("Confirmar envio").click()
    field("password").fill(password)
    button("Reautenticar").click()
    expect(page.locator("main>.feedback")).to_contain_text("Expira em")
    assert len(mailbox) == 1 and mailbox[0][:2] == ("smtp", "holder@example.test")
    token = re.search(r"#convite=([A-Za-z0-9_-]{43})", mailbox[0][2])[1]
    assert token not in page.content()
    # O aceite usa o serviço de negócio diretamente. Há um ensaio separado da UI pública.
    with contextlib.closing(auth.dbopen(path)) as db:
        payload = dict(
            invite=token,
            username="test-holder",
            responsible="Ensaio",
            password=secrets.token_urlsafe(24),
        )
        assert invites.accept(db, key, company, payload, "127.0.0.1")["confirm"]
        payload["otp"] = re.search(r"\b[0-9]{6}\b", mailbox[1][2])[0]
        assert invites.accept(db, key, company, payload, "127.0.0.1")["ok"]

    button("Atualizar dados").click()
    field("filter").fill("Empresa do convite")
    expect(page.get_by_role("table")).to_contain_text("Vinculado")
    assert not button("Enviar convite").count()
    goto("provisionamento")
    expect(page.get_by_text("Desabilitado", exact=True)).to_be_visible()
    assert not button("Reabrir fila").count()
    pub = root / "local-test.key"
    pub.write_text(secrets.token_hex(32))
    pub.chmod(0o600)
    with patch.dict(
        os.environ, GESTOR_PB_PORT="19299", GESTOR_PB_SYNC_KEY_FILE=str(pub)
    ):
        with contextlib.closing(auth.dbopen(path)) as db:
            assert pb_sync.flush(db)["counts"]["error"] == 1
        button("Atualizar fila").click()
        blocked = button("Reabrir fila")
        expect(blocked).to_have_count(1)
        expect(page.get_by_role("table")).to_contain_text(pb_sync.CONFLICT)
        blocked.click()
        button("Confirmar").click()
        expect(page.locator("main>.feedback")).to_contain_text("Solicitação registrada")
        expect(page.get_by_role("table")).to_contain_text("Pendente")
        assert not page.get_by_text("Sincronizada", exact=True).count()
        with contextlib.closing(auth.dbopen(path)) as db:
            assert pb_sync.status(db)["counts"] == dict(error=0, pending=1, synced=0)
        page.set_viewport_size({"width": 375, "height": 812})
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    assert not errors


def check(browser, latest):
    with tempfile.TemporaryDirectory() as temp, socket.socket() as sock:
        root = Path(temp)
        release = root / "releases" / ("1" * 64)
        release.mkdir(parents=True)
        version = "0.2.1" if latest else "0.2.0"
        with zipfile.ZipFile(
            BACKEND.parent / "releases" / ("Gestor-Web-" + version + ".zip")
        ) as archive:
            for name in ("index.html", "app.js", "styles.css"):
                (release / name).write_bytes(archive.read("public/" + name))
        (root / "current").symlink_to(release)
        db = root / "control.sqlite"
        key, seed, password = (
            secrets.token_bytes(32),
            secrets.token_bytes(20),
            secrets.token_urlsafe(24),
        )
        cid = fixture(db, key, password, seed)
        sock.bind(("127.0.0.1", 0))
        origin = "http://127.0.0.1:" + str(sock.getsockname()[1])
        app = web.app_for(db, key, origin, root, root / "unused.sock")
        server = uvicorn.Server(
            uvicorn.Config(app, log_level="error", access_log=False)
        )
        thread = threading.Thread(
            target=server.run, kwargs={"sockets": [sock]}, daemon=True
        )
        mailbox = []
        with (
            patch.object(
                notify,
                "send",
                lambda db, key, ch, to, text: mailbox.append((ch, to, text)),
            ),
            patch.object(pb_sync, "_send", return_value=pb_sync.CONFLICT),
            patch.dict(
                os.environ,
                GESTOR_PORTAL_ORIGIN="https://example.test",
                GESTOR_NOTIFY_HOSTS="mail.example.test",
                GESTOR_PB_PORT="",
                GESTOR_PB_SYNC_KEY_FILE="",
            ),
        ):
            thread.start()
            page = browser.new_page(
                viewport={"width": 1360, "height": 900}, service_workers="block"
            )
            try:
                for _ in range(100):
                    if server.started:
                        break
                    time.sleep(0.05)
                assert server.started
                exercise(
                    page, origin, root, db, key, password, seed, cid, mailbox, latest
                )
                print(
                    "Superadmin", "0.2.1" if latest else "0.2.0", "OK", browser.version
                )
            finally:
                page.context.close()
                server.should_exit = True
                thread.join(timeout=5)


if __name__ == "__main__":
    with sync_playwright() as pl:
        browser = pl.chromium.launch(
            executable_path=os.environ.get("CHROMIUM"), headless=True
        )
        try:
            check(browser, False)
            check(browser, True)
        finally:
            browser.close()
