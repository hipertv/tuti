"""Teste local do portal. Requer Playwright, Chromium, OpenSSL e o build de frontend/portal.
Execute a partir de backend com PYTHONPATH=. CHROMIUM=/caminho/chromium python tests/browser_portal.py
"""

import http.client, ssl
from urllib.parse import urlsplit
import sys
import os, re, secrets, socket, subprocess, tempfile, threading, time, uuid
from contextlib import closing
from pathlib import Path
from unittest.mock import patch
import uvicorn
from playwright.sync_api import sync_playwright, expect

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from control import auth, saas, portal, ai
from portal_content_check import exercise_content
from exercise_clients import exercise_clients
from exercise_settings import exercise_settings
from exercise_reseller_reports import exercise_reseller_reports
from exercise_client_reports import exercise_client_reports


def exercise(width, page, origin, mailbox, path, key):
    errors = []
    page.on("pageerror", lambda _: errors.append("erro JavaScript"))
    page.on(
        "console",
        lambda msg: (
            errors.append("CSP") if "Content Security Policy" in msg.text else None
        ),
    )
    page.set_default_timeout(8000)
    page.goto(origin)

    def route(name):
        page.goto(page.url.split("#")[0] + "#" + name)
        page.locator("h1").wait_for()

    def switch(label):
        return page.get_by_role("switch", name=label, exact=True)

    def confirm_click(locator):
        page.once("dialog", lambda dialog: dialog.accept())
        locator.click()

    def saved(text):
        page.get_by_text(text, exact=True).wait_for()
        expect(button("Atualizar")).to_be_enabled()

    def choose(name, label):
        page.locator('[name="' + name + '"]').select_option(label=label)

    def button(label):
        return page.get_by_role("button", name=label, exact=True)

    def fill(name, value):
        page.locator('[name="' + name + '"]').fill(value)

    def fits():
        assert page.evaluate("document.documentElement.scrollWidth<=innerWidth")

    button("Escolher plano").wait_for()
    fits()
    dark = page.evaluate("getComputedStyle(document.body).backgroundColor")
    button("Usar tema claro").focus()
    page.keyboard.press("Enter")
    button("Usar tema escuro").wait_for()
    expect(page.locator("body")).not_to_have_css("background-color", dark)
    button("Escolher plano").click()
    slug = "empresa" + str(width)
    user = "usuario" + str(width)
    fill("name", slug)
    fill("responsible", "Responsável do ensaio")
    fill("email", slug + "@example.test")
    fill("username", user)
    page.locator("input[autocomplete=new-password]").focus()
    button("Outra senha").click()
    button("Usar senha sugerida").click()
    password = page.locator("input[autocomplete=new-password]").input_value()
    assert len(password) == 24
    fits()
    button("Solicitar código de confirmação").click()
    page.locator("[name=otp]").wait_for()
    code = re.search(r"código (\d{6})", mailbox[-1])[1]
    fill("otp", str((int(code) + 1) % 1000000).zfill(6))
    button("Confirmar código").click()
    page.get_by_role("alert").wait_for()
    fill("otp", code)
    button("Confirmar código").click()
    link = page.get_by_role("link", name="Ir ao painel")
    destination = link.get_attribute("href")
    assert urlsplit(destination).hostname == slug + ".example.test"
    link.click()
    page.wait_for_url(destination)
    fill("username", user)
    fill("password", password)
    button("Entrar").click()
    button("Sair").wait_for()
    fits()
    page.get_by_role("heading", name="Dashboard").wait_for()
    route("perfil")
    page.get_by_text("Provisionamento no PocketBase").wait_for()
    from PIL import Image
    import io

    buf = io.BytesIO()
    Image.new("RGB", (100, 80), "navy").save(buf, format="PNG")
    fill("brand", "Marca do ensaio")
    page.get_by_label("Logotipo público").set_input_files(
        dict(name="marca.png", mimeType="image/png", buffer=buf.getvalue())
    )
    button("Salvar identidade").click()
    page.get_by_text("Identidade atualizada.", exact=True).wait_for()
    mark = page.get_by_alt_text("Logotipo da empresa")
    expect(mark).to_be_visible()
    assert mark.evaluate("async img=>{await img.decode();return img.naturalWidth>0}")
    fits()
    if width < 1024:
        button("Menu").click()
        nav = page.locator("dialog[open]")
    else:
        nav = page.locator(".deskmenu")
    nav.get_by_role("searchbox").fill("servidor")
    nav.get_by_role("button", name="Favoritar Servidores").click()
    nav.locator('a[href="#servidores"]').first.click()
    fill("name", "Servidor em reserva")
    fill("url", "https://origem.example.test")
    fill("secret", secrets.token_hex(32))
    button("Salvar configuração local").click()
    page.get_by_text("Configuração local registrada.", exact=True).wait_for()
    expect(button("Atualizar")).to_be_enabled()
    route("tickets")
    fill("title", "Solicitação de teste")
    fill("body", "Mensagem de ensaio local")
    button("Abrir chamado").click()
    page.get_by_text("Solicitação registrada.", exact=True).wait_for()
    expect(button("Atualizar")).to_be_enabled()
    page.reload()
    page.get_by_text("Mensagem de ensaio local", exact=True).wait_for()
    fill("reply", "Continuação do atendimento")
    button("Responder ao chamado").click()
    page.get_by_text("Continuação do atendimento", exact=True).wait_for()
    route("servidores")
    page.get_by_text("Servidor em reserva", exact=True).wait_for()
    page.get_by_text("Editar servidor ou trocar chave", exact=True).click()
    fill("replacement", secrets.token_hex(32))
    button("Salvar alterações do servidor").click()
    saved("Servidor atualizado na empresa.")
    expect(page.locator("input[name=replacement]")).to_have_value("")
    route("renovar-assinatura")
    page.get_by_role("heading", name="Pedidos").wait_for()
    route("config-revendas")
    fill("move", "5.25")
    button("Salvar mínimos").click()
    saved("Mínimos locais atualizados.")
    route("planos-mensalista")
    button("Novo plano mensalista").click()
    fill("name", "Plano local")
    fill("value", "2.25")
    fill("minimum", "3")
    button("Salvar plano mensalista").click()
    saved("Plano mensalista salvo.")
    route("revendas")
    button("Nova revenda").click()
    fill("username", "matriz01")
    fill("initial", "1000")
    switch("Transferir créditos no ramo").click()
    switch("Servidor · Servidor em reserva").click()
    confirm_click(button("Salvar revenda"))
    saved("Revenda local salva.")
    button("Nova revenda").click()
    fill("username", "filial01")
    choose("parent", "matriz01")
    switch("Servidor · Servidor em reserva").click()
    switch("Mensalista").click()
    switch("Plano mensalista").click()
    page.locator("[name=plan_id]").select_option(index=1)
    fill("extra", "1.25")
    fill("due_date", time.strftime("%Y-%m-%d"))
    fill("reload", "25")
    fits()
    confirm_click(button("Salvar revenda"))
    saved("Revenda local salva.")
    master = page.locator("article.line").filter(has_text="matriz01").first
    confirm_click(master.get_by_role("button", name="Bloquear", exact=True))
    saved("Bloqueio local atualizado.")
    page.get_by_text("Bloqueio herdado", exact=True).wait_for()
    # A consulta do ramo deve mostrar o bloqueio herdado sem alterar a hierarquia.
    route("permissoes")
    choose("permission_target", "filial01")
    branch = page.get_by_role("region", name="Ramo selecionado")
    expect(branch).to_contain_text("Bloqueio herdado")
    expect(branch).to_contain_text("Titular → matriz01 → filial01")
    route("revendas")
    confirm_click(button("Remover bloqueio próprio"))
    saved("Bloqueio local atualizado.")
    # Revogar antes de criar clientes e restaurar exatamente as concessões
    # iniciais para os demais percursos. Cada mudança passa pela API do titular.
    route("permissoes")
    choose("permission_target", "matriz01")
    grant = switch("Conceder créditos do próprio saldo")
    access = switch("Servidor · Servidor em reserva")
    review = button("Revisar alterações")
    save = button("Confirmar alterações locais")
    preview = page.get_by_role("region", name="Revisão de permissões")
    expect(switch("Créditos ilimitados em homologação")).to_be_disabled()
    review.click()
    expect(preview).to_contain_text("Nenhuma alteração para aplicar.")
    expect(save).to_have_count(0)
    grant.click()
    expect(preview).to_have_count(0)
    access.click()
    review.click()
    expect(preview.locator("article")).to_have_count(2)
    expect(preview).to_contain_text("filial01")
    expect(preview).to_contain_text("Conceder créditos do próprio saldo")
    expect(save).to_be_disabled()
    button("Cancelar revisão").click()
    expect(save).to_have_count(0)
    review.click()
    switch("Conferi as retiradas nas subrevendas").click()
    fits()
    save.click()
    saved("Permissões locais atualizadas.")
    expect(access).not_to_be_checked()
    expect(grant).to_be_checked()
    choose("permission_target", "filial01")
    expect(access).not_to_be_checked()
    expect(access).to_be_disabled()
    expect(grant).not_to_be_checked()
    expect(grant).to_be_enabled()
    choose("permission_target", "matriz01")
    grant.click()
    access.click()
    review.click()
    expect(preview.locator("article")).to_have_count(1)
    save.click()
    saved("Permissões locais atualizadas.")
    choose("permission_target", "filial01")
    expect(grant).to_be_disabled()
    expect(access).not_to_be_checked()
    access.click()
    review.click()
    save.click()
    saved("Permissões locais atualizadas.")
    expect(access).to_be_checked()
    route("auditoria")
    expect(page.get_by_text("Permissões de revenda", exact=True)).to_have_count(3)
    route("creditos")
    page.locator("[name=from]").select_option(index=1)
    page.locator("[name=to]").select_option(index=1)
    fill("amount", "5.25")
    fill("ref", "transferencia-local")
    confirm_click(button("Registrar movimentação local"))
    saved("Lançamento registrado no saldo local.")
    page.get_by_text("5,25 créditos · saldo de destino 15,25", exact=True).wait_for()
    route("renovar-mensalistas")
    button("Prévia e renovação").click()
    button("Calcular prévia").click()
    page.get_by_role("region", name="Prévia da renovação").wait_for()
    page.get_by_text("R$ 8,00", exact=True).wait_for()
    confirm_click(button("Confirmar renovação local"))
    saved("Renovação registrada em homologação.")
    route("renovacoes-mensalistas")
    page.get_by_text("R$ 8,00", exact=True).wait_for()
    route("auditoria")
    page.get_by_text("Renovação local", exact=True).wait_for()
    route("dashboard")
    page.get_by_text("1 direta · 1 subrevenda", exact=True).wait_for()
    fits()
    page.get_by_role(
        "img", name=re.compile(r"Renovações de mensalistas, R\$\s8,00 no período")
    ).wait_for()
    exercise_clients(page, width)
    exercise_settings(page, width)
    exercise_reseller_reports(page, route, fits)
    route("planos")
    button("Novo plano").click()
    page.get_by_label("Nome do plano").fill("Teste restrito")
    page.get_by_label("Servidor do plano").select_option(index=1)
    page.get_by_label("Preço do plano").fill("0")
    for unit, limit in (("years", 10), ("months", 120), ("hours", 525600)):
        page.locator("select[name=unit]").select_option(unit)
        expect(page.locator("input[name=amount]")).to_have_attribute("max", str(limit))
    page.get_by_role("switch", name="Período de teste").check()
    button("Salvar plano").click()
    expect(button("Editar plano")).to_have_count(2)
    route("clientes")
    q = page.get_by_label("Buscar na carteira")
    q.fill("Ensaio de carteira")
    button("Filtrar clientes").click()
    for action in ("Editar cliente", "Renovar na carteira"):
        button(action).click()
        choice = page.get_by_label("Plano do cliente")
        expect(choice.locator("option")).to_have_count(2)
        expect(choice.locator("option").last).to_contain_text("Carteira mensal")
        button("Salvar cliente" if action == "Editar cliente" else "Cancelar").click()
        expect(q).to_have_value("Ensaio de carteira")
    exercise_client_reports(page, route, fits, path, key, user)
    exercise_content(page)
    route("renovar-assinatura")
    assert button("Abrir cobrança").count() == 0
    assert button("Enviar ao provedor").count() == 0
    with closing(auth.dbopen(path)) as db:
        cid = db.execute(
            "SELECT company_id FROM portal_users WHERE username=?", (user,)
        ).fetchone()[0]
        saas.dispatch(
            db,
            key,
            "ensaio",
            "saas.integration",
            dict(
                company_id=cid,
                provider="deepseek",
                config={"model": "ensaio"},
                secret=secrets.token_hex(16),
                enabled=True,
            ),
            str(uuid.uuid4()),
        )
    button("Atualizar").click()
    expect(button("Atualizar")).to_be_enabled()
    route("assistente")
    fill("message", "Ensaio isolado de consumo")
    button("Enviar ao provedor").click()
    page.get_by_text("Resposta exclusiva do ensaio", exact=True).wait_for()
    page.get_by_text("Solicitações reservadas no mês · 1 de 1", exact=True).wait_for()
    assert button("Enviar ao provedor").count() == 0
    with closing(auth.dbopen(path)) as db:
        assert tuple(
            db.execute(
                "SELECT tokens,status FROM portal_ai_usage WHERE company_id=?", (cid,)
            ).fetchone()
        ) == (9, "answered")
    fits()
    button("Sair").click()
    button("Entrar").wait_for()
    page.reload()
    button("Entrar").wait_for()
    button("Esqueci minha senha").click()
    fill("username", user)
    button("Solicitar recuperação").click()
    page.locator("[name=otp]").wait_for()
    fill("otp", re.search(r"([0-9]{6})", mailbox[-1])[1])
    replacement = secrets.token_urlsafe(22)
    page.locator("input[autocomplete=new-password]").fill(replacement)
    button("Alterar senha").click()
    page.get_by_text("Senha alterada. Entre novamente.", exact=True).wait_for()
    fill("username", user)
    fill("password", replacement)
    button("Entrar").click()
    button("Sair").wait_for()
    route("perfil")
    fill("current", replacement)
    new_password = secrets.token_urlsafe(22)
    page.get_by_label("Nova senha do titular").fill(new_password)
    fill("confirmation", new_password)
    button("Alterar senha e encerrar sessões").click()
    page.get_by_text("Senha alterada. Entre novamente.", exact=True).wait_for()
    fill("username", user)
    fill("password", new_password)
    button("Entrar").click()
    button("Sair").wait_for()
    assert not errors, errors


