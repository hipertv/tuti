"""Integração opcional com a distribuição 0.1.1 previamente conferida pelo mantenedor."""

import argparse
import base64
import json
import os
import secrets
import shutil
import subprocess
import sys
import tempfile
import uuid
from contextlib import closing
from pathlib import Path

HERE = Path(__file__).resolve()
CURRENT = HERE.parents[1]


def verify(ok):
    if not ok:
        raise RuntimeError("Falha na conferência local da transição.")


def phase(work, mode):
    # Cada fase carrega os módulos de uma única revisão.
    sys.path.insert(0, str(Path.cwd()))
    from control import auth, portal, saas, web

    verify(Path(web.__file__).resolve().parent == Path.cwd() / "control")
    path = work / ("restaurado.sqlite" if mode == "read-old" else "controle.sqlite")
    material = work / "efemero"
    if mode == "seed":
        material.write_bytes(secrets.token_bytes(76))
        web.setup(path)
    data = material.read_bytes()
    key, seed, pw = data[:32], data[32:52], data[52:].hex()
    with closing(auth.dbopen(path)) as db:
        if mode == "seed":
            portal.init(db)
            auth.add(
                db,
                key,
                {
                    "username": "local",
                    "role": "owner",
                    "password": pw,
                    "seed": base64.b32encode(seed).decode(),
                    "otp": auth.totp(seed, auth.now() // 30 - 1),
                },
            )

            def save(action, values):
                return saas.dispatch(
                    db, key, "local", "saas." + action, values, str(uuid.uuid4())
                )

            save("settings", {"base_domain": "example.test", "trial_hours": 7})
            plan = save(
                "plan", {"name": "Ensaio", "amount_cents": 999, "duration_days": 30}
            )["id"]
            cid = save(
                "company",
                {
                    "name": "Local",
                    "slug": "local",
                    "email": "local@example.test",
                    "plan_id": plan,
                },
            )["id"]
            db.execute(
                "INSERT INTO portal_users VALUES(?,?,?,?,?,?)",
                (
                    cid,
                    "titular",
                    auth.password(secrets.token_urlsafe(24)),
                    "Local",
                    "smtp",
                    "local@example.test",
                ),
            )
            db.commit()
            return
        verify(saas.settings(db)["trial_hours"] == 7)
        cid = db.execute("SELECT company_id FROM portal_users").fetchone()[0]
        verify(saas.company(db, cid)["slug"] == "local")
        auth.check(db, key, "local", pw, auth.totp(seed, auth.now() // 30))
        if mode == "read-new":
            result = db.execute(
                "SELECT company_id,revision,state FROM pb_outbox"
            ).fetchall()
            verify([tuple(x) for x in result] == [(cid, 1, "pending")])
        else:
            verify(
                db.execute(
                    "SELECT 1 FROM sqlite_master WHERE name='pb_outbox'"
                ).fetchone()
                is None
            )


def exercise(old):
    with tempfile.TemporaryDirectory() as d:
        work = Path(d).resolve()

        def run(cwd, *args):
            return subprocess.run(
                [sys.executable, "-B", *args],
                cwd=cwd,
                check=True,
                text=True,
                stdout=subprocess.PIPE,
            ).stdout

        def migrate(folder, *args):
            return json.loads(
                run(
                    CURRENT,
                    "-m",
                    "control.migrate",
                    "--db",
                    work / "controle.sqlite",
                    "--output",
                    work / folder,
                    *args,
                )
            )

        run(old, HERE, "--phase", "seed", work)
        before = migrate("ensaio")
        after = migrate(
            "aplicado",
            "--apply",
            "--stopped",
            "--expect-sha256",
            before["origem_sha256"],
        )
        verify(after["status"] == "aplicado_e_verificado")
        run(CURRENT, HERE, "--phase", "read-new", work)
        shutil.copyfile(work / "aplicado" / "antes.sqlite", work / "restaurado.sqlite")
        run(old, HERE, "--phase", "read-old", work)
        return {
            "origem": "web.setup e portal.init originais da versão 0.1.1 em diretório temporário",
            "resultado": after["status"],
            "tabelas_preservadas": after["tabelas_preservadas"],
            "linhas_preservadas": after["linhas_preservadas"],
            "tabelas_adicionais": len(after["tabelas_adicionais"]),
            "fila_local_pendente": after["fila_pb_apos_ensaio"],
            "autenticacao_senha_totp_e_leitura_empresa_configuracao": [
                "destino migrado",
                "backup isolado no backend anterior",
            ],
            "rede": "sem chamadas externas",
        }


if __name__ == "__main__":
    os.umask(0o077)
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument(
        "pasta",
        type=Path,
        help="Diretório backend da cópia original e confiável 0.1.1. Seus módulos Python serão carregados no ensaio.",
    )
    p.add_argument(
        "--phase", choices=["seed", "read-old", "read-new"], help=argparse.SUPPRESS
    )
    args = p.parse_args()
    if args.phase:
        phase(args.pasta, args.phase)
    else:
        print(
            json.dumps(
                exercise(args.pasta.resolve(strict=True)), ensure_ascii=False, indent=2
            )
        )
