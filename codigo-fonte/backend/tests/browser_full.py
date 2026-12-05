"""Ensaio da atualização completa em três serviços locais com dados efêmeros.

Na raiz do projeto, execute
    python backend/tests/browser_full.py releases --chrome /caminho/do/chromium

Requer as duas distribuições assinadas, Playwright e uma conta sem privilégios.
Não grava nos pacotes, não substitui uma instalação existente e não publica o Gestor.
"""

import argparse
import base64
from contextlib import closing, contextmanager
from dataclasses import dataclass
import hashlib
import http.client
import json
import os
from pathlib import Path
import secrets
import socket
import sqlite3
import subprocess
import sys
import tempfile
import time
from unittest.mock import patch
from urllib.parse import urlsplit
from zipfile import ZipFile

from playwright.sync_api import expect, sync_playwright

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND))
from control import auth, portal, saas, upgrade, web, worker


def digest(data):
    return hashlib.sha256(data).hexdigest()


@dataclass(frozen=True)
class Release:
    version: str
    archive: Path
    sha: str
    modules: dict

    @classmethod
    def read(cls, packages, version, full):
        archive = packages / f"GESTOR-XUI-UPGRADE-{version}.zip"
        # Derive expectations directly from the distributed bytes, independently
        # of the runtime loader. Signature acceptance is checked by the updater.
        with ZipFile(archive) as src:
            assert json.loads(src.read("manifest.json"))["version"] == version
            names = {"admin": "runtime/web.py", "portal": "runtime/portal.py"}
            assert all((name in src.namelist()) == full for name in names.values())
            modules = {
                service: digest(src.read(name)) if full else None
                for service, name in names.items()
            }
        return cls(version, archive, digest(archive.read_bytes()), modules)


