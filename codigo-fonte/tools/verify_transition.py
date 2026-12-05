"""Exercita as quatro versões entregues com o backend 0.1.1 original em diretório efêmero."""

import argparse, hashlib, json, os, subprocess, sys, tempfile
from contextlib import closing
from pathlib import Path

PROJECT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT / "backend"))
from control import migrate, upgrade, auth, saas
from overlay import tree

LEGACY = """
import hashlib,sys,secrets,os
from pathlib import Path
from contextlib import closing
from control import web,portal,auth,saas,upgrade
os.umask(0o077)
tmp,old=map(Path,sys.argv[1:])
db=tmp/'control.sqlite'
web.setup(db)
with closing(auth.dbopen(db)) as c:
    portal.init(c)
    key=secrets.token_bytes(32)
    saas.dispatch(c,key,'local','saas.settings',dict(base_domain='localhost',trial_hours=37),'config')
    plan=saas.dispatch(c,key,'local','saas.plan',dict(name='Ensaio de continuidade',amount_cents=1250,duration_days=30),'plan')['id']
    saas.dispatch(c,key,'local','saas.company',dict(name='Ensaio',slug='ensaio',email='titular@example.test',plan_id=plan,trial=True),'company')
up=upgrade.Updater(tmp/'worker',old/'homologacao-publica.pem',db_path=db)
for v in ['0.1.0','0.1.1']:
    raw=(old/f'Gestor-Web-{v}.zip').read_bytes()
    assert up.install(raw,hashlib.sha256(raw).hexdigest())['version']==v
"""


def sha(b):
    return hashlib.sha256(b).hexdigest()


def run(old):
    if not __debug__:
        raise RuntimeError("Ative as verificações do Python.")
    old = old.resolve()
    tree(old, old=True)
    os.umask(0o077)
    releases = PROJECT / "releases"
    with tempfile.TemporaryDirectory() as folder:
        tmp = Path(folder).resolve()
        subprocess.run(
            [sys.executable, "-B", "-c", LEGACY, tmp, old / "releases"],
            cwd=old / "backend",
            check=True,
            env={
                k: v
                for k, v in os.environ.items()
                if k in ("PATH", "HOME", "LANG", "LD_LIBRARY_PATH")
            },
        )
        db = tmp / "control.sqlite"
        trial = migrate.migrate(db, tmp / "dry")
        result = migrate.migrate(
            db, tmp / "apply", apply=True, stopped=True, expected=trial["origem_sha256"]
        )
        policy = tmp / "history.json"
        policy.write_bytes((releases / "confianca-anterior.json").read_bytes())
        os.environ[upgrade.HISTORY_ENV] = str(policy)
        u = upgrade.Updater(
            tmp / "worker", releases / "homologacao-publica.pem", db_path=db
        )
        assert u.status()["version"] == "0.1.1"
        hashes = {}
        for v in ("0.2.0", "0.2.1"):
            raw = (releases / f"Gestor-Web-{v}.zip").read_bytes()
            hashes[v] = sha(raw)
            assert u.install(raw, sha(raw))["version"] == v
            assert (tmp / "worker/current/portal/index.html").is_file()
            assert (tmp / "worker/current/gestor/index.html").is_file()
            if v == "0.2.0":
                assert u.rollback()["version"] == "0.1.1"
                # Reaplica a distribuição ativa após o ensaio de retorno.
                assert u.install(raw, sha(raw))["version"] == v
        assert u.rollback()["version"] == "0.2.0"
        assert u.install(raw, sha(raw))["version"] == "0.2.1"
        u.backup()
        restored = u.restore_copy(u.status()["backups"][0], tmp / "restore")
        assert (
            restored["isolated"]
            and restored["control_copy"]
            and restored["version"] == "0.2.1"
        )
        with closing(auth.dbopen(db)) as c:
            assert saas.settings(c)["trial_hours"] == 37
            assert (
                c.execute(
                    "SELECT count(*) FROM saas_companies WHERE slug=?", ("ensaio",)
                ).fetchone()[0]
                == 1
            )
        return dict(
            versoes=["0.1.0", "0.1.1", "0.2.0", "0.2.1"],
            pacotes=hashes,
            migracao=result["status"],
            tabelas_preservadas=result["tabelas_preservadas"],
            linhas_preservadas=result["linhas_preservadas"],
            retornos=["0.1.1", "0.2.0"],
            reinstalacao=True,
            restauracao_isolada=True,
            origem="distribuição anterior de homologação, banco temporário criado pelo backend 0.1.1",
        )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--old", required=True, type=Path)
    print(json.dumps(run(parser.parse_args().old), ensure_ascii=False, indent=2))
