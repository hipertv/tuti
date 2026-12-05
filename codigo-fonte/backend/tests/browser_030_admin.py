"""Ensaio local de importação pela nova UI, APIs geridas e relatórios completos.

Use Python 3.12, os dois builds React, Playwright e Chromium. As duas versões
são construídas exclusivamente para o ensaio com a interface atual. O teste
de transição a partir da entrega anterior tem roteiro separado.
"""

from __future__ import annotations

import contextlib
import hashlib
import os
import secrets
import socket
import subprocess
import sys
import tempfile
import time
import uuid
from pathlib import Path

from cryptography.hazmat.primitives import serialization as ser
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from playwright.sync_api import expect, sync_playwright

HERE = Path(__file__).resolve().parent
BACKEND = HERE.parent
sys.path[:0] = [str(BACKEND), str(HERE)]
from browser_022_admin import seed_db
from control import auth, bundle, saas, upgrade, worker


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def prepare(base, db, key, root):
    logins, _, plan = seed_db(db, key)
    with contextlib.closing(auth.dbopen(db)) as conn:
        saas.dispatch(
            conn,
            key,
            "test-owner",
            "saas.settings",
            {"base_domain": "localhost"},
            str(uuid.uuid4()),
        )
        for i in range(20):
            slug = f"adicional-{i}"
            cid = saas.dispatch(
                conn,
                key,
                "test-owner",
                "saas.company",
                {
                    "name": f"Ensaio adicional {i}",
                    "slug": slug,
                    "email": slug + "@example.test",
                    "plan_id": plan,
                },
                str(uuid.uuid4()),
            )["id"]
            conn.execute(
                """INSERT INTO portal_orders
            (id,company_id,plan_id,plan_name,amount_cents,days,cycle,merchant,mode,created_at,status,paid_at)
            VALUES(?,?,?,'Ensaio',125,30,1,'local',?,?,'paid',?)""",
                (
                    str(uuid.uuid4()),
                    cid,
                    plan,
                    "unclassified" if i == 0 else "live",
                    1600000000 + i,
                    1600000100 + i,
                ),
            )
    priv = base / "sign.pem"
    pub = base / "verify.pem"
    signer = Ed25519PrivateKey.generate()
    priv.write_bytes(
        signer.private_bytes(
            ser.Encoding.PEM, ser.PrivateFormat.PKCS8, ser.NoEncryption()
        )
    )
    priv.chmod(0o600)
    pub.write_bytes(
        signer.public_key().public_bytes(
            ser.Encoding.PEM, ser.PublicFormat.SubjectPublicKeyInfo
        )
    )
    pub.chmod(0o444)
    packages = base / "packages"
    for version, minimum, backend in [
        ("0.2.9", "0.0.0", None),
        ("0.3.0", "0.2.9", BACKEND / "control"),
    ]:
        bundle.build(
            BACKEND.parent / "frontend",
            priv,
            packages,
            version=version,
            minimum=minimum,
            notes="Pacote exclusivo deste ensaio descartável.",
            backend=backend,
        )
    previous = packages / "GESTOR-XUI-UPGRADE-0.2.9.zip"
    candidate = packages / "GESTOR-XUI-UPGRADE-0.3.0.zip"
    up = upgrade.Updater(root, pub, db_path=db, backend=True)
    up.install(previous.read_bytes(), digest(previous))
    return logins, pub, candidate, up


