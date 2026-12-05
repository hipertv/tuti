"""Teste de navegador do Superadmin, com servidor e banco exclusivos da execução.

Execute com Python, Playwright, Chromium e as dependências da central instaladas.
CHROMIUM pode apontar para um executável local. Não usa os serviços da VPS.
O instalador assinado tem ensaio separado. Aqui a interface é servida diretamente
de uma cópia temporária dos fontes. Os registros sintéticos ficam no diretório
temporário e não são usados como métricas ou cadastros da distribuição.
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
from pathlib import Path

import uvicorn
from playwright.sync_api import expect, sync_playwright

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND))
from control import ai, auth, web


def exercise(page, origin, database, pw, seed):
    errors = []
    page.on("pageerror", lambda error: errors.append(type(error).__name__))
    page.set_default_timeout(10000)
    page.route("**/*", lambda route: route.continue_() if route.request.url.startswith(origin + "/") else route.abort())

    def field(name):
        return page.locator('[name="' + name + '"]').last

    def click(name):
        page.get_by_role("button", name=name, exact=True).last.click()

    def goto(route):
        page.goto(origin + "/#" + route)
        page.locator("main .page h1").wait_for()

    def saved():
        expect(page.locator("dialog[open]")).to_have_count(0)
        page.locator("main>.feedback.success").wait_for()

    page.goto(origin)
    field("username").fill("test-owner")
    field("password").fill(pw)
    field("otp").fill(auth.totp(seed, auth.now() // 30))
    field("otp").press("Enter")
    page.get_by_role("heading", name="Visão geral").wait_for()

    goto("planos")
    click("Novo plano")
    field("name").fill("Laboratório")
    field("amount").fill("45.25")
    field("ai_limit").fill("15")
    field("discount_percent").fill("10")
    field("discount_active").check()
    click("Salvar plano")
    saved()
    expect(page.get_by_role("table")).to_contain_text("40,73")

    goto("empresas")
    click("Cadastrar empresa")
    field("name").fill("Laboratório de testes")
    field("email").fill("test@example.org")
    click("Cadastrar empresa")
    saved()
    expect(page.get_by_role("table")).to_contain_text("Em teste")
    # Envelhecer a verificação apenas no banco efêmero para testar o diálogo 428.
    with contextlib.closing(auth.dbopen(database)) as db:
        db.execute("UPDATE sessions SET fresh=fresh-360")
    click("Licença")
    field("op").select_option("renew")
    field("reason").fill("Teste local")
    click("Aplicar alteração")
    field("password").fill(pw)
    click("Reautenticar")
    saved()
    expect(page.get_by_role("table")).to_contain_text("Ativa")
    for operation, label in (("suspend", "Suspensa"), ("activate", "Ativa")):
        click("Licença")
        field("op").select_option(operation)
        field("reason").fill("Teste local")
        click("Aplicar alteração")
        saved()
        expect(page.get_by_role("table")).to_contain_text(label)

    goto("configuracoes")
    field("unit").select_option("days")
    field("trial_hours").fill("5")
    click("Salvar configurações")
    saved()
    expect(field("trial_hours")).to_have_value("120")

    goto("integracoes")
    click("Configurar integração")
    field("provider").select_option("api_football")
    field("secret").fill(secrets.token_urlsafe(20))
    click("Salvar integração")
    saved()
    click("Editar")
    expect(field("secret")).to_have_value("")
    click("Salvar integração")
    saved()

    goto("avisos")
    click("Novo comunicado")
    field("title").fill("Teste local")
    field("body").fill("Texto de teste")
    click("Salvar comunicado")
    saved()
    goto("suporte")
    click("Novo ticket")
    field("company_id").select_option(index=1)
    field("title").fill("Teste")
    field("body").fill("Mensagem local")
    click("Abrir ticket")
    saved()
    click("Abrir")
    field("body").fill("Resposta local")
    click("Salvar ticket")
    saved()
    click("Abrir")
    expect(page.locator("dialog")).to_contain_text("Resposta local")
    click("Cancelar")

    goto("conteudo")
    field("company_id").select_option(index=1)
    field("kind").select_option("ufc")
    field("lines").fill("Teste local | Sem publicação")
    field("authorized").check()
    click("Gerar prévia em PNG")
    preview = page.locator("img.content-preview")
    expect(preview).to_be_visible()
    assert preview.evaluate("(e)=>e.naturalWidth===1080&&e.naturalHeight===1350")
    with page.expect_download() as download:
        page.locator(".content-download").click()
    assert download.value.path().read_bytes().startswith(b"\x89PNG")
    download.value.delete()

    goto("auditoria")
    field("filter").fill("saas.license")
    expect(page.locator("main section").last).to_contain_text("saas.license")
    page.set_viewport_size({"width":375, "height":820})
    click("Alternar tema claro e escuro")
    click("Menu")
    page.get_by_role("navigation").get_by_text("Empresas e licenças").click()
    expect(page.get_by_role("heading", name="Empresas e licenças")).to_be_visible()
    for route in ("planos","empresas","pedidos","configuracoes","integracoes","avisos",
                  "suporte","conteudo","auditoria","acesso","visao"):
        goto(route)
        assert page.evaluate("document.documentElement.scrollWidth<=innerWidth"),route
        assert page.locator("html.light").count()==1
        assert not page.locator(".feedback.error").count(),route

    goto("acesso")
    click("Novo usuário")
    operator_password = secrets.token_urlsafe(24)
    field("username").fill("test-operator")
    field("role").select_option("operator")
    field("password").fill(operator_password)
    temp=base64.b32decode(page.locator("input[readonly]").input_value())
    field("otp").fill(auth.totp(temp,auth.now()//30))
    click("Criar usuário")
    saved()
    click("Desativar")
    click("Confirmar")
    saved()
    click("Ativar")
    click("Confirmar")
    saved()
    click("Encerrar")
    click("Confirmar")
    field("username").wait_for()
    field("username").fill("test-operator")
    field("password").fill(operator_password)
    field("otp").fill(auth.totp(temp, auth.now() // 30 + 1))
    click("Entrar")
    page.get_by_role("heading", name="Sessões ativas").wait_for()
    goto("configuracoes")
    expect(field("trial_hours")).to_be_disabled()
    assert not page.get_by_role("button", name="Salvar configurações").count()
    goto("integracoes")
    assert not page.get_by_role("button", name="Configurar integração").count()
    click("Consultar")
    expect(field("season")).to_be_disabled()
    assert not field("secret").count()
    page.keyboard.press("Escape")
    goto("planos")
    click("Editar plano")
    expect(field("ai_limit")).to_have_value("15")
    page.keyboard.press("Escape")
    # Duas medições sintéticas exclusivamente no banco descartável.
    # Verifica o denominador parcial sem consultar o provedor.
    with contextlib.closing(auth.dbopen(database)) as db:
        ai.init(db)
        now = int(time.time())
        company = db.execute("SELECT id FROM saas_companies").fetchone()[0]
        for state, tokens in (("answered", 12), ("uncertain", None)):
            db.execute("INSERT INTO portal_ai_usage VALUES(?,?,?,?,?,?,?)",
                       (company, state, ai._month(now), now, "gemini", state, tokens))
    goto("visao")
    expect(page.get_by_role("heading", name="Uso mensal de IA por empresa")).to_be_visible()
    expect(page.locator("main section").last.locator("tbody td")).to_have_text(
        ["Laboratório de testes", "2", "1", "12", "1"]
    )
    assert not errors,errors


def main():
    with tempfile.TemporaryDirectory() as directory, socket.socket() as sock:
        root=Path(directory)
        release=root/"releases"/("0"*64)
        shutil.copytree(BACKEND.parent/"frontend"/"superadmin",release)
        (root/"current").symlink_to(release)
        database=root/"control.sqlite"
        key,seed,pw=secrets.token_bytes(32),secrets.token_bytes(20),secrets.token_urlsafe(24)
        web.setup(database)
        with contextlib.closing(auth.dbopen(database)) as db:
            auth.add(db,key,dict(username="test-owner",password=pw,role="owner",
                                 seed=base64.b32encode(seed).decode(),otp=auth.totp(seed,auth.now()//30-1)))
        sock.bind(("127.0.0.1",0))
        origin="http://127.0.0.1:"+str(sock.getsockname()[1])
        app=web.app_for(database,key,origin,root,root/"unused.sock")
        server=uvicorn.Server(uvicorn.Config(app,log_level="error",access_log=False))
        thread=threading.Thread(target=server.run,kwargs={"sockets":[sock]},daemon=True)
        thread.start()
        try:
            for _ in range(100):
                if server.started:break
                time.sleep(.05)
            assert server.started
            with sync_playwright() as pl:
                browser=pl.chromium.launch(executable_path=os.environ.get("CHROMIUM"),headless=True)
                try:
                    page=browser.new_page(viewport={"width":1350,"height":940})
                    exercise(page,origin,database,pw,seed)
                    print("Superadmin OK • Chromium",browser.version,"• 1350×940 e 375×820")
                finally:
                    browser.close()
        finally:
            server.should_exit=True
            thread.join(timeout=5)


if __name__=="__main__":
    main()
