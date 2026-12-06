"""Processos auxiliares do domínio existente. Exclusivamente sob a conta local sem privilégios."""

import argparse
import contextlib
import http.client
import json
import os
from pathlib import Path
import re
import signal
import stat
import subprocess
import sys
import time
import uuid

from cryptography.hazmat.primitives import serialization
from . import auth, saas, upgrade as u, worker

HOST = "gestor.hiperapps.online"
ORIGIN = "https://" + HOST
PACKAGE = "GESTOR-XUI-UPGRADE-0.3.2.zip"
STOP = False


def stop(*_):
    global STOP
    STOP = True


def external_policy(base):
    """Permissão local independente das credenciais habilitadas no Superadmin."""
    path = base / "external-services.json"
    try:
        info = path.lstat()
    except FileNotFoundError:
        return {}
    invalid = "Confira a política local de integrações."
    u._need(
        stat.S_ISREG(info.st_mode)
        and info.st_uid == base.stat().st_uid
        and not info.st_mode & 0o022
        and info.st_nlink == 1
        and info.st_size <= 1024,
        invalid,
    )

    def unique(items):
        u._need(len(dict(items)) == len(items), invalid)
        return dict(items)

    try:
        flags = json.loads(path.read_bytes(), object_pairs_hook=unique)
    except (ValueError, RecursionError):
        raise u.UpgradeError(invalid) from None
    u._need(
        type(flags) is dict and set(flags) == {"text_chat", "checkout", "approve_live"},
        invalid,
    )
    chat, mode, live = flags["text_chat"], flags["checkout"], flags["approve_live"]
    u._need(
        type(chat) is bool
        and type(live) is bool
        and mode in ("off", "sandbox", "live")
        and live == (mode == "live"),
        invalid,
    )
    env = {}
    if chat:
        env["GESTOR_AI_ENABLED"] = "YES"
    if mode != "off":
        env["GESTOR_MP_MODE"] = mode
    if live:
        env["GESTOR_MP_APPROVED"] = "YES"
    return env


def environment(base):
    keep = ("PATH", "HOME", "LANG", "TERM", "LC_ALL", "TZ", "GESTOR_UPGRADE_HISTORY")
    env = {k: os.environ[k] for k in keep if k in os.environ}
    hosts = (base / "notification-hosts.txt").read_text().splitlines()
    return dict(
        env,
        **external_policy(base),
        PYTHONDONTWRITEBYTECODE="1",
        PYTHONUNBUFFERED="1",
        GESTOR_PORTAL_ORIGIN=ORIGIN,
        GESTOR_PATH_MODE="YES",
        GESTOR_NOTIFY_HOSTS=",".join(saas._host(h) for h in hosts),
        GESTOR_RUNTIME_KEY=str(base / "operator.pem"),
    )


def verify(base):
    u.compatible_runtime()
    public = serialization.load_pem_public_key(u._read(base / "operator.pem"))
    source = serialization.load_pem_public_key(
        u._read(base / "releases" / "assinatura-032.pem")
    )
    expected = u._verify(u._read(base / "releases" / PACKAGE), source)
    data = u._read(base / "approved.zip")
    history = u._historical_keys(base / "state" / "managed")
    digest = u._digest(data)
    actual = u._verify(
        data,
        history.get(digest, public),
        historical=digest in history,
    )
    u._need(
        actual == expected
        and actual[0]["product"] == u.FULL
        and actual[0]["version"] == "0.3.2",
        "O conteúdo assinado pela organização difere da distribuição.",
    )
    signed_runtime = {
        p: content
        for p, content in actual[1].items()
        if p in u.RUNTIME
    }
    u._need(
        set(signed_runtime) == u.REQUIRED_RUNTIME,
        "Conjunto de modulos da base original divergente.",
    )
    u._need(
        u.runtime_files(base / "backend" / "control")
        == signed_runtime,
        "Integridade dos modulos da base original divergente.",
    )
    u._need(
        u._read(base / "operator.pem")
        != u._read(base / "releases" / "assinatura-032.pem")
        and public.public_bytes_raw() != source.public_bytes_raw(),
        "Prepare uma chave permanente da organização para as próximas versões.",
    )
    environment(base)
    return data


def prepare(base, owner, generate_password=False):
    data = verify(base)
    state = base / "state"
    db = state / "control.sqlite"
    u._need(not any(state.iterdir()), "Já existe estado local. Não será sobrescrito.")
    subprocess.run(
        [
            sys.executable,
            "-B",
            "-m",
            "control",
            "init",
            "--db",
            db,
            "--key",
            state / "data.key",
            "--owner",
            owner,
            *(["--generate-password"] if generate_password else []),
        ],
        cwd=base / "backend",
        env=environment(base),
        check=True,
    )
    with contextlib.closing(auth.dbopen(db)) as conn:
        u._need(
            conn.execute(
                "SELECT 1 FROM admins WHERE role='owner' AND active=1"
            ).fetchone()
        )
        saas.dispatch(
            conn,
            (state / "data.key").read_bytes(),
            "implantacao",
            "saas.settings",
            {"base_domain": HOST},
            str(uuid.uuid4()),
        )
    (state / "queue").mkdir(mode=0o700)
    up = u.Updater(state / "managed", base / "operator.pem", db_path=db, backend=True)
    up.install(data, u._digest(data))


