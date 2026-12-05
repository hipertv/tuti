"""Instala pelo navegador os próprios pacotes distribuídos. Usa estado e conta efêmeros."""

import argparse, base64, hashlib, os, secrets, socket, subprocess, sys, tempfile, time
from pathlib import Path
from contextlib import closing
from playwright.sync_api import sync_playwright, expect
from control import auth, portal, web, upgrade, saas, worker


def run(packages, chrome):
    with tempfile.TemporaryDirectory() as tmp, closing(socket.socket()) as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
        s.close()
        with closing(socket.socket()) as second:
            second.bind(("127.0.0.1", 0))
            portal_port = second.getsockname()[1]
        public = f"http://localhost:{portal_port}"
        path = Path(tmp)
        db = path / "control.sqlite"
        root = path / "releases-root"
        sock = path / "fila"
        key = path / "data.key"
        key.write_bytes(secrets.token_bytes(32))
        key.chmod(0o600)
        pub = packages / "homologacao-publica.pem"
        origin = f"http://127.0.0.1:{port}"
        web.setup(db)
        seed = secrets.token_bytes(20)
        pw = secrets.token_urlsafe(24)
        with closing(auth.dbopen(db)) as c:
            portal.init(c)
            saas.dispatch(
                c,
                key.read_bytes(),
                "teste",
                "saas.settings",
                {"base_domain": "localhost"},
                "setup-test",
            )
            auth.add(
                c,
                key.read_bytes(),
                dict(
                    username="teste",
                    password=pw,
                    role="owner",
                    seed=base64.b32encode(seed).decode(),
                    otp=auth.totp(seed, auth.now() // 30 - 1),
                ),
            )
        up = upgrade.Updater(root, pub, db_path=db)
        raw = (packages / "Gestor-Web-0.2.0.zip").read_bytes()
        up.install(raw, hashlib.sha256(raw).hexdigest())
        raw = (packages / "Gestor-Web-0.2.1.zip").read_bytes()
        up.install(raw, hashlib.sha256(raw).hexdigest())
        assert up.status()["version"] == "0.2.1"
        candidate = (packages / "GESTOR-XUI-UPGRADE-0.2.2.zip").read_bytes()
        try:
            up.preview(candidate)
        except upgrade.UpgradeError:
            pass
        else:
            raise AssertionError(
                "A confiança anterior não deve aceitar a assinatura nova."
            )
        history = path / "historico.json"
        history.write_bytes((packages / "historico-022.json").read_bytes())
        history.chmod(0o600)
        os.environ[upgrade.HISTORY_ENV] = str(history)
        pub = packages / "assinatura-022.pem"
        up = upgrade.Updater(root, pub, db_path=db)
        assert up.status()["version"] == "0.2.1"
        args = [
            "--db",
            db,
            "--root",
            root,
            "--queue",
            sock,
            "--origin",
            origin,
            "--port",
            str(port),
        ]
        procs = []
        try:
            procs.append(
                subprocess.Popen(
                    [
                        sys.executable,
                        "-m",
                        "control",
                        "portal",
                        "--key",
                        key,
                        "--root",
                        root / "current" / "portal",
                        "--db",
                        db,
                        "--origin",
                        public,
                        "--port",
                        str(portal_port),
                    ]
                )
            )
            args.extend(["--portal-origin", public, "--portal-port", str(portal_port)])
            for name, k in [("worker", pub), ("admin", key)]:
                procs.append(
                    subprocess.Popen(
                        [sys.executable, "-m", "control", name, "--key", k, *args]
                    )
                )
            for i in range(80):
                if sock.exists() and worker.suite_health(
                    origin, port, public, portal_port
                )(root.joinpath("current").resolve()):
                    break
                time.sleep(0.1)
            else:
                raise AssertionError("Inicialização local indisponível")
            with sync_playwright() as pwapi:
                browser = pwapi.chromium.launch(executable_path=chrome, headless=True)
                page = browser.new_page(viewport={"width": 1440, "height": 960})
                page.set_default_timeout(10000)
                errors = []
                page.on("pageerror", lambda e: errors.append(type(e).__name__))
                page.goto(origin + "/#upgrades")
                page.fill("[name=username]", "teste")
                page.fill("[name=password]", pw)
                page.fill("[name=otp]", auth.totp(seed, auth.now() // 30))

                def click(name):
                    page.get_by_role("button", name=name, exact=True).first.click()

                click("Entrar")
                page.locator('a[href="/#upgrades"]').click()
                page.set_input_files(
                    "[name=package]", packages / "GESTOR-XUI-UPGRADE-0.2.2.zip"
                )
                click("Validar pacote")
                click("Instalar versão")
                click("Confirmar")
                back = page.get_by_role("button", name="Voltar à versão 0.2.1")
                expect(back).to_be_visible(timeout=25000)
                assert up.status()["version"] == "0.2.2"
                page.reload()
                expect(back).to_be_visible()
                assert worker.suite_health(origin, port, public, portal_port)(
                    root.joinpath("current").resolve()
                )
                if os.getenv("GESTOR_TEST_SCREEN"):
                    page.screenshot(path=os.environ["GESTOR_TEST_SCREEN"])
                click("Ensaiar restauração")
                click("Confirmar")
                expect(
                    page.get_by_text("Os dados ativos foram preservados.", exact=False)
                ).to_be_visible(timeout=25000)
                assert any((root / "drills").iterdir())
                back.click()
                click("Confirmar")
                expect(page.get_by_text("Versão alterada.", exact=False)).to_be_visible(
                    timeout=25000
                )
                assert up.status()["version"] == "0.2.1"
                assert not errors, errors
                browser.close()
            result = up.restore_copy(up.status()["backups"][0], path / "isolado")
            assert result["isolated"] and result["control_copy"]
            print(
                "OK • login MFA, prévia, instalação 0.2.2, sonda HTTP, reversão 0.2.1 e restauração isolada"
            )
        finally:
            for p in procs:
                p.terminate()
            for p in procs:
                p.wait(timeout=10)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("packages", type=Path)
    parser.add_argument("--chrome", default=None)
    args = parser.parse_args()
    run(args.packages.resolve(), args.chrome)
