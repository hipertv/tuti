"""Publicação e reversão em destino descartável, com autorização específica do ensaio.

Requer os builds de frontend/dist e frontend/portal/dist, Playwright e Chromium.
Não usa configuração, chaves ou pasta pública de uma instalação existente.
"""

import base64
import contextlib
import hashlib
import json
import os
import secrets
import socket
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

import uvicorn
from cryptography.hazmat.primitives import serialization as ser
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from playwright.sync_api import expect, sync_playwright

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND))
from control import auth, bundle, upgrade, web


def exercise(page, origin, password, seed, approve, index, initial):
    errors = []
    page.on("pageerror", lambda e: errors.append(type(e).__name__))
    page.route(
        "**/*",
        lambda route: (
            route.continue_()
            if route.request.url.startswith(origin + "/")
            else route.abort()
        ),
    )
    page.set_default_timeout(15000)

    def button(name):
        return page.get_by_role("button", name=name, exact=True)

    page.goto(origin + "/#upgrades")
    page.fill("[name=username]", "test-owner")
    page.fill("[name=password]", password)
    page.fill("[name=otp]", auth.totp(seed, auth.now() // 30))
    button("Entrar").click()
    button("Conferir publicação").click()
    expect(button("Conferir novamente")).to_be_visible()
    expect(button("Publicar Gestor React")).to_have_count(0)
    assert index.read_bytes() == initial
    approve(page)
    assert index.read_bytes() == initial
    button("Publicar Gestor React").click()
    button("Cancelar").click()
    assert index.read_bytes() == initial
    button("Publicar Gestor React").click()
    button("Confirmar publicação").click()
    expect(page.locator("main>.feedback")).to_contain_text("Operação processada")
    assert index.read_bytes() != initial
    button("Conferir publicação").click()
    button("Reverter publicação").click()
    button("Confirmar reversão").click()
    expect(page.locator("dialog[open]")).to_have_count(0)
    button("Conferir publicação").wait_for()
    assert index.read_bytes() == initial
    assert not errors


def main(offline):
    with tempfile.TemporaryDirectory() as td, socket.socket() as sock:
        base = Path(td)
        root, db, queue = base / "managed", base / "control.sqlite", base / "queue"
        public = base / "domain-v1" / "public"
        public.mkdir(parents=True, mode=0o700)
        index = public / "index.html"
        initial = b'<!doctype html><html lang="pt-BR"><head><title>Ensaio</title></head><body>Versao anterior do ensaio</body></html>'
        index.write_bytes(initial)
        private, trust = base / "sign.pem", base / "verify.pem"
        signer = Ed25519PrivateKey.generate()
        private.write_bytes(
            signer.private_bytes(
                ser.Encoding.PEM, ser.PrivateFormat.PKCS8, ser.NoEncryption()
            )
        )
        private.chmod(0o600)
        trust.write_bytes(
            signer.public_key().public_bytes(
                ser.Encoding.PEM, ser.PublicFormat.SubjectPublicKeyInfo
            )
        )
        trust.chmod(0o400)
        key, seed, password = (
            secrets.token_bytes(32),
            secrets.token_bytes(20),
            secrets.token_urlsafe(24),
        )
        web.setup(db)
        with contextlib.closing(auth.dbopen(db)) as conn:
            auth.add(
                conn,
                key,
                {
                    "username": "test-owner",
                    "password": password,
                    "role": "owner",
                    "seed": base64.b32encode(seed).decode(),
                    "otp": auth.totp(seed, auth.now() // 30 - 1),
                },
            )
        bundle.build(
            BACKEND.parent / "frontend",
            private,
            base / "packages",
            version="0.2.2",
            minimum="0.0.0",
            notes="Ensaio local de publicação e reversão.",
        )
        raw = (base / "packages" / "GESTOR-XUI-UPGRADE-0.2.2.zip").read_bytes()
        digest = hashlib.sha256(raw).hexdigest()
        up = upgrade.Updater(root, trust, db_path=db)
        up.install(raw, digest)
        sock.bind(("127.0.0.1", 0))
        origin = "http://127.0.0.1:" + str(sock.getsockname()[1])
        app = web.app_for(db, key, origin, root, queue)
        server = uvicorn.Server(
            uvicorn.Config(app, log_level="error", access_log=False)
        )
        thread = threading.Thread(
            target=server.run, kwargs={"sockets": [sock]}, daemon=True
        )
        env = {k: v for k, v in os.environ.items() if not k.startswith("GESTOR_")}
        env["GESTOR_PUBLIC_DIR"] = str(public)
        if offline:
            operator = Ed25519PrivateKey.generate()
            signing = base / "operator-private.pem"
            trusted = base / "operator-public.pem"
            signing.write_bytes(
                operator.private_bytes(
                    ser.Encoding.PEM, ser.PrivateFormat.PKCS8, ser.NoEncryption()
                )
            )
            signing.chmod(0o600)
            trusted.write_bytes(
                operator.public_key().public_bytes(
                    ser.Encoding.PEM, ser.PublicFormat.SubjectPublicKeyInfo
                )
            )
            trusted.chmod(0o444)
            env["GESTOR_PUBLIC_APPROVAL_KEY_FILE"] = str(trusted)
        else:
            env["GESTOR_PUBLIC_APPROVAL"] = str(base / "approval.json")

        def approve(page):
            def button(label):
                return page.get_by_role("button", name=label, exact=True)

            if not offline:
                expect(button("Baixar pedido de autorização")).to_have_count(0)
                subprocess.run(
                    [
                        sys.executable,
                        "-m",
                        "control.publication",
                        "approve",
                        "--root",
                        root,
                        "--key",
                        trust,
                        "--sha256",
                        digest,
                        "--confirm-compatibility",
                    ],
                    cwd=BACKEND,
                    env=env,
                    check=True,
                    stdout=subprocess.DEVNULL,
                )
                button("Conferir novamente").click()
                return

            request_file = base / "request.json"
            approval_file = base / "approved.json"
            with page.expect_download() as download:
                button("Baixar pedido de autorização").click()
            download.value.save_as(request_file)
            download.value.delete()
            request = json.loads(request_file.read_text())
            assert request["package"] == digest
            assert request["previous_index"] == hashlib.sha256(initial).hexdigest()
            assert request["version"] == "0.2.2"
            subprocess.run(
                [
                    sys.executable,
                    "-m",
                    "control.publication",
                    "sign",
                    "--request",
                    request_file,
                    "--key",
                    signing,
                    "--sha256",
                    digest,
                    "--previous-index",
                    hashlib.sha256(initial).hexdigest(),
                    "--target-sha256",
                    request["target_sha256"],
                    "--confirm-compatibility",
                    "--out",
                    approval_file,
                ],
                cwd=BACKEND,
                env=env,
                check=True,
                stdout=subprocess.DEVNULL,
            )
            signed = json.loads(approval_file.read_text())
            assert signed["request"] == request

            def upload(document):
                page.set_input_files(
                    "[name=approval]",
                    {
                        "name": "response.json",
                        "mimeType": "application/json",
                        "buffer": json.dumps(document).encode(),
                    },
                )
                button("Importar autorização").click()

            # Pedido diferente não pode ser importado. A assinatura inválida é recusada no serviço.
            upload(dict(signed, request=dict(request, version="0.0.0")))
            expect(
                page.get_by_text("A autorização não corresponde", exact=False)
            ).to_be_visible()
            with page.expect_response(
                lambda r: r.url.endswith("/api/upgrade.public_approve")
            ) as rejection:
                upload(dict(signed, signature=base64.b64encode(bytes(64)).decode()))
            assert 400 <= rejection.value.status < 500
            expect(button("Publicar Gestor React")).to_have_count(0)
            assert index.read_bytes() == initial
            with contextlib.closing(auth.dbopen(db)) as conn:
                conn.execute("UPDATE sessions SET fresh=fresh-360")
            upload(signed)
            page.locator("dialog input[name=password]").fill(password)
            button("Reautenticar").click()
            expect(
                page.get_by_text("Autorização confirmada.", exact=False)
            ).to_be_visible()
            assert index.read_bytes() == initial
            expect(button("Baixar pedido de autorização")).to_have_count(0)

        proc = subprocess.Popen(
            [
                sys.executable,
                "-c",
                "import sys; from control.worker import serve; serve(*sys.argv[1:])",
                root,
                trust,
                db,
                queue,
            ],
            cwd=BACKEND,
            env=env,
        )
        thread.start()
        try:
            for _ in range(120):
                if queue.exists() and server.started:
                    break
                time.sleep(0.05)
            assert server.started and proc.poll() is None and queue.exists()
            with sync_playwright() as pl:
                browser = pl.chromium.launch(
                    executable_path=os.environ.get("CHROMIUM"), headless=True
                )
                try:
                    page = browser.new_page(
                        viewport={"width": 1280, "height": 900}, service_workers="block"
                    )
                    exercise(page, origin, password, seed, approve, index, initial)
                    if offline:
                        page.get_by_role("button", name="Conferir publicação").click()
                        expect(
                            page.get_by_role(
                                "button", name="Baixar pedido de autorização"
                            )
                        ).to_be_visible()
                        expect(
                            page.get_by_role("button", name="Publicar Gestor React")
                        ).to_have_count(0)
                        page.set_input_files("[name=approval]", base / "approved.json")
                        page.get_by_role("button", name="Importar autorização").click()
                        expect(
                            page.get_by_text(
                                "A autorização não corresponde", exact=False
                            )
                        ).to_be_visible()
                        assert index.read_bytes() == initial
                    print(
                        "Aprovação",
                        "assinada" if offline else "local",
                        "• publicação e reversão em pasta temporária • Chromium",
                        browser.version,
                    )
                finally:
                    browser.close()
        finally:
            proc.terminate()
            proc.wait(timeout=10)
            server.should_exit = True
            thread.join(timeout=5)


if __name__ == "__main__":
    main(False)
    main(True)