@contextlib.contextmanager
def services(root, db, key, pub, up):
    with socket.socket() as a, socket.socket() as b:
        for s in (a, b):
            s.bind(("127.0.0.1", 0))
        admin, portal = a.getsockname()[1], b.getsockname()[1]
    origin = f"http://127.0.0.1:{admin}"
    public = f"http://localhost:{portal}"
    queue = root.parent / "queue"
    env = {k: v for k, v in os.environ.items() if not k.startswith("GESTOR_")}
    env["GESTOR_RUNTIME_KEY"] = str(pub)
    shared = [
        "--root",
        root,
        "--origin",
        origin,
        "--port",
        str(admin),
        "--queue",
        queue,
    ]
    children = []
    try:
        for command, args in [
            (
                "portal",
                [
                    "--root",
                    root / "current" / "portal",
                    "--origin",
                    public,
                    "--port",
                    str(portal),
                    "--key",
                    key,
                ],
            ),
            ("admin", [*shared, "--key", key]),
            (
                "worker",
                [
                    *shared,
                    "--key",
                    pub,
                    "--portal-origin",
                    public,
                    "--portal-port",
                    str(portal),
                ],
            ),
        ]:
            children.append(
                subprocess.Popen(
                    [sys.executable, "-m", "control", command, "--db", db, *args],
                    cwd=BACKEND,
                    env=env,
                )
            )
        health = worker.runtime_health(up, origin, admin, public, portal)
        for _ in range(120):
            assert all(p.poll() is None for p in children)
            if queue.exists() and health((root / "current").resolve()):
                break
            time.sleep(0.1)
        else:
            raise AssertionError("Serviços locais indisponíveis.")
        yield origin, lambda: health((root / "current").resolve())
    finally:
        for child in children:
            if child.poll() is None:
                child.terminate()
        for child in children:
            try:
                child.wait(timeout=10)
            except subprocess.TimeoutExpired:
                child.kill()
                child.wait()