def main():
    root = Path(__file__).resolve().parents[2] / "frontend/portal/dist"
    assert (root / "index.html").is_file()
    with tempfile.TemporaryDirectory() as tmp, socket.socket() as sock:
        path = Path(tmp) / "test.db"
        key = secrets.token_bytes(32)
        mailbox = []
        with closing(auth.dbopen(path)) as db:
            auth.init(db)
            saas.init(db)
            portal.init(db)
            for action, d in [
                ("settings", dict(base_domain="example.test")),
                (
                    "plan",
                    dict(
                        name="Plano do ensaio",
                        amount_cents=1000,
                        duration_days=30,
                        features=["Suporte"],
                        ai_limit=1,
                    ),
                ),
            ]:
                saas.dispatch(db, key, "ensaio", "saas." + action, d, str(uuid.uuid4()))
        sock.bind(("127.0.0.1", 0))
        origin = "https://example.test:" + str(sock.getsockname()[1])
        cert = Path(tmp) / "cert.pem"
        private = Path(tmp) / "key.pem"
        subprocess.run(
            [
                "openssl",
                "req",
                "-new",
                "-x509",
                "-newkey",
                "rsa:2048",
                "-nodes",
                "-days",
                "1",
                "-subj",
                "/CN=example.test",
                "-keyout",
                private,
                "-out",
                cert,
            ],
            check=True,
            stderr=subprocess.DEVNULL,
        )
        config = uvicorn.Config(
            portal.app_for(path, key, origin, root),
            ssl_certfile=str(cert),
            ssl_keyfile=str(private),
            log_level="error",
            access_log=False,
        )
        server = uvicorn.Server(config)
        thread = threading.Thread(
            target=server.run, kwargs={"sockets": [sock]}, daemon=True
        )
        with (
            patch.dict(os.environ, {"GESTOR_AI_ENABLED": "YES"}),
            patch.object(
                ai,
                "_send",
                return_value={
                    "choices": [
                        {"message": {"content": "Resposta exclusiva do ensaio"}}
                    ],
                    "usage": {"total_tokens": 9},
                },
            ),
            patch.object(portal.notify, "enabled", return_value=True),
            patch.object(
                portal.notify, "send", side_effect=lambda *a: mailbox.append(a[-1])
            ),
        ):
            thread.start()
            try:
                for _ in range(100):
                    if server.started:
                        break
                    time.sleep(0.05)
                assert server.started
                with sync_playwright() as p:
                    browser = p.chromium.launch(
                        executable_path=os.getenv("CHROMIUM") or None
                    )

                    # Encaminha os hosts de teste apenas ao HTTPS efêmero local.
                    def local(route):
                        req = route.request
                        u = urlsplit(req.url)
                        if u.scheme != "https" or not (
                            u.hostname == "example.test"
                            or u.hostname.endswith(".example.test")
                        ):
                            return route.abort()
                        headers = req.all_headers()
                        headers["host"] = u.netloc
                        tls = ssl.create_default_context(cafile=str(cert))
                        tls.check_hostname = False
                        with closing(
                            http.client.HTTPSConnection(
                                "127.0.0.1", sock.getsockname()[1], context=tls
                            )
                        ) as conn:
                            conn.request(
                                req.method, u.path, req.post_data_buffer, headers
                            )
                            response = conn.getresponse()
                            route.fulfill(
                                status=response.status,
                                headers=dict(response.getheaders()),
                                body=response.read(),
                            )

                    for w, h in [(1366, 850), (390, 844)]:
                        context = browser.new_context(
                            viewport={"width": w, "height": h}, ignore_https_errors=True
                        )
                        context.route("**/*", local)
                        page = context.new_page()
                        exercise(w, page, origin, mailbox, path, key)
                        context.close()
                        print(f"OK portal HTTPS local {w}x{h}")
                    browser.close()
            finally:
                server.should_exit = True
                thread.join(5)


if __name__ == "__main__":
    main()
