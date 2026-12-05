"""Fluxo Chromium com os ZIPs reais e a central extraída da transição 0.3.2."""
from contextlib import closing
import os
from pathlib import Path
import sqlite3
import time
from unittest.mock import patch

from playwright.sync_api import expect
import browser_previous_host as host


def exercise(page, root, services, seed, password):
    from control import auth
    def button(label):
        return page.get_by_role("button", name=label, exact=True)

    def next_code():
        with closing(sqlite3.connect(services.db)) as db:
            last = db.execute("SELECT last_step FROM admins WHERE name='ensaio'").fetchone()[0]
        while auth.now() // 30 <= last:
            time.sleep(0.25)
        return auth.totp(seed, auth.now() // 30)

    def signin(required):
        page.fill("[name=username]", "ensaio")
        page.fill("[name=password]", password)
        if required:
            page.fill("[name=otp]", next_code())
        else:
            expect(page.locator("[name=otp]")).to_have_count(0)
        button("Entrar").click()
        expect(button("Salvar configurações")).to_be_visible()

    def change(label):
        button(label).click()
        dialog = page.get_by_role("dialog")
        dialog.locator("[name=password]").fill(password)
        dialog.locator("[name=otp]").fill(next_code())
        button("Confirmar alteração").click()
        expect(page.locator("[name=username]")).to_be_visible()

    page.goto(root + "#configuracoes")
    button("Desativar no login").click()
    button("Cancelar").click()
    change("Desativar no login")
    signin(False)
    button("Salvar configurações").click()
    prompt = page.get_by_role("dialog")
    expect(prompt).to_contain_text("Confirme sua identidade")
    prompt.locator("[name=password]").fill(password)
    prompt.locator("[name=otp]").fill(next_code())
    button("Reautenticar").click()
    expect(page.locator("main")).to_contain_text("Configurações salvas.")
    change("Ativar no login")
    signin(True)
    page.goto(root + "#upgrades")
    print("OK · Cancelamento, desligar, login só com senha, confirmação de operação crítica, religar e login com TOTP", flush=True)


if __name__ == "__main__":
    source = Path(__file__).resolve().parents[2] / "releases"
    with patch.multiple(host, OLD="0.3.2", NEW="0.3.3", PIN="8a5a9fd6cd13a6e7f269c6ae3ec18d81ecc521a14080994a4e2fa5ffde853150"):
        host.run(source, os.environ.get("CHROMIUM", "/usr/bin/chromium"), exercise)
