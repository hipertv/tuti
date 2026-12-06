"""Fila local restrita às contas da central e do atualizador."""

import json, os, time, hashlib, stat, uuid, re, fcntl
from pathlib import Path
from contextlib import closing
from .auth import dbopen
from .upgrade import Updater, UpgradeError, health_http

MAX = 32 * 1024 * 1024


def private(path):
    if path.is_symlink() or not path.is_dir() or path.stat().st_mode & 0o007:
        raise ValueError("Fila exige diretório privado.")
    return path


def send(path, body):
    tmp = path.with_suffix("." + uuid.uuid4().hex + ".part")
    with tmp.open("xb") as f:
        os.fchmod(f.fileno(), 0o640)
        f.write(body)
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, path)


def read(path):
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    with os.fdopen(fd, "rb") as f:
        st = os.fstat(fd)
        if not stat.S_ISREG(st.st_mode) or st.st_nlink != 1 or st.st_size > MAX + 4096:
            raise ValueError()
        return f.read(MAX + 4097)


def call(path, action, body=b"", sha="", request_id="", actor=""):
    queue = private(Path(path))
    ident = uuid.uuid4().hex
    header = json.dumps(
        dict(
            action=action,
            sha=sha,
            id=request_id,
            actor=actor,
            expires=time.time() + 110,
        )
    ).encode()
    send(queue / (ident + ".ready"), header + b"\n" + body)
    answer = queue / (ident + ".result")
    end = time.monotonic() + 120
    while time.monotonic() < end:
        if answer.exists():
            data = read(answer)
            answer.unlink()
            return json.loads(data)
        time.sleep(0.05)
    raise TimeoutError("Consulte o histórico antes de repetir.")


def run(up, ledger, h, data):
    op = h["action"]
    if op == "status":
        return up.status()
    if op == "preview":
        return up.preview(data)
    if op in ("public_status", "public_preview"):
        from . import publication

        return (
            publication.status(up) if op == "public_status" else publication.preview(up)
        )
    if (
        op
        not in (
            "public_approve",
            "public_publish",
            "public_rollback",
            "install",
            "backup",
            "recover",
            "rollback",
            "restore",
        )
        or not h["id"]
    ):
        raise ValueError()
    if op in ("install", "rollback", "recover"):
        from . import publication

        if publication.configure(up)[0] and publication.status(up)["pending"]:
            raise UpgradeError(
                "Conclua a recuperação da publicação antes de trocar a versão."
            )
    fp = hashlib.sha256(
        op.encode() + b":" + h["sha"].encode() + b":" + data
    ).hexdigest()
    with closing(dbopen(ledger)) as db:
        db.execute(
            "CREATE TABLE IF NOT EXISTS jobs(actor,id,fp,result,PRIMARY KEY(actor,id))"
        )
        k = (h["actor"], h["id"])
        prev = db.execute(
            "SELECT fp,result FROM jobs WHERE actor=? AND id=?", k
        ).fetchone()
        if prev:
            if fp != prev[0] or not prev[1]:
                return {
                    "error": "Operação já registrada. Consulte o histórico antes de qualquer nova ação."
                }
            return json.loads(prev[1])
        db.execute("INSERT INTO jobs VALUES(?,?,?,NULL)", (*k, fp))
        if op == "public_approve":
            from . import publication

            if len(data) > 16384:
                raise UpgradeError("Autorização maior que o limite.")
            out = publication.import_approval(up, json.loads(data))
        elif op in ("public_publish", "public_rollback"):
            from . import publication

            sha = json.loads(data)["sha256"]
            if not re.fullmatch("[0-9a-f]{64}", sha):
                raise ValueError()
            out = (
                publication.publish if op == "public_publish" else publication.rollback
            )(up, sha)
        elif op == "restore":
            target = up.root / "drills"
            target.mkdir(mode=0o700, exist_ok=True)
            dest = (
                target
                / hashlib.sha256((h["actor"] + ":" + h["id"]).encode()).hexdigest()
            )
            out = up.restore_copy(json.loads(data)["name"], dest)
            out["copy_id"] = dest.name
        else:
            out = up.install(data, h["sha"]) if op == "install" else getattr(up, op)()
        db.execute(
            "UPDATE jobs SET result=? WHERE actor=? AND id=?", (json.dumps(out), *k)
        )
        return out


