"""Relatórios em uma empresa do banco efêmero criado por browser_portal."""

import csv
import datetime as dt
import io
import secrets
import uuid
from contextlib import closing
from urllib.parse import urlsplit

from playwright.sync_api import expect
from control import auth, clients, saas


def exercise_client_reports(page, route, fits, path, key, user):
    def button(name):
        return page.get_by_role("button", name=name, exact=True)

    def submit():
        button("Consultar carteira").click()

    def value(name, expected):
        region = page.get_by_role("region", name="Totais da consulta")
        expect(
            region.get_by_text(name, exact=True).locator("..").locator("strong")
        ).to_have_text(expected)

    today = dt.datetime.now(saas.SP).date()
    tomorrow = today + dt.timedelta(days=1)
    first = int(dt.datetime.combine(tomorrow, dt.time(), saas.SP).timestamp())
    last = int(dt.datetime.combine(tomorrow, dt.time(23, 59, 59), saas.SP).timestamp())
    plan_name = '=1+1; "Plano de ensaio"'
    with closing(auth.dbopen(path)) as db:
        cid = db.execute(
            "SELECT company_id FROM portal_users WHERE username=?", (user,)
        ).fetchone()[0]
        generation = saas.license_state(db, cid)["generation"]
        server = db.execute(
            "SELECT server_id FROM panel_plans WHERE company_id=? LIMIT 1", (cid,)
        ).fetchone()[0]

        def save(action, data):
            return clients.dispatch(
                db,
                key,
                cid,
                generation,
                user,
                "clients." + action,
                data,
                str(uuid.uuid4()),
            )

        plan = save(
            "plan",
            dict(
                name=plan_name,
                server_id=server,
                price_cents=125,
                connections=2,
                amount=1,
                unit="days",
                trial=False,
                adult=False,
                active=True,
            ),
        )["id"]
        ids = []
        for i in range(26):
            ids.append(
                save(
                    "save",
                    dict(
                        plan_id=plan,
                        plan_revision=1,
                        reseller_id="",
                        username=f"carteira_teste_{i:02d}",
                        name=f"Registro reservado {i:02d}",
                        email="reservado@example.test",
                        whatsapp="",
                        telegram="",
                        notes="observacao-privada",
                        password=secrets.token_urlsafe(22),
                        expires_at=last if i == 25 else first + i,
                        price_cents=None,
                    ),
                )["id"]
            )
        save("suspend", dict(id=ids[0], revision=1, suspended=True))

        # Change the first page after its HTTP response. The second scan must
        # notice the new revision and discard the entire report.
        changed = []

        def concurrent(response):
            if (
                changed
                or urlsplit(response.url).path != "/api/clients.read"
                or response.request.post_data_json.get("page") != 2
            ):
                return
            changed.append(True)
            row = clients.listing(db, cid, {})["items"][0]
            note = "observacao-privada-revisada"
            save(
                "save",
                dict(
                    id=row["id"],
                    revision=row["revision"],
                    plan_id=row["plan_id"],
                    plan_revision=1,
                    notes=note,
                ),
            )

        page.on("response", concurrent)
        try:
            route("estatisticas-clientes")
            page.get_by_text("páginas inconsistentes", exact=False).wait_for()
            assert changed
            expect(button("Baixar CSV completo")).to_have_count(0)
        finally:
            page.remove_listener("response", concurrent)
        submit()
        value("Cadastros", "27")
        value("Vigentes", "26")
        value("Conexões vigentes", "51")
        value("Preços cadastrados", "R$ 52,40")
        page.get_by_label("Agrupar por").select_option("plan")
        expect(
            page.get_by_role("region", name="Distribuição dos clientes").get_by_role(
                "article"
            )
        ).to_have_count(2)
        fits()
        page.get_by_role(
            "combobox", name="Responsável direto", exact=True
        ).select_option("")
        expect(button("Baixar CSV completo")).to_have_count(0)
        submit()
        value("Cadastros", "26")

        # Comparar toda a empresa sem trazer cadastros individuais nessa consulta.
        page.get_by_label("Alcance da carteira").select_option("branch")
        button("Comparar ramos").click()
        branches = page.get_by_role("region", name="Comparação de ramos")
        expect(branches.get_by_role("status")).to_contain_text("27 cadastro(s)")
        fits()
        with page.expect_download() as event:
            button("Baixar resumo dos ramos").click()
        download = event.value
        text = download.path().read_bytes().decode("utf-8-sig")
        download.delete()
        assert "matriz01" not in text and "reservado" not in text
        details = list(csv.DictReader(io.StringIO(text), delimiter=";"))
        assert sum(int(r["Cadastros"]) for r in details) == 27
        assert (
            sum(int(r["Preço cadastrado em centavos (BRL)"]) for r in details) == 5240
        )
        primary = branches.get_by_role("article").filter(
            has=page.get_by_text("matriz01 · Ramo completo", exact=True)
        )
        primary.get_by_role("button", name="Abrir ramo").click()
        expect(branches.get_by_role("status")).to_contain_text("1 cadastro(s)")
        button("Subir um nível").click()
        expect(branches.get_by_role("status")).to_contain_text("27 cadastro(s)")
        primary.get_by_role("button", name="Detalhar cadastros").click()
        value("Cadastros", "1")
        expect(page.get_by_label("Alcance da carteira")).to_have_value("branch")
        # A entrada dedicada abre diretamente o resumo, inclusive em tela estreita.
        with page.expect_response(
            lambda response: urlsplit(response.url).path == "/api/clients.read"
        ) as response:
            route("carteira-por-ramo")
        assert response.value.request.post_data_json["branch_report"] is True
        assert "carteira_teste_" not in response.value.text()
        expect(branches.get_by_role("status")).to_contain_text("27 cadastro(s)")
        page.get_by_role(
            "combobox", name="Responsável direto", exact=True
        ).select_option("")
        page.get_by_label("Alcance da carteira").select_option("descendants")
        button("Comparar ramos").click()
        expect(branches.get_by_role("status")).to_contain_text("1 cadastro(s)")
        fits()
        route("clientes")
        page.get_by_text("Mais filtros", exact=True).click()
        page.locator("select[name=reseller_id]").select_option("")
        page.get_by_label("Alcance da carteira").select_option("descendants")
        button("Filtrar clientes").click()
        expect(button("Editar cliente")).to_have_count(1)
        fits()
        route("agenda-vencimentos")
        start = page.get_by_label("Vencimento de", exact=True)
        end = page.get_by_label("Vencimento até", exact=True)
        start.fill(tomorrow.isoformat())
        end.fill(today.isoformat())
        submit()
        page.get_by_text("A data inicial deve", exact=False).wait_for()
        end.fill(tomorrow.isoformat())
        submit()
        value("Cadastros", "26")
        value("Conexões vigentes", "50")
        value("Preços cadastrados", "R$ 32,50")
        listing = page.get_by_role("region", name="Agenda consultada")
        expect(listing.get_by_role("article")).to_have_count(20)
        expect(listing.get_by_role("article").first).to_contain_text("00:00:00")
        fits()
        button("Próxima").click()
        expect(listing.get_by_role("article")).to_have_count(6)
        expect(listing.get_by_role("article").last).to_contain_text("23:59:59")
        with page.expect_download() as event:
            button("Baixar CSV completo").click()
        download = event.value
        text = download.path().read_bytes().decode("utf-8-sig")
        download.delete()
        assert all(
            x not in text
            for x in (
                "Registro reservado",
                "carteira_teste_",
                "@example.test",
                "observacao-privada",
            )
        )
        rows = list(csv.DictReader(io.StringIO(text), delimiter=";"))
        assert len(rows) == 26 and [r["ID local"] for r in rows] == ids
        assert all(len(r) == 12 and r["Plano"] == "'" + plan_name for r in rows)
        assert sum(int(r["Preço cadastrado em centavos (BRL)"]) for r in rows) == 3250
        assert rows[0]["Situação"] == "Suspenso"
        page.get_by_role("combobox", name="Situação", exact=True).select_option(
            "expired"
        )
        submit()
        page.get_by_text(
            "Nenhum cadastro corresponde aos filtros.", exact=True
        ).wait_for()
        expect(button("Baixar CSV completo")).to_have_count(0)
        fits()
