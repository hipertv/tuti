"""Percorre as rotas montadas e o worker reais da 0.3.2 em loopback."""
from contextlib import closing
import os
from pathlib import Path
import secrets
import socket
import sqlite3
import sys
import tempfile
import time
from unittest.mock import patch
import uuid
import httpx

import browser_previous_host as host


def run():
    source = Path(__file__).resolve().parents[2] / "releases"
    with tempfile.TemporaryDirectory() as temp, closing(socket.socket()) as sock:
        base = Path(temp)
        sys.path[:0] = [str(host.unpack(source, base)), str(base / "backend")]
        from browser_full import catalog, create_account, database
        from browser_mounted_upgrade import MountedServices, Observe
        from control import auth, mount, upgrade
        from test_mount import server
        assert Path(upgrade.__file__).is_relative_to(base)
        public, old, new = host.packages(source, base)
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
        origin = f"http://localhost:{port}"
        db, key = base / "control.sqlite", base / "data.key"
        key.write_bytes(secrets.token_bytes(32))
        key.chmod(0o600)
        seed, password = create_account(db, key.read_bytes())
        manager = upgrade.Updater(base / "managed", public, db_path=db, backend=True)
        manager.install(old.archive.read_bytes(), old.sha)
        services = MountedServices(manager.root, db, key, public, origin)
        observer = Observe(mount.app_for(origin, services.admin_port, services.portal_port))
        os.environ.update(GESTOR_RUNTIME_KEY=str(public), GESTOR_PATH_MODE="YES",
                          GESTOR_PORTAL_ORIGIN=origin, GESTOR_MOUNT_PORT=str(port))
        with server(observer,sock),services.running(old),httpx.Client(base_url=origin,headers={"Origin":origin},trust_env=False,timeout=60) as client:
            def api(action, data=None, package=None, sha=""):
                headers = {"X-Request-ID":str(uuid.uuid4())}
                if package is None:
                    return client.post("/gestor-admin/api/"+action,headers=headers,json=data or {})
                headers.update({"Content-Type":"application/octet-stream","X-Package-SHA256":sha})
                return client.post("/gestor-admin/api/"+action,headers=headers,content=package)

            def next_code():
                with closing(sqlite3.connect(db)) as conn:
                    last = conn.execute("SELECT last_step FROM admins WHERE name='ensaio'").fetchone()[0]
                while auth.now() // 30 <= last:
                    time.sleep(0.25)
                return auth.totp(seed, auth.now() // 30)

            def login(code):
                data={"username":"ensaio","password":password}
                if code:
                    data["otp"]=next_code()
                response=api("auth.login",data)
                response.raise_for_status()
                assert "path=/gestor-admin/" in response.headers["set-cookie"].lower()
                client.headers["X-CSRF"]=response.json()["csrf"]
                return response.json()

            assert login(True)["fresh"]
            original=(source / new.archive.name).read_bytes()
            assert api("upgrade.preview",package=original,sha=host.sha(original)).status_code==409
            raw=new.archive.read_bytes()
            preview=api("upgrade.preview",package=raw,sha=new.sha)
            preview.raise_for_status()
            assert preview.json()["version"]==new.version
            observer.paths.clear()
            result=api("upgrade.install",package=raw,sha=new.sha)
            result.raise_for_status()
            assert result.json()["version"]==new.version
            observer.check_worker(new)
            services.verify(new)
            status=catalog(manager,new)
            assert status["previous"]==old.version and status["backups"]
            probe=base/"restaurado"
            assert manager.restore_copy(status["backups"][0],probe)["version"]==old.version
            database(probe/"control.sqlite",True)
            assert client.get("/gestor-admin/").is_success
            assert client.post("/gestor-saas/api/catalog",json={}).json()["order_history"]
            assert api("auth.loginPolicy").json()=={"required":True}
            assert api("auth.setLoginPolicy",{"required":False,"password":password,"otp":next_code()}).json()=={"required":False}
            assert api("auth.me").status_code==401
            assert not login(False)["fresh"]
            weak = httpx.Client(base_url=origin,headers={"Origin":origin},trust_env=False)
            weak.post("/gestor-admin/api/auth.login",json={"username":"ensaio","password":password}).raise_for_status()
            assert weak.post("/gestor-admin/api/auth.me",json={}).is_success
            assert api("upgrade.rollback").status_code==428
            assert api("auth.reauth",{"password":password}).status_code==401
            assert api("auth.reauth",{"password":password,"otp":next_code()}).json()["fresh"]
            assert api("saas.settings",{"trial_hours":7}).is_success
            services.stop()
            services.start(new)
            assert api("auth.loginPolicy").json()=={"required":False}
            observer.paths.clear()
            result=api("upgrade.rollback")
            result.raise_for_status()
            assert result.json()["version"]==old.version
            observer.check_worker(old)
            services.verify(old)
            database(db,True)
            catalog(manager,old)
            assert weak.post("/gestor-admin/api/auth.me",json={}).status_code==401
            weak.close()
            assert api("auth.login",{"username":"ensaio","password":password}).status_code==401
            assert api("saas.read").json()["settings"]["trial_hours"]==7
            assert login(True)["fresh"]
            print("OK · central 0.3.2, assinatura local, recusa da chave de origem, prévia, instalação 0.3.3, sondas dos dois caminhos, backup e restauração isolada.")
            print("OK · login só com senha, exigência de MFA para retorno, reinício das APIs locais, preferência persistente, retorno 0.3.2 com TOTP, sessão sem MFA recusada pela versão antiga e dados de teste preservados.")


if __name__ == "__main__":
    clean = {k:v for k,v in os.environ.items() if not k.startswith(("GESTOR_","PYTHONPATH"))}
    clean["PYTHONDONTWRITEBYTECODE"]="1"
    with patch.dict(os.environ,clean,clear=True), patch.multiple(host, OLD="0.3.2",NEW="0.3.3",PIN="8a5a9fd6cd13a6e7f269c6ae3ec18d81ecc521a14080994a4e2fa5ffde853150"):
        run()
