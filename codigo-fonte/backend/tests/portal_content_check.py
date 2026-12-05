"""Percurso autenticado de criação manual sem consulta externa."""
from playwright.sync_api import expect


def exercise_content(page):
    initial = page.url
    page.goto(initial.split("#", 1)[0] + "#conteudo")
    studio = page.locator(".content-studio")
    studio.locator("[name=kind]").select_option("ufc")
    lines = studio.locator("[name=lines]")
    lines.fill("\n".join(f"Ensaio local {i} | Sem publicação" for i in range(9)))
    button = studio.get_by_role("button", name="Gerar prévia em PNG")
    expect(button).to_be_disabled()
    studio.get_by_role("switch").click()
    button.click()
    images = studio.locator("figure img")
    expect(images).to_have_count(2)
    for i in range(2):
        expect(images.nth(i)).to_be_visible()
        assert images.nth(i).evaluate("e=>e.naturalWidth===1080&&e.naturalHeight===1350")
    with page.expect_download() as item:
        studio.get_by_text("Baixar PNG 2 de 2").click()
    assert item.value.path().read_bytes().startswith(b"\x89PNG")
    item.value.delete()
    lines.fill("Alteração local")
    expect(images).to_have_count(0)
    expect(button).to_be_disabled()
    assert page.evaluate("document.documentElement.scrollWidth<=innerWidth")
    page.goto(initial)