def suite_health(origin, port, portal_origin, portal_port):
    import http.client
    from urllib.parse import urlsplit

    admin = health_http(origin, port)
    if not portal_origin:
        return admin
    host = urlsplit(portal_origin).netloc

    def check(directory):
        if not admin(directory):
            return False
        try:
            site = directory / "portal"
            for f in site.rglob("*"):
                if not f.is_file():
                    continue
                path = (
                    "/"
                    if f.name == "index.html"
                    else "/" + f.relative_to(site).as_posix()
                )
                conn = http.client.HTTPConnection("127.0.0.1", portal_port, timeout=5)
                try:
                    conn.request(
                        "GET",
                        path,
                        headers={"Host": host, "Accept-Encoding": "identity"},
                    )
                    response = conn.getresponse()
                    if response.status != 200 or response.read(MAX) != f.read_bytes():
                        return False
                finally:
                    conn.close()
            return (site / "index.html").is_file()
        except Exception:
            return False

    return check


def runtime_health(up, origin, port, portal_origin, portal_port):
    """Exige o digest efetivamente carregado nas duas APIs, além das sondas dos recursos."""
    import http.client
    from urllib.parse import urlsplit
    from . import upgrade as u

    static = suite_health(origin, port, portal_origin, portal_port)

    def check(directory):
        try:
            meta, files = up._load(directory.name)
            full = meta["product"] == u.FULL
            for role, base, number in [
                ("web", origin, port),
                ("portal", portal_origin, portal_port),
            ]:
                conn = http.client.HTTPConnection("127.0.0.1", number, timeout=8)
                try:
                    conn.request(
                        "GET",
                        "/health/runtime",
                        headers={"Host": urlsplit(base).netloc},
                    )
                    res = conn.getresponse()
                    expected = dict(
                        ok=True,
                        version=meta["version"],
                        sha256=directory.name,
                        backend=full,
                        module_sha256=u._digest(files["runtime/" + role + ".py"])
                        if full
                        else None,
                    )
                    if res.status != 200 or json.loads(res.read(2048)) != expected:
                        return False
                finally:
                    conn.close()
            mounted = os.environ.get("GESTOR_MOUNT_PORT")
            if mounted:
                if not full:
                    return False
                from .installed import get

                prefix = "/gestor-admin/releases/" + directory.name + "/"
                index = files["index.html"].replace(
                    b"<head>", ('<head><base href="' + prefix + '">').encode(), 1
                )
                assets = {
                    "/gestor-admin/": index,
                    prefix + "app.js": files["app.js"],
                    prefix + "styles.css": files["styles.css"],
                }
                for path, data in files.items():
                    if path.startswith("portal/"):
                        assets[
                            "/gestor-saas/"
                            + ("" if path == "portal/index.html" else path[7:])
                        ] = data
                if not all(
                    get(int(mounted), p, urlsplit(origin).netloc) == b
                    for p, b in assets.items()
                ):
                    return False
            return static(directory)
        except Exception:
            return False

    return check


def serve(
    root, key, db, path, origin=None, port=19371, portal_origin=None, portal_port=19372
):
    if os.geteuid() == 0:
        raise RuntimeError("Use uma conta de serviço sem privilégios.")
    root, key, path = map(Path, (root, key, path))
    from .runtime import KEY_ENV

    public = os.environ.get(KEY_ENV)
    if public and (
        not origin or not portal_origin or Path(public).resolve() != key.resolve()
    ):
        raise ValueError("Confirme a chave e as duas origens do serviço gerido.")
    up = Updater(
        root,
        key,
        health=suite_health(origin, port, portal_origin, portal_port)
        if origin
        else None,
        db_path=Path(db),
        backend=bool(public),
    )

    from . import publication

    if public:
        up.health = runtime_health(up, origin, port, portal_origin, portal_port)
    publication.configure(up)
    if not path.exists():
        path.mkdir(mode=0o700)
    private(path)
    with (root / "queue.lock").open("ab") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        if up.status()["pending"]:
            # Os dois serviços podem estar iniciando ao mesmo tempo que a fila.
            for attempt in range(20):
                try:
                    up.recover()
                    break
                except UpgradeError:
                    if attempt == 19:
                        raise
                    time.sleep(0.4)
        else:
            up._resume()
        while True:
            jobs = sorted(path.glob("*.ready"))
            if not jobs:
                time.sleep(0.08)
                continue
            for job in jobs:
                if not re.fullmatch("[0-9a-f]{32}", job.stem):
                    continue
                busy = job.with_suffix(".running")
                try:
                    job.rename(busy)
                    header, body = read(busy).split(b"\n", 1)
                    if len(header) > 2048 or len(body) > MAX:
                        raise ValueError()
                    h = json.loads(header)
                    if not time.time() <= h["expires"] <= time.time() + 120:
                        raise ValueError()
                    out = run(up, root / "jobs.sqlite", h, body)
                except UpgradeError as e:
                    out = {"error": str(e)}
                except Exception:
                    out = {"error": "Operação não confirmada. Consulte o histórico."}
                send(job.with_suffix(".result"), json.dumps(out).encode())
                busy.unlink(missing_ok=True)
