"""Compatibilidade real da central instalada na transição 0.3.1.

Após conferir a procedência da distribuição atual, execute na raiz do projeto
    python -B backend/tests/browser_previous_host.py releases --chrome /caminho/do/chromium

Usa o código da transição antiga, inclusive adaptador, instalador de pacotes,
worker e APIs. Os únicos arquivos adicionais nessa cópia são três auxiliares
de ensaio. Os dois upgrades recebem a mesma assinatura temporária do operador.
Não instala unidades, acessa a VPS ou modifica os pacotes de entrada.
"""

import argparse
from contextlib import closing
import hashlib
import http.client
import io
import json
import os
from pathlib import Path
import secrets
import shutil
import socket
import sys
import tempfile
from unittest.mock import patch
from urllib.parse import urlsplit
from zipfile import ZipFile

from cryptography.hazmat.primitives import serialization as pem
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from playwright.sync_api import sync_playwright

HERE = Path(__file__).resolve().parent
PIN = "6333328f017aa5634bb8f6e1d3971051117e494ae8bcd6785fa77eba3641b66d"
OLD, NEW = "0.3.1", "0.3.2"


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def unpack(source, base):
    raw = (source / ("GESTOR-XUI-TRANSICAO-" + OLD + ".zip")).read_bytes()
    if sha(raw) != PIN:
        raise ValueError("O ZIP de transição diverge da referência histórica.")
    with ZipFile(io.BytesIO(raw)) as z:
        for name in z.namelist():
            if not name.startswith(("Transicao/backend/", "Transicao/releases/")):
                continue
            target = base / name.removeprefix("Transicao/")
            assert target.resolve().is_relative_to(base)
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(z.read(name))
    scripts = base / "backend/tests"
    scripts.mkdir()
    for name in ("browser_full.py", "browser_mounted_upgrade.py", "test_mount.py"):
        shutil.copyfile(HERE / name, scripts / name)
    return scripts


def packages(source, base):
    from browser_full import Release
    from control import resign, upgrade

    key = Ed25519PrivateKey.generate()
    private = base / "sign.pem"
    public = base / "verify.pem"
    private.write_bytes(
        key.private_bytes(pem.Encoding.PEM, pem.PrivateFormat.PKCS8, pem.NoEncryption())
    )
    private.chmod(0o600)
    public.write_bytes(
        key.public_key().public_bytes(
            pem.Encoding.PEM, pem.PublicFormat.SubjectPublicKeyInfo
        )
    )
    public.chmod(0o444)
    results = []
    for version in (OLD, NEW):
        archive = "GESTOR-XUI-UPGRADE-" + version + ".zip"
        name = "assinatura-" + version.replace(".", "") + ".pem"
        original, authority = source / archive, source / name
        raw = original.read_bytes()
        if version == OLD:
            for path in (original, authority):
                assert path.read_bytes() == (base / "releases" / path.name).read_bytes()
        verified = upgrade._verify(raw, resign._public(authority))
        assert (
            verified[0]["version"] == version and verified[0]["product"] == upgrade.FULL
        )
        resign.resign(
            original,
            authority,
            sha(raw),
            private,
            public,
            base / archive,
            allow_backend=True,
        )
        assert (
            upgrade._verify((base / archive).read_bytes(), key.public_key()) == verified
        )
        assert original.read_bytes() == raw
        print("Distribuição", version, sha(raw))
        results.append(Release.read(base, version, True))
    private.unlink()
    old, new = results
    assert new.modules != old.modules
    with ZipFile(old.archive) as a, ZipFile(new.archive) as b:
        if NEW == "0.3.3":
            changed = {name for name in a.namelist() if a.read(name) != b.read(name)}
            assert changed == {"manifest.json", "manifest.sig", "runtime/auth.py", "runtime/web.py", "public/app.js"}
        else:
            assert a.read("runtime/saas.py") != b.read("runtime/saas.py")
    return public, old, new