def exercise(page, origin, role, login, pub, candidate, up, health):
    errors = []
    sent = []
    page.on("pageerror", lambda e: errors.append(type(e).__name__))
    page.set_default_timeout(20000)

    def restrict(route):
        url = route.request.url
        if not url.startswith(origin + "/"):
            errors.append("saída externa")
            route.abort()
            return
        sent.append(url.removeprefix(origin + "/api/"))
        route.continue_()

    page.route("**/*", restrict)

    def b(name):
        return page.get_by_role("button", name=name, exact=True)

    def f(name):
        return page.locator('[name="' + name + '"]')

    def fits():
        assert page.evaluate(
            "document.documentElement.scrollWidth<=document.documentElement.clientWidth"
        )

    body = page.locator("main")
    password, seed = login
    page.goto(origin + "/#upgrades")
    f("username").fill("test-" + role)
    f("password").fill(password)
    f("otp").fill(auth.totp(seed, auth.now() // 30))
    b("Entrar").click()
    expect(body).to_contain_text(digest(pub))
    expect(body).to_contain_text("Atualização de Python habilitada")
    fits()
    if role == "owner":
        b("Criar backup").click()
        b("Confirmar").click()
        expect(body).to_contain_text("Backup registrado.")
        initial = len(up.status()["backups"])
        f("package").set_input_files(candidate)
        f("expected_sha256").fill("0" * 64)
        b("Validar pacote").click()
        expect(body).to_contain_text("O arquivo não foi enviado")
        assert "upgrade.preview" not in sent
        f("expected_sha256").fill(digest(candidate).upper())
        b("Validar pacote").click()
        expect(body).to_contain_text("Interfaces e backend Python")
        expect(body).to_contain_text("Arquivos Python • " + str(len(upgrade.RUNTIME)))
        page.locator("summary", has_text="Migrações do backend").click()
        expect(body).to_contain_text(upgrade.ORDER_INDEX)
        # Alterar a referência invalida a prévia anterior.
        f("expected_sha256").fill("")
        expect(b("Instalar versão")).to_have_count(0)
        b("Validar pacote").click()
        b("Instalar versão").click()
        dialog = page.locator("dialog[open]")
        expect(dialog).to_contain_text(digest(candidate))
        expect(dialog).to_contain_text("0.2.9 → 0.3.0")
        b("Cancelar").click()
        assert "upgrade.install" not in sent
        b("Instalar versão").click()
        b("Confirmar").click()
        expect(body).to_contain_text("Pacote ativo com Python", timeout=60000)
        assert (
            up.status()["backend_active"]
            and len(up.status()["backups"]) == initial + 1
            and health()
        )
        notice = "Esta aba ainda usa os arquivos da versão anterior"
        expect(body).to_contain_text(notice)
        b("Reabrir versão ativa").click()
        expect(body).not_to_contain_text(notice)
        expect(body).to_contain_text(digest(candidate))
        b("Ensaiar restauração").first.click()
        b("Confirmar").click()
        expect(body).to_contain_text("Os dados ativos foram preservados.")
    else:
        expect(f("package")).to_have_count(0)
        expect(b("Criar backup")).to_have_count(0)
        expect(b("Voltar à versão 0.2.9")).to_have_count(0)
        expect(b("Ensaiar restauração")).to_have_count(0)

    page.goto(origin + "/#relatorios")
    f("report").select_option("orders")
    expect(body).to_contain_text("Histórico completo")
    expect(body).to_contain_text("221 pedidos")
    expect(body).to_contain_text("Página 1 de 2")
    amounts = page.locator("main .value")
    totals = ["R$ 10.125,74", "R$ 2,22", "R$ 1,25"]
    expect(amounts).to_have_text(totals)
    b("Próxima página").click()
    expect(body).to_contain_text("Página 2 de 2")
    expect(page.locator("main tbody tr")).to_have_count(4)
    expect(amounts).to_have_text(totals)
    fits()
    b("Página anterior").click()
    expect(body).to_contain_text("Página 1 de 2")
    f("order_mode").select_option("unknown")
    expect(page.locator("main tbody tr")).to_have_count(1)
    expect(amounts).to_have_text(["Sem pedidos", "Sem pedidos", "R$ 1,25"])
    expect(b("Próxima página")).to_have_count(0)
    page.goto(origin + "/#pedidos")
    expect(body).to_contain_text("221 pedidos · Página 1 de 12")
    b("Próxima página").click()
    expect(body).to_contain_text("Página 2 de 12")
    f("order_date").select_option("paid_at")
    expect(body).to_contain_text("26 pedidos · Página 1 de 2")
    b("Próxima página").click()
    expect(body).to_contain_text("Ensaio adicional 0")
    expect(page.locator("main tbody tr")).to_have_count(6)
    fits()
    f("order_mode").select_option("live")
    expect(body).to_contain_text("9.999,99")
    f("lookup").fill("sem correspondência")
    expect(body).to_contain_text("Nenhum pedido nesta seleção")
    b("Limpar filtros").click()
    f("order_status").select_option("pending")
    expect(body).to_contain_text("194 pedidos")
    expect(b("Conciliar")).to_have_count(20 if role == "owner" else 0)
    page.goto(origin + "/#integracoes")
    expect(body).to_contain_text("Disponibilidade local")
    expect(body).to_contain_text("Checkout · Desligado")
    fits()
    assert not errors, errors


def main():
    for name in tuple(os.environ):
        if name.startswith("GESTOR_"):
            del os.environ[name]
    with tempfile.TemporaryDirectory() as tmp:
        base = Path(tmp)
        db, root, key = base / "control.sqlite", base / "managed", base / "data.key"
        key.write_bytes(secrets.token_bytes(32))
        key.chmod(0o600)
        logins, pub, candidate, up = prepare(base, db, key.read_bytes(), root)
        with (
            services(root, db, key, pub, up) as (origin, health),
            sync_playwright() as pl,
        ):
            browser = pl.chromium.launch(
                executable_path=os.environ.get("CHROMIUM"), headless=True
            )
            try:
                owner = browser.new_page(
                    viewport={"width": 1360, "height": 900}, service_workers="block"
                )
                exercise(
                    owner, origin, "owner", logins["owner"], pub, candidate, up, health
                )
                reader = browser.new_page(
                    viewport={"width": 375, "height": 812}, service_workers="block"
                )
                exercise(
                    reader,
                    origin,
                    "viewer",
                    logins["viewer"],
                    pub,
                    candidate,
                    up,
                    health,
                )
                owner.goto(origin + "/#upgrades")
                owner.get_by_role("button", name="Voltar à versão 0.2.9").click()
                expect(owner.locator("dialog[open]")).to_contain_text(
                    "módulos de base definidos pelo instalador"
                )
                owner.get_by_role("button", name="Confirmar", exact=True).click()
                expect(owner.locator("main")).to_contain_text(
                    "Versão alterada.", timeout=60000
                )
                assert (
                    up.status()["version"] == "0.2.9"
                    and not up.status()["backend_active"]
                    and health()
                )
                print(
                    "Superadmin 0.3.0 OK • Chromium",
                    browser.version,
                    "• 1360×900 e 375×812 • importação, APIs, backup, retorno e relatórios",
                )
            finally:
                browser.close()


if __name__ == "__main__":
    main()
