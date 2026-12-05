"""Ensaio local de ingresso iniciado pelo próprio usuário no React, com PocketBase real."""

import os
from pathlib import Path
import secrets
import tempfile
from unittest.mock import patch
from urllib.parse import urlsplit

import httpx
from playwright.sync_api import sync_playwright
from starlette.requests import Request
from starlette.responses import FileResponse, Response

from browser_portal_paths import BACKEND, listen, serve
from test_identity_031 import EMAIL, pocketbase, state
from control import mount, portal


def combine(proxy, public, pb):
    # Multiplexação exclusiva do ensaio no loopback. Nenhum destino vem da requisição.
    async def app(scope, receive, send):
        if scope["type"] != "http" or scope["path"].startswith("/gestor-saas/"):
            return await proxy(scope, receive, send)
        req = Request(scope, receive)
        path = scope["path"]
        if path.startswith("/api/"):
            async with httpx.AsyncClient(base_url=pb, trust_env=False) as client:
                result = await client.request(
                    req.method,
                    path,
                    params=req.query_params,
                    headers={
                        k: v
                        for k, v in req.headers.items()
                        if k in ("origin", "content-type", "authorization")
                    },
                    content=await req.body(),
                )
            response = Response(
                result.content,
                status_code=result.status_code,
                headers={
                    "content-type": result.headers.get(
                        "content-type", "application/json"
                    )
                },
            )
        elif path in ("/", "/login", "/dashboard"):
            response = FileResponse(public / "index.html")
        elif (
            path.startswith("/assets/")
            and Path(path).name == path[8:]
            and (public / path[1:]).is_file()
        ):
            response = FileResponse(public / path[1:])
        else:
            response = Response(status_code=404)
        await response(scope, receive, send)

    return app


def main():
    root = BACKEND.parent / "frontend"
    public = Path(os.environ.get("GESTOR_TEST_REACT", root / "dist"))
    panel = Path(os.environ.get("GESTOR_TEST_PORTAL", root / "portal/dist"))
    password, original = secrets.token_urlsafe(24), secrets.token_urlsafe(24)
    with (
        tempfile.TemporaryDirectory() as tmp,
        listen() as (front, port),
        listen() as (internal, pport),
        listen() as (_, unused),
    ):
        origin = f"http://localhost:{port}"
        base = origin + "/gestor-saas/empresa/primeira/"
        path, key = state(Path(tmp), "localhost", password)
        with (
            patch.dict(os.environ, GESTOR_PATH_MODE="YES"),
            pocketbase(Path(tmp), original, origin) as pb,
            serve(portal.app_for(path, key, origin, panel), internal),
            serve(
                combine(mount.app_for(origin, unused, pport), public, pb.base_url),
                front,
            ),
            sync_playwright() as pw,
        ):
            browser = pw.chromium.launch(executable_path=os.getenv("CHROMIUM") or None)
            try:
                page = browser.new_page(service_workers="block")
                page.set_default_timeout(8000)
                page.route(
                    "**/*",
                    lambda route: (
                        route.continue_()
                        if urlsplit(route.request.url).netloc == urlsplit(origin).netloc
                        else route.abort()
                    ),
                )

                def button(name):
                    return page.get_by_role("button", name=name, exact=True)

                def dashboard():
                    page.get_by_role("heading", name="Dashboard", exact=True).wait_for()

                def open_dialog():
                    page.goto(origin)
                    button("Portal da empresa").click()
                    page.get_by_label("Identificador da empresa").fill("primeira")

                page.goto(base)
                page.locator("input[name=username]").fill("primeira")
                page.locator("input[name=password]").fill(password)
                button("Entrar").click()
                dashboard()
                page.goto(origin + "/login")
                page.locator("#email").fill(EMAIL)
                page.locator("#password").fill(original)
                page.locator("button[type=submit]").click()
                button("Portal da empresa").wait_for()
                open_dialog()
                button("Vincular minha conta").click()
                page.get_by_label("Senha atual do portal").fill(password)
                button("Confirmar vínculo").click()
                page.wait_for_url(base)
                dashboard()
                button("Sair").click()
                button("Entrar").wait_for()
                open_dialog()
                button("Entrar com o Gestor").click()
                page.wait_for_url(base)
                dashboard()
                page.goto(base + "#perfil")
                page.get_by_label("Senha atual do portal").fill(password)
                button("Desvincular e sair do portal").click()
                button("Entrar").wait_for()
                open_dialog()
                button("Entrar com o Gestor").click()
                page.get_by_text("Confira a empresa, o vínculo", exact=False).wait_for()
                print(
                    "OK · React, PocketBase users, vínculo do titular, ingresso, revogação e recusa após desvinculação"
                )
            finally:
                browser.close()


if __name__ == "__main__":
    main()
