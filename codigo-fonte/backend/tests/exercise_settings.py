"""Confere composição da marca e persistência das preferências da carteira."""

import re
from playwright.sync_api import expect


def exercise_settings(page, width):
    def route(name):
        page.goto(page.url.split("#")[0] + "#" + name)

    def button(name):
        return page.get_by_role("button", name=name, exact=True)

    route("estilo")
    name = page.get_by_label("Nome da marca")
    old = name.input_value()
    name.fill("Prévia ainda não publicada")
    expect(page.get_by_text("Prévia ainda não publicada", exact=True)).to_have_count(2)
    button("Desfazer edição").click()
    expect(name).to_have_value(old)
    page.get_by_label("Logotipo público").set_input_files(
        dict(name="vazio.png", mimeType="image/png", buffer=b"")
    )
    expect(button("Salvar identidade")).to_be_disabled()
    button("Desfazer edição").click()
    expect(button("Salvar identidade")).to_be_enabled()
    assert page.evaluate("document.documentElement.scrollWidth<=innerWidth+1"), width
    route("config-clientes")
    fmt = page.locator("select[name=format]")
    fmt.wait_for()
    length = page.locator("input[name=length]")
    blocked = page.locator("textarea[name=blocked]")
    original = (fmt.input_value(), length.input_value(), blocked.input_value())
    fmt.select_option("numbers")
    length.fill("9")
    blocked.fill("abc")
    button("Salvar preferências").click()
    page.get_by_text("Preferências de clientes salvas.", exact=True).wait_for()
    page.reload()
    expect(fmt).to_have_value("numbers")
    expect(length).to_have_value("9")
    page.get_by_label("Servidor para conferência").select_option(index=1)
    button("Gerar sugestão").click()
    expect(page.get_by_label("Usuário sugerido")).to_have_text(
        re.compile(r"^[0-9]{9}$")
    )
    assert page.evaluate("document.documentElement.scrollWidth<=innerWidth+1"), width
    fmt.select_option(original[0])
    length.fill(original[1])
    blocked.fill(original[2])
    button("Salvar preferências").click()
    page.get_by_text("Preferências de clientes salvas.", exact=True).wait_for()
    expect(button("Salvar preferências")).to_be_enabled()