def check_catalog(origin, version):
    # Verifica a mudança de comportamento do portal através da rota montada.
    with closing(
        http.client.HTTPConnection("127.0.0.1", urlsplit(origin).port, timeout=5)
    ) as c:
        c.request(
            "POST",
            "/gestor-saas/api/catalog",
            b"{}",
            {
                "Host": urlsplit(origin).netloc,
                "Origin": origin,
                "Content-Type": "application/json",
            },
        )
        r = c.getresponse()
        assert r.status == 200
        value = json.loads(r.read())
    assert value["base_domain"] == "localhost"
    if version != "0.3.1":
        assert value["order_history"] is True
    else:
        assert "order_history" not in value


def run(source, chrome, after_install=None):
    if not __debug__ or os.geteuid() == 0:
        raise RuntimeError("Use Python sem otimização e uma conta sem privilégios.")
    clean = {
        k: v
        for k, v in os.environ.items()
        if not k.startswith(("GESTOR_", "PYTHONPATH"))
    }
    clean["PYTHONDONTWRITEBYTECODE"] = "1"
    with (
        patch.dict(os.environ, clean, clear=True),
        tempfile.TemporaryDirectory() as tmp,
        closing(socket.socket()) as sock,
    ):
        base = Path(tmp)
        scripts = unpack(source, base)
        sys.path[:0] = [str(scripts), str(base / "backend")]
        import browser_mounted_upgrade as scenario
        import browser_full
        from control import mount, upgrade
        from test_mount import server

        assert browser_full.BACKEND == base / "backend"
        for module in (upgrade, mount, scenario, browser_full):
            assert Path(module.__file__).resolve().is_relative_to(base / "backend")
        public, old, new = packages(source, base)
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
        origin = f"http://localhost:{port}"
        root, db, key = base / "managed", base / "control.sqlite", base / "data.key"
        key.write_bytes(secrets.token_bytes(32))
        key.chmod(0o600)
        seed, password = browser_full.create_account(db, key.read_bytes())
        up = upgrade.Updater(root, public, db_path=db, backend=True)
        up.install(old.archive.read_bytes(), old.sha)
        observed = []

        class PreviousHost(scenario.MountedServices):
            def verify(self, release):
                super().verify(release)
                check_catalog(origin, release.version)
                if not observed or observed[-1] != release.version:
                    observed.append(release.version)

        services = PreviousHost(root, db, key, public, origin)
        observer = scenario.Observe(
            mount.app_for(origin, services.admin_port, services.portal_port)
        )
        os.environ.update(
            GESTOR_RUNTIME_KEY=str(public),
            GESTOR_PATH_MODE="YES",
            GESTOR_PORTAL_ORIGIN=origin,
            GESTOR_MOUNT_PORT=str(port),
        )
        with (
            patch.multiple(scenario, BASE=OLD, NEXT=NEW),
            server(observer, sock),
            services.running(old),
            sync_playwright() as pl,
        ):
            browser = pl.chromium.launch(executable_path=chrome, headless=True)
            try:
                page = browser.new_page(
                    service_workers="block", viewport={"width": 1360, "height": 900}
                )
                scenario.exercise(
                    page, services, observer, up, old, new, seed, password, after_install
                )
                assert observed == [OLD, NEW, OLD]
                services.stop()
                services.start(old)
                browser_full.database(db, True)
                browser_full.catalog(up, old)
                print(
                    "OK · Chromium",
                    browser.version,
                    "· hospedeiro da transição", OLD, "·",
                    " → ".join(observed),
                    "· APIs, portal, backups, reversão e reinício",
                )
            finally:
                browser.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "packages", type=Path, nargs="?", default=HERE.parents[1] / "releases"
    )
    parser.add_argument("--chrome", default=os.environ.get("CHROMIUM"))
    args = parser.parse_args()
    run(args.packages.resolve(), args.chrome)
