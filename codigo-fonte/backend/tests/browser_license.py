"""Valida vencimento em aba aberta e revogação em localhost, com dados descartáveis."""

import os
import secrets
import tempfile
import uuid
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

from browser_portal_paths import BACKEND, listen, serve, setup
from control import auth, mount, portal, saas
from playwright.sync_api import sync_playwright


def main():
    root = Path(
        os.environ.get(
            "GESTOR_TEST_PORTAL_DIST", BACKEND.parent / "frontend/portal/dist"
        )
    )
    assert (root / "index.html").is_file()
    with (
        tempfile.TemporaryDirectory() as tmp,
        listen() as (front, port),
        listen() as (internal, portal_port),
        listen() as (_, unused),
    ):
        origin = f"http://localhost:{port}"
        path = Path(tmp) / "controle.sqlite"
        key, password = secrets.token_bytes(32), secrets.token_urlsafe(24)
        env = {k: v for k, v in os.environ.items() if not k.startswith("GESTOR_")}
        env.update(GESTOR_PATH_MODE="YES", GESTOR_PORTAL_ORIGIN=origin)
        with patch.dict(os.environ, env, clear=True), closing(auth.dbopen(path)) as db:
            company = setup(db, key)
            db.execute(
                "INSERT INTO portal_users VALUES(?,?,?,?,?,?)",
                (
                    company,
                    "titular",
                    auth.password(password),
                    "Titular",
                    "smtp",
                    "convite@example.test",
                ),
            )
            plan = saas.company(db, company)["plan_id"]
            db.executemany(
                """INSERT INTO portal_orders(id,company_id,plan_id,plan_name,amount_cents,days,cycle,
                merchant,mode,created_at,status) VALUES(?,?,?,?,1000,30,?,'1','sandbox',100,?)""",
                [
                    (
                        f"{n:032x}",
                        company,
                        plan,
                        "Plano histórico",
                        n,
                        "uncertain" if n == 1 else "paid",
                    )
                    for n in range(1, 102)
                ],
            )
            with (
                serve(portal.app_for(path, key, origin, root), internal),
                serve(
                    mount.app_for(origin, admin_port=unused, portal_port=portal_port),
                    front,
                ),
                sync_playwright() as pw,
            ):
                browser = pw.chromium.launch(
                    executable_path=os.getenv("CHROMIUM") or None
                )
                try:
                    page = browser.new_page(service_workers="block")
                    page.set_default_timeout(15000)
                    page.route(
                        "**/*",
                        lambda r: (
                            r.continue_()
                            if r.request.url.startswith(origin + "/")
                            else r.abort()
                        ),
                    )
                    page.goto(origin + "/gestor-saas/empresa/convidada/")
                    page.locator("input[name=username]").fill("titular")
                    page.locator("input[name=password]").fill(password)
                    db.execute(
                        "UPDATE saas_companies SET expires_at=? WHERE id=?",
                        (auth.now() + 5, company),
                    )
                    page.get_by_role("button", name="Entrar", exact=True).click()
                    page.get_by_role("heading", name="Dashboard", exact=True).wait_for()
                    page.get_by_role("heading", name="Vencida", exact=True).wait_for()
                    page.get_by_role(
                        "heading", name="Assinatura", exact=True
                    ).wait_for()
                    assert not page.get_by_role(
                        "heading", name="Dashboard", exact=True
                    ).count()
                    history = page.get_by_role("region", name="Histórico de pedidos")
                    history.get_by_text("101 pedidos · Página 1 de 6").wait_for()
                    history.get_by_role("button", name="Próximos pedidos").click()
                    history.get_by_text("101 pedidos · Página 2 de 6").wait_for()
                    history.get_by_label("Situação do pedido").select_option(
                        "uncertain"
                    )
                    history.get_by_text("1 pedido · Página 1 de 1").wait_for()
                    history.get_by_text("Pedido " + f"{1:032x}").wait_for()
                    history.get_by_role("button", name="Atualizar pedidos").click()
                    history.get_by_text("1 pedido · Página 1 de 1").wait_for()
                    assert not history.get_by_role("link").count()
                    saas.dispatch(
                        db,
                        key,
                        "teste",
                        "saas.license",
                        dict(id=company, op="revoke"),
                        str(uuid.uuid4()),
                    )
                    # Simula somente o retorno à aba. A consulta, o banco e o servidor são locais reais.
                    page.evaluate(
                        "document.dispatchEvent(new Event('visibilitychange'))"
                    )
                    page.get_by_role("button", name="Entrar", exact=True).wait_for()
                finally:
                    browser.close()
    print(
        "OK · expiração em aba aberta, assinatura, 101 pedidos, filtros e revogação de sessão pelo servidor"
    )


if __name__ == "__main__":
    main()
