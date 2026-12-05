"""Confere a árvore e os lembretes dos registros locais criados pelo ensaio do portal."""

import re
from playwright.sync_api import expect


def exercise_reseller_reports(page, route, fits):
    def button(label):
        return page.get_by_role("button", name=label, exact=True)

    route("estatisticas-revendas")
    page.get_by_role("heading", name="Composição do ramo").wait_for()
    expect(page.locator('article[aria-label="Revendas no ramo · 2"]')).to_be_visible()
    page.get_by_label("Responsável pelo ramo").select_option(label="matriz01")
    expect(page.locator('article[aria-label="Revendas no ramo · 1"]')).to_be_visible()
    expect(page.locator("article.line")).to_contain_text("filial01")
    page.get_by_label("Alcance").select_option("nested")
    expect(page.locator("article.line")).to_have_count(0)
    button("Limpar filtros").click()
    page.get_by_label("Período da análise").select_option("custom")
    page.get_by_label("Início do período").fill("2030-02-01")
    page.get_by_label("Fim do período").fill("2030-01-01")
    page.get_by_text(
        "A data final deve ser igual ou posterior à inicial.", exact=True
    ).wait_for()
    button("Limpar filtros").click()
    fits()

    route("lembrete-mensalista")
    page.get_by_role("heading", name="Texto individual").wait_for()
    download = button("Baixar agenda (.ics)")
    expect(download).to_be_disabled()
    page.get_by_label("Responsável pelo ramo").select_option(label="matriz01")
    page.get_by_role("checkbox", name="Selecionar filial01").check()
    page.get_by_label("Modelo da mensagem").fill(
        "Vencimento de {revenda} em {data} às {hora}"
    )
    message = page.get_by_role("textbox", name="Mensagem para filial01", exact=True)
    expect(message).to_have_value(
        re.compile(r"Vencimento de filial01 em \d\d/\d\d/\d{4} às \d\d:\d\d")
    )
    button("Copiar mensagem para filial01").click()
    page.get_by_text(
        re.compile(r"^Texto copiado\.|^O navegador recusou a cópia")
    ).wait_for()
    with page.expect_download() as event:
        download.click()
    file = event.value
    assert file.suggested_filename == "vencimentos-mensalistas.ics"
    body = file.path().read_bytes().decode("utf-8")
    assert (
        body.count("BEGIN:VEVENT") == 1
        and "filial01" in body
        and "matriz01" not in body
    )
    assert re.search(r"DTSTART:\d{8}T\d{6}Z\r\n", body)
    fits()
    page.get_by_label("Buscar mensalista").fill("inexistente")
    expect(download).to_be_disabled()
    expect(message).to_have_count(0)
    page.get_by_label("Buscar mensalista").fill("")
    expect(download).to_be_disabled()
    button("Selecionar visíveis").click()
    expect(download).to_be_enabled()
    button("Limpar seleção").click()
    expect(download).to_be_disabled()