def create_account(db, key):
    web.setup(db)
    seed = secrets.token_bytes(20)
    password = secrets.token_urlsafe(24)
    with closing(auth.dbopen(db)) as conn:
        portal.init(conn)
        saas.dispatch(
            conn, key, "ensaio", "saas.settings", {"base_domain": "localhost"}, "setup"
        )
        auth.add(
            conn,
            key,
            dict(
                username="ensaio",
                password=password,
                role="owner",
                seed=base64.b32encode(seed).decode(),
                otp=auth.totp(seed, auth.now() // 30 - 1),
            ),
        )
        conn.commit()
    return seed, password


def database(db, migrated):
    # A rollback switches code while keeping the additive index in the active DB.
    # A pre-installation restore must instead have the original schema.
    with closing(sqlite3.connect(db.as_uri() + "?mode=ro", uri=True)) as conn:
        assert conn.execute("PRAGMA integrity_check").fetchall() == [("ok",)]
        assert conn.execute(
            "SELECT role FROM admins WHERE name='ensaio'"
        ).fetchone() == ("owner",)
        columns = [
            row[2]
            for row in conn.execute("PRAGMA index_info(portal_orders_company_time_v1)")
        ]
        assert columns == (["company_id", "created_at", "id"] if migrated else [])


def catalog(up, release):
    status = up.status()
    assert status["version"] == release.version and status["sha256"] == release.sha
    assert not status["pending"]
    assert up.current.resolve(strict=True) == up.releases / release.sha
    return status


def local_ports():
    with closing(socket.socket()) as a, closing(socket.socket()) as b:
        for s in (a, b):
            s.bind(("127.0.0.1", 0))
        return a.getsockname()[1], b.getsockname()[1]


def runtime(origin, service, release):
    u = urlsplit(origin)
    with closing(http.client.HTTPConnection("127.0.0.1", u.port, timeout=4)) as conn:
        conn.request("GET", "/health/runtime", headers={"Host": u.netloc})
        response = conn.getresponse()
        if response.status != 200:
            return False
        data = json.loads(response.read(16384))
    expected = release.modules[service]
    return (
        data.get("ok") is True
        and data.get("version") == release.version
        and data.get("sha256") == release.sha
        and data.get("backend") is (expected is not None)
        and "module_sha256" in data
        and data["module_sha256"] == expected
    )


class Services:
    """Run the deployed CLI in three independent processes, including on restart."""

    def __init__(self, root, db, key, pub):
        self.root = root
        self.db = db
        self.key = key
        self.pub = pub
        self.queue = root / "fila"
        self.admin_port, self.portal_port = local_ports()
        self.admin = f"http://127.0.0.1:{self.admin_port}"
        self.portal = f"http://localhost:{self.portal_port}"
        self.procs = {}
        self.suite = worker.suite_health(
            self.admin, self.admin_port, self.portal, self.portal_port
        )

    def stop(self):
        for p in self.procs.values():
            if p.poll() is None:
                p.terminate()
        for p in self.procs.values():
            try:
                p.wait(timeout=10)
            except subprocess.TimeoutExpired:
                p.kill()
                p.wait(timeout=5)
        self.procs.clear()

    def start(self, release):
        assert not self.procs
        common = ["--db", self.db]
        admin = [
            "--root",
            self.root,
            "--queue",
            self.queue,
            "--origin",
            self.admin,
            "--port",
            str(self.admin_port),
        ]
        portal_args = [
            "--root",
            self.root / "current" / "portal",
            "--origin",
            self.portal,
            "--port",
            str(self.portal_port),
        ]
        worker_args = [
            *admin,
            "--portal-origin",
            self.portal,
            "--portal-port",
            str(self.portal_port),
        ]
        for service, key, args in (
            ("portal", self.key, portal_args),
            ("admin", self.key, admin),
            ("worker", self.pub, worker_args),
        ):
            self.procs[service] = subprocess.Popen(
                [
                    sys.executable,
                    "-m",
                    "control",
                    service,
                    "--key",
                    key,
                    *common,
                    *args,
                ],
                cwd=BACKEND,
                stdin=subprocess.DEVNULL,
            )
        self.verify(release)

    def verify(self, release):
        deadline = time.monotonic() + 30
        checks = {}
        while time.monotonic() < deadline:
            for name, p in self.procs.items():
                if p.poll() is not None:
                    raise AssertionError(
                        f"Serviço {name} encerrou com código {p.returncode}"
                    )
            try:
                checks = {
                    "fila": self.queue.is_dir(),
                    "admin": runtime(self.admin, "admin", release),
                    "portal": runtime(self.portal, "portal", release),
                }
                if all(checks.values()):
                    checks["interfaces"] = self.suite((self.root / "current").resolve())
                    if checks["interfaces"]:
                        return
            except (OSError, http.client.HTTPException, ValueError):
                pass
            time.sleep(0.15)
        raise AssertionError(
            f"Saúde divergente em {release.version}. Conferências {checks}"
        )

    @contextmanager
    def running(self, release):
        try:
            self.start(release)
            yield
        finally:
            self.stop()


def button(page, label):
    return page.get_by_role("button", name=label, exact=True)


def current_page(page, service, release):
    page.goto(service.admin + "/#upgrades")
    page.reload()
    page.locator("[name=package]").wait_for()
    assert (
        urlsplit(page.evaluate("document.baseURI")).path == f"/releases/{release.sha}/"
    )


def report(page, *, full):
    # Inspect only responses generated by the authenticated UI on an empty
    # temporary company database. Do not extract or replay browser credentials.
    with page.expect_response(
        lambda r: urlsplit(r.url).path == "/api/saas.read"
    ) as event:
        page.locator('a[href="/#relatorios"]').click()
    response = event.value
    assert response.ok
    if full:
        assert response.json().get("order_report") is True
        with page.expect_response(
            lambda r: urlsplit(r.url).path == "/api/saas.read"
        ) as values:
            page.locator("select[name=report]").select_option("orders")
        assert values.value.ok
        data = values.value.json()
        assert data["available"] and data["count"] == 0 and data["rows"] == []
        page.get_by_text("Nenhum pedido nesta seleção.", exact=True).wait_for()
    else:
        assert "order_report" not in response.json()
    page.locator('a[href="/#upgrades"]').click()
    page.locator("[name=package]").wait_for()


def drill(page, services, pub, backup, expected, live):
    target = services.root / "drills"
    before = set(target.iterdir()) if target.exists() else set()
    row = page.get_by_role("row").filter(has_text=backup)
    row.get_by_role("button", name="Ensaiar restauração", exact=True).click()
    button(page, "Confirmar").click()
    expect(
        page.get_by_text("Os dados ativos foram preservados.", exact=False)
    ).to_be_visible(timeout=45000)
    copies = set(target.iterdir()) - before
    assert len(copies) == 1
    restored = copies.pop()
    db = restored / "control.sqlite"
    catalog(upgrade.Updater(restored, pub, db_path=db), expected)
    database(db, expected.modules["admin"] is not None)
    database(services.db, True)
    services.verify(live)
    return restored


def browser_flow(page, services, up, old, new, seed, password):
    page.set_default_timeout(15000)
    page.goto(services.admin + "/#upgrades")
    page.fill("[name=username]", "ensaio")
    page.fill("[name=password]", password)
    page.fill("[name=otp]", auth.totp(seed, auth.now() // 30))
    button(page, "Entrar").click()
    page.locator('a[href="/#upgrades"]').click()
    report(page, full=False)
    original = catalog(up, old)
    database(services.db, False)
    page.set_input_files("[name=package]", new.archive)
    button(page, "Validar pacote").click()
    expect(page.get_by_text(new.sha, exact=True)).to_be_visible()
    assert catalog(up, old)["backups"] == original["backups"]
    button(page, "Instalar versão").click()
    button(page, "Confirmar").click()
    back = button(page, "Voltar à versão " + old.version)
    expect(back).to_be_visible(timeout=45000)
    # Check the live switch before any process restarts.
    services.verify(new)
    active = catalog(up, new)
    assert active["previous"] == old.version
    assert active["backups"][1:] == original["backups"]
    database(services.db, True)
    current_page(page, services, new)
    report(page, full=True)
    print(
        "OK · instalação pelo navegador, migração, módulos assinados e duas APIs sem reinício",
        flush=True,
    )

    services.stop()
    services.start(new)
    current_page(page, services, new)
    report(page, full=True)
    drill(page, services, services.pub, active["backups"][0], old, new)
    print(
        "OK · reinício dos três serviços e restauração isolada da base anterior",
        flush=True,
    )

    back.click()
    button(page, "Confirmar").click()
    expect(page.get_by_text("Versão alterada.", exact=False)).to_be_visible(
        timeout=45000
    )
    services.verify(old)
    previous = catalog(up, old)
    assert previous["backups"][1:] == active["backups"]
    database(services.db, True)
    current_page(page, services, old)
    report(page, full=False)
    restored = drill(page, services, services.pub, previous["backups"][0], new, old)
    catalog(up, old)
    print(
        "OK · reversão via painel, índice aditivo preservado e restauração da versão completa",
        flush=True,
    )
    return restored


def run(packages, chrome):
    if not __debug__:
        raise RuntimeError("Execute com as asserções do Python habilitadas.")
    if os.geteuid() == 0:
        raise RuntimeError("Use uma conta sem privilégios.")
    old = Release.read(packages, "0.2.2", False)
    new = Release.read(packages, "0.3.2", True)
    clean = {k: v for k, v in os.environ.items() if not k.startswith("GESTOR_")}
    clean["PYTHONDONTWRITEBYTECODE"] = "1"
    with (
        tempfile.TemporaryDirectory(prefix="gestor-full-") as tmp,
        patch.dict(os.environ, clean, clear=True),
    ):
        base = Path(tmp).resolve()
        db = base / "control.sqlite"
        root = base / "instalacao"
        key = base / "dados.key"
        key.write_bytes(secrets.token_bytes(32))
        key.chmod(0o600)
        seed, password = create_account(db, key.read_bytes())

        def trust(name):
            f = base / name
            f.write_bytes((packages / name).read_bytes())
            f.chmod(0o600)
            return f

        legacy = upgrade.Updater(root, trust("assinatura-022.pem"), db_path=db)
        legacy.install(old.archive.read_bytes(), old.sha)
        catalog(legacy, old)
        pub = trust("assinatura-032.pem")
        os.environ["GESTOR_RUNTIME_KEY"] = str(pub)
        os.environ["GESTOR_UPGRADE_HISTORY"] = str(trust("historico-032.json"))
        up = upgrade.Updater(root, pub, db_path=db)
        services = Services(root, db, key, pub)
        with services.running(old), sync_playwright() as playwright:
            browser = playwright.chromium.launch(executable_path=chrome, headless=True)
            try:
                context = browser.new_context(
                    viewport={"width": 1440, "height": 960}, service_workers="block"
                )
                context.route(
                    "**/*",
                    lambda route: (
                        route.continue_()
                        if route.request.url.startswith(services.admin + "/")
                        else route.abort()
                    ),
                )
                page = context.new_page()
                errors = []
                page.on("pageerror", lambda error: errors.append(type(error).__name__))
                restored = browser_flow(page, services, up, old, new, seed, password)
                assert not errors, errors
            finally:
                browser.close()
        # Reuse only the ephemeral local data key. Backups do not contain it.
        recovered = Services(restored, restored / "control.sqlite", key, pub)
        with recovered.running(new):
            database(recovered.db, True)
            print(
                "OK · cópia restaurada iniciou worker e APIs com os dois módulos esperados",
                flush=True,
            )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(
        description="Ensaio isolado da atualização completa 0.3.2"
    )
    parser.add_argument("packages", type=Path)
    parser.add_argument("--chrome", default=os.environ.get("CHROMIUM"))
    args = parser.parse_args()
    run(args.packages.resolve(), args.chrome)
