"""Roteiro de carteira no ambiente efêmero do teste de portal."""

import secrets
from playwright.sync_api import expect


def exercise_clients(page, width):
    def route(name):
        page.goto(page.url.split("#")[0] + "#" + name)

    def button(name):
        return page.get_by_role("button", name=name, exact=True)

    def fits():
        assert page.evaluate("document.documentElement.scrollWidth<=innerWidth+1"), (
            width
        )

    route("planos")
    button("Novo plano").click()
    page.get_by_label("Nome do plano").fill("Carteira mensal")
    page.get_by_label("Servidor do plano").select_option(index=1)
    page.get_by_label("Preço do plano").fill("19.90")
    fits()
    button("Salvar plano").click()
    button("Editar plano").wait_for()
    route("clientes")
    button("Novo cliente").click()
    page.get_by_label("Plano do cliente").select_option(index=1)
    sel = page.locator("select[name=owner]")
    value = sel.locator("option", has_text="matriz01").first.get_attribute("value")
    sel.select_option(value)
    button("Gerar usuário").click()
    expect(page.get_by_label("Usuário do cliente")).not_to_have_value("")
    page.get_by_label("Senha do cliente").fill(secrets.token_urlsafe(20))
    page.get_by_label("Nome do cliente").fill("Ensaio de carteira")
    fits()
    button("Salvar cliente").click()
    button("Suspender na carteira").click()
    expect(button("Renovar na carteira")).to_be_disabled()
    button("Reativar na carteira").click()
    button("Renovar na carteira").click()
    view = page.get_by_role("region", name="Comparação de vencimentos")
    view.get_by_text("As datas coincidem nesta consulta.", exact=True).wait_for()
    button("Recalcular prazos").click()
    expect(button("Confirmar renovação local")).to_be_enabled()
    fits()
    button("Confirmar renovação local").click()
    button("Editar cliente").wait_for()
    page.get_by_text("Histórico recente", exact=True).click()
    page.get_by_text("Renovação ·", exact=False).first.wait_for()
    fits()
    page.get_by_label("Buscar na carteira").fill("sem-correspondencia")
    button("Filtrar clientes").click()
    expect(button("Editar cliente")).to_have_count(0)
    button("Limpar filtros").click()
    button("Editar cliente").wait_for()