def commands(base, ports=(19371, 19372, 19373)):
    a, b, g = map(str, ports)
    state = base / "state"
    db = state / "control.sqlite"
    root = state / "managed"
    queue = state / "queue"
    key = state / "data.key"
    shared = ["--db", db, "--origin", ORIGIN]
    admin = [*shared, "--queue", queue, "--root", root, "--port", a]
    return [
        [
            "control",
            "worker",
            "--key",
            base / "operator.pem",
            *admin,
            "--portal-origin",
            ORIGIN,
            "--portal-port",
            b,
        ],
        ["control", "admin", "--key", key, *admin],
        [
            "control",
            "portal",
            "--key",
            key,
            *shared,
            "--root",
            root / "current" / "portal",
            "--port",
            b,
        ],
        [
            "control.mount",
            "--origin",
            ORIGIN,
            "--admin-port",
            a,
            "--portal-port",
            b,
            "--port",
            g,
        ],
    ]


def get(port, path, host=HOST):
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=4)
    try:
        conn.request("GET", path, headers={"Host": host, "Accept-Encoding": "identity"})
        res = conn.getresponse()
        u._need(res.status == 200)
        return res.read(u.MAX_FILE)
    finally:
        conn.close()


def probe(base, ports=(19371, 19372, 19373)):
    a, b, g = ports
    root = base / "state" / "managed"
    h = u._hash_id((root / "current").resolve(strict=True).name)
    public = serialization.load_pem_public_key(u._read(base / "operator.pem"))
    history = u._historical_keys(root)
    raw = u._read(root / "packages" / (h + ".zip"))
    u._need(u._digest(raw) == h)
    meta, files = u._verify(
        raw,
        history.get(h, public),
        historical=h in history,
    )
    for role, port in [("web", a), ("portal", b)]:
        health = json.loads(get(port, "/health/runtime"))
        u._need(
            health
            == dict(
                ok=True,
                backend=True,
                version=meta["version"],
                sha256=h,
                module_sha256=u._digest(files["runtime/" + role + ".py"]),
            )
        )
    u._need(worker.suite_health(ORIGIN, a, ORIGIN, b)(root / "releases" / h))
    for route in ("/gestor-admin/", "/gestor-saas/"):
        u._need(b"<html" in get(g, route).lower())
    status = worker.call(base / "state" / "queue", "status")
    u._need(
        status["sha256"] == h and status["backend_active"] and not status["pending"]
    )
    return dict(ok=True, version=meta["version"], sha256=h, local_routes=True)


def serve(base, ports=(19371, 19372, 19373)):
    global STOP
    STOP = False
    verify(base)
    env = environment(base)
    env["GESTOR_MOUNT_PORT"] = str(ports[2])
    for sig in (signal.SIGINT, signal.SIGTERM):
        signal.signal(sig, stop)
    children = []
    try:
        for cmd in commands(base, ports):
            children.append(
                subprocess.Popen(
                    [sys.executable, "-B", "-m", *cmd],
                    cwd=base / "backend",
                    env=env,
                    stdin=subprocess.DEVNULL,
                )
            )
        while not STOP:
            u._need(
                all(p.poll() is None for p in children), "Um serviço auxiliar parou."
            )
            time.sleep(0.25)
    finally:
        for p in reversed(children):
            if p.poll() is None:
                p.terminate()
                try:
                    p.wait(125)
                except subprocess.TimeoutExpired:
                    p.kill()
                    p.wait()


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("action", choices=["verify", "prepare", "serve", "probe"])
    p.add_argument("--owner")
    p.add_argument("--generate-password", action="store_true")
    args = p.parse_args()
    if args.generate_password and args.action != "prepare":
        p.error("A geração de senha pertence ao primeiro cadastro.")
    base = Path(__file__).resolve().parents[2]
    os.umask(0o077)
    try:
        u._need(
            os.geteuid() != 0 and os.getuid() != 0,
            "Use a conta dedicada sem privilégios.",
        )
        if args.action == "verify":
            verify(base)
        elif args.action == "prepare":
            u._need(
                re.fullmatch(r"[A-Za-z0-9_.@-]{3,64}", args.owner or ""),
                "Nome administrativo inválido.",
            )
            prepare(base, args.owner, args.generate_password)
        elif args.action == "probe":
            print(json.dumps(probe(base)))
        else:
            serve(base)
    except u.UpgradeError as exc:
        p.exit(1, str(exc) + "\n")
    except Exception:
        p.exit(1, "Operação não confirmada. Confira as condições da transição.\n")


if __name__ == "__main__":
    main()
