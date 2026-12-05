"""Iniciador local do Gestor 0.3.2. Não é um instalador de produção."""

import argparse
import ctypes
import fcntl
import hashlib
import hmac
import json
import os
import re
import secrets
import signal
import socket
import sqlite3
import stat
import subprocess
import sys
import tempfile
import time
import uuid
from contextlib import closing
from pathlib import Path

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

from . import auth, saas, upgrade, worker

BACKEND = Path(__file__).resolve().parents[1]
BASE = "GESTOR-XUI-UPGRADE-0.3.2.zip"
PEM = "assinatura-032.pem"
HISTORY = "historico-032.json"
TARGET = "0.3.2"
LEGACY = ("0.2.0", "0.2.1", "0.2.2", "0.3.0", "0.3.1")
FORMAT = "gestor-xui-lab-212-v1"
STOP = False


class Invalid(Exception):
    pass


def require(
    valid,
    message="O diretório não é um laboratório reconhecido. Nada foi iniciado.",
):
    if not valid:
        raise Invalid(message)


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def canonical(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":")).encode()


def expected(value, prompt):
    value = (value or input(prompt)).strip().lower()
    require(
        re.fullmatch("[a-f0-9]{64}", value),
        "O SHA-256 deve ter 64 dígitos hexadecimais.",
    )
    return value


def regular(path, private=False):
    st = path.lstat()
    require(stat.S_ISREG(st.st_mode) and st.st_nlink == 1)
    if private:
        require(st.st_uid == os.geteuid() and not st.st_mode & 0o077)
    return st


def exclusive_move(source, dest):
    # Linux renameat2(RENAME_NOREPLACE) impede substituição inclusive de pasta vazia.
    libc = ctypes.CDLL(None, use_errno=True)
    fn = getattr(libc, "renameat2", None)
    require(fn is not None, "O laboratório requer Linux com renameat2.")
    rc = fn(-100, os.fsencode(source), -100, os.fsencode(dest), 1)
    require(rc == 0, "Não foi possível reservar a pasta nova sem substituir dados.")


def environment(portal_origin):
    # Nenhuma configuração operacional herdada habilita publicações ou integrações.
    keep = ("PATH", "HOME", "LANG", "LC_ALL", "LC_CTYPE", "TERM", "TZ", "VIRTUAL_ENV")
    return {
        **{k: os.environ[k] for k in keep if k in os.environ},
        "PYTHONUNBUFFERED": "1",
        "PYTHONDONTWRITEBYTECODE": "1",
        "GESTOR_PORTAL_ORIGIN": portal_origin,
    }


def origin(port, portal=False):
    return "http://" + ("localhost" if portal else "127.0.0.1") + ":" + str(port)


def check_ports(admin, portal):
    require(
        type(admin) is int
        and type(portal) is int
        and admin != portal
        and all(1024 <= n <= 65535 for n in (admin, portal)),
        "Escolha portas distintas de 1024 a 65535.",
    )
    for port in (admin, portal):
        with socket.socket() as s:
            s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            try:
                s.bind(("127.0.0.1", port))
            except OSError:
                raise Invalid(
                    f"Porta local {port} ocupada ou indisponível. Nenhum serviço existente foi encerrado."
                ) from None


def write_marker(folder, destination, admin, portal, package, public, nonce):
    data = {
        "format": FORMAT,
        "path": str(destination),
        "admin": admin,
        "portal": portal,
        "public": public,
        "package": package,
        "nonce": nonce,
    }
    key = (folder / "data.key").read_bytes()
    tag = hmac.digest(key, canonical(data), "sha256").hex()
    (folder / "lab.json").write_bytes(canonical({"data": data, "tag": tag}))
    (folder / "lab.lock").touch(mode=0o600, exist_ok=False)


def files(args):
    if args.operator_public_key is not None:
        return args.operator_public_key.expanduser(), args.package.expanduser()
    sources = args.releases.expanduser()
    return sources / PEM, sources / BASE


def pem(key):
    return key.public_bytes(
        serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo
    )


def public_key(raw):
    key = serialization.load_pem_public_key(raw)
    require(
        isinstance(key, Ed25519PublicKey)
        and raw.strip().replace(b"\r\n", b"\n") == pem(key).strip(),
        "Informe somente uma chave pública Ed25519 em PEM.",
    )
    return key


def full(manifest):
    require(
        manifest["version"] == TARGET
        and manifest["minimum"] == "0.0.0"
        and manifest["format"] == 3
        and manifest["product"] == upgrade.FULL,
        "Use o pacote completo assinado 0.3.2 com backend.",
    )


def prepare(args, destination):
    require(
        sys.stdin.isatty() and sys.stdout.isatty(),
        "O cadastro inicial exige terminal interativo privado.",
    )
    check_ports(args.admin_port, args.portal_port)
    key_file, zip_file = files(args)
    require(
        regular(key_file).st_size < 4096
        and regular(zip_file).st_size <= upgrade.MAX_ARCHIVE,
        "Tamanho de arquivo incompatível.",
    )
    public, raw = key_file.read_bytes(), zip_file.read_bytes()
    print(
        "Primeira execução. Confira os dois SHA-256 por uma referência confiável independente."
    )
    k = expected(args.key_sha256, "SHA-256 aprovado da chave pública PEM > ")
    require(
        hmac.compare_digest(k, sha(public)),
        "A chave pública não corresponde à referência.",
    )
    digest = expected(args.base_sha256, "SHA-256 aprovado do pacote 0.3.2 > ")
    require(
        hmac.compare_digest(digest, sha(raw)),
        "O pacote base não corresponde à referência.",
    )
    with tempfile.TemporaryDirectory(
        prefix="gestor-212-preparo-", dir=destination.parent
    ) as temp:
        folder = Path(temp)
        trust = folder / "trust.pem"
        public_key(public)
        trust.write_bytes(public)
        trust.chmod(0o400)
        db = folder / "control.sqlite"
        key = folder / "data.key"
        managed = folder / "managed"
        full(upgrade.Updater(managed, trust, backend=True).preview(raw))
        name = (args.owner or input("Usuário inicial do Superadmin > ")).strip()
        require(
            re.fullmatch("[A-Za-z0-9_.@-]{3,64}", name),
            "Use de 3 a 64 letras sem acentos, números ou os sinais . _ @ -",
        )
        print(
            "Use uma senha exclusiva de 12 a 256 caracteres. Não compartilhe a chave do autenticador."
        )
        subprocess.run(
            [
                sys.executable,
                "-m",
                "control",
                "init",
                "--db",
                db,
                "--key",
                key,
                "--owner",
                name,
            ],
            cwd=BACKEND,
            env=environment(origin(args.portal_port, True)),
            check=True,
        )
        nonce = secrets.token_hex(24)
        with closing(auth.dbopen(db)) as conn:
            require(
                conn.execute(
                    "SELECT 1 FROM admins WHERE name=? AND role='owner' AND active=1",
                    (name,),
                ).fetchone()
            )
            saas.dispatch(
                conn,
                key.read_bytes(),
                name,
                "saas.settings",
                {"base_domain": "localhost"},
                str(uuid.uuid4()),
            )
            conn.execute("CREATE TABLE lab_identity(nonce TEXT PRIMARY KEY)")
            conn.execute("INSERT INTO lab_identity VALUES(?)", (nonce,))
        (folder / "queue").mkdir(mode=0o700)
        upgrade.Updater(managed, trust, db_path=db, backend=True).install(raw, digest)
        write_marker(
            folder, destination, args.admin_port, args.portal_port, digest, k, nonce
        )
        exclusive_move(folder, destination)


def trust_files(folder, data):
    # O marcador autenticado escolhe um par imutável. A chave pública original continua no disco.
    if "history" not in data:
        return folder / "trust.pem", None
    require(
        re.fullmatch("[a-f0-9]{64}", data["public"])
        and re.fullmatch("[a-f0-9]{64}", data["history"])
    )
    return folder / ("trust-" + data["public"] + ".pem"), folder / (
        "history-" + data["history"] + ".json"
    )


def set_history(history):
    if history is None:
        os.environ.pop(upgrade.HISTORY_ENV, None)
    else:
        os.environ[upgrade.HISTORY_ENV] = str(history)


def approved(path, reference, limit):
    digest = expected(reference, "SHA-256 aprovado > ")
    require(regular(path).st_size <= limit, "Arquivo de transição acima do limite.")
    content = path.read_bytes()
    require(
        hmac.compare_digest(digest, sha(content)),
        "Um dos três arquivos diverge do SHA-256 aprovado.",
    )
    return content


def retain(path, raw):
    if path.exists():
        regular(path, private=True)
        require(path.read_bytes() == raw)
    else:
        upgrade._write(path, raw, 0o400)


def verify_drill(folder, destination, data, version, updater, backup):
    restored = updater.restore_copy(backup, destination)
    require(
        restored["isolated"]
        and restored["control_copy"]
        and restored["version"] == version,
        "A restauração isolada não confirmou a versão anterior.",
    )
    with closing(
        sqlite3.connect(
            (destination / "control.sqlite").as_uri() + "?mode=ro", uri=True
        )
    ) as copy:
        require(copy.execute("PRAGMA integrity_check").fetchall() == [("ok",)])
        require(
            copy.execute("SELECT nonce FROM lab_identity").fetchall()
            == [(data["nonce"],)]
        )
        with closing(
            sqlite3.connect((folder / "control.sqlite").as_uri() + "?mode=ro", uri=True)
        ) as original:
            for query in (
                "SELECT * FROM saas_companies ORDER BY id",
                "SELECT * FROM saas_plans ORDER BY id",
                "SELECT * FROM saas_settings ORDER BY id",
                "SELECT name,role,active FROM admins ORDER BY name",
            ):
                require(
                    copy.execute(query).fetchall()
                    == original.execute(query).fetchall(),
                    "Divergência no ensaio da cópia. A confiança anterior foi preservada.",
                )


def merge_history(old, supplied, stage):
    # Valide o mapa externo integral antes de combinar qualquer aprovação local.
    source = stage / "supplied.json"
    retain(source, supplied)
    set_history(source)
    incoming = upgrade._historical_keys(old.root)
    combined = dict(incoming)

    def preserve(digest, key):
        if digest in combined:
            require(
                pem(combined[digest]) == pem(key),
                "Conflito entre chaves para a mesma versão histórica.",
            )
        else:
            combined[digest] = key

    for digest, key in old._history_keys.items():
        preserve(digest, key)
    for archive in old.archives.glob("*.zip"):
        digest = archive.stem
        manifest, _ = old._load(digest)
        # Só estender com um pacote 0.3 que o próprio catálogo anterior já reconhecia.
        # Versões anteriores precisam estar no mapa conferido ou na confiança já fixada.
        require(
            digest in combined
            or (manifest["version"] in ("0.3.0", "0.3.1", TARGET) and manifest["product"] == upgrade.FULL),
            "Falta uma versão do laboratório no mapa histórico. A confiança anterior foi preservada.",
        )
        preserve(digest, old._history_keys.get(digest, old.key))
    if combined.keys() == incoming.keys():
        return supplied
    return canonical(
        {digest: pem(key).decode("ascii") for digest, key in combined.items()}
    )


def transition(folder, data, args, version):
    require(
        version in LEGACY or version == TARGET,
        "A transição exige um laboratório compatível.",
    )
    require(
        not any((folder / "queue").glob("*.running"))
        and not any((folder / "queue").glob("*.ready")),
        "Resolva os pedidos pendentes antes de trocar a confiança.",
    )
    key_file, zip_file = files(args)
    public = approved(key_file, args.key_sha256, 4096)
    package = approved(zip_file, args.base_sha256, upgrade.MAX_ARCHIVE)
    supplied = approved(
        args.releases.expanduser() / HISTORY, args.history_sha256, 262144
    )
    new_key = public_key(public)
    manifest, _ = upgrade._verify(package, new_key)
    full(manifest)
    managed = folder / "managed"
    db = folder / "control.sqlite"
    prior_key, prior_history = trust_files(folder, data)
    set_history(prior_history)
    old = upgrade.Updater(managed, prior_key, db_path=db, backend=True)
    require(
        pem(new_key) != pem(old.key), "A transição requer uma chave pública diferente."
    )
    before = old.status()
    require(not before["pending"] and before["version"] == version)
    if version == TARGET:
        require(
            manifest == old._assert_release(before["sha256"]),
            "Para trocar apenas a chave da versão ativa, reassine exatamente o mesmo manifesto.",
        )
    with tempfile.TemporaryDirectory(prefix="transicao-", dir=folder) as temp:
        stage = Path(temp)
        staged_key, staged_history = stage / PEM, stage / HISTORY
        retain(staged_key, public)
        try:
            pins = merge_history(old, supplied, stage)
            retain(staged_history, pins)
            set_history(staged_history)
            candidate = upgrade.Updater(managed, staged_key, db_path=db, backend=True)
            if version != TARGET:
                full(candidate.preview(package))
            require(
                sha(package) not in candidate._history_keys,
                "O pacote novo deve usar somente a confiança atual.",
            )
            for archived in candidate.archives.glob("*.zip"):
                require(archived.stem in candidate._history_keys)
                candidate._load(archived.stem)
            candidate._assert_release(data["package"])
            backup = candidate.backup()["backups"][0]
            verify_drill(folder, stage / "ensaio", data, version, candidate, backup)
            after = candidate.status()
            require(
                all(
                    before[k] == after[k]
                    for k in ("version", "previous", "sha256", "pending")
                )
            )
        finally:
            set_history(prior_history)
        updated = dict(
            data,
            public=sha(public),
            history=sha(pins),
            approved_history=sha(supplied),
            approved_package=sha(package),
            previous_public=data["public"],
            initial_public=data.get(
                "initial_public", data.get("previous_public", data["public"])
            ),
            trust_backup=backup,
        )
        trust, history = trust_files(folder, updated)
        retain(trust, public)
        retain(history, pins)
        previous = (folder / "lab.json").read_bytes()
        retain(folder / ("lab-anterior-" + sha(previous) + ".json"), previous)
        key = (folder / "data.key").read_bytes()
        signed = {
            "data": updated,
            "tag": hmac.digest(key, canonical(updated), "sha256").hex(),
        }
        upgrade._write(stage / "lab.json", canonical(signed))
        upgrade._sync(folder)
        # Único ponto de troca. Até aqui, a retomada usa o marcador original.
        os.replace(stage / "lab.json", folder / "lab.json")
        upgrade._sync(folder)
    print(
        "Confiança 0.3.2 aprovada. Cópia restaurada e verificada em área isolada",
        backup,
        flush=True,
    )
    print(
        "Versão ativa preservada. A nova chave vale para as próximas versões."
        if version == TARGET
        else "Versão ativa preservada. Importe o ZIP 0.3.2 na Central de upgrades.",
        flush=True,
    )


def recognize(folder, args):
    info = folder.lstat()
    require(
        stat.S_ISDIR(info.st_mode)
        and info.st_uid == os.geteuid()
        and not info.st_mode & 0o077
    )
    for name in ("lab.json", "lab.lock", "data.key", "trust.pem", "control.sqlite"):
        regular(folder / name, private=True)
    require((folder / "lab.json").stat().st_size <= 8192)
    key = (folder / "data.key").read_bytes()
    require(len(key) == 32)
    marker = json.loads((folder / "lab.json").read_bytes())
    data = marker["data"]
    require(
        hmac.compare_digest(
            marker["tag"], hmac.digest(key, canonical(data), "sha256").hex()
        )
    )
    require(data["format"] == FORMAT and data["path"] == str(folder))
    trust, history = trust_files(folder, data)
    regular(trust, private=True)
    require(data["public"] == sha(trust.read_bytes()))
    if history is not None:
        require(
            data.get("initial_public", data["previous_public"])
            == sha((folder / "trust.pem").read_bytes())
        )
        regular(history, private=True)
        require(
            data["history"] == sha(history.read_bytes()),
            "O mapa de confiança do laboratório diverge do aprovado.",
        )
    if args.key_sha256 and not args.aprovar_transicao_032:
        require(
            data["public"] == args.key_sha256.lower(),
            "A chave indicada diverge da chave fixada no laboratório.",
        )
    if args.base_sha256 and not args.aprovar_transicao_032:
        require(
            data.get("approved_package", data["package"]) == args.base_sha256.lower(),
            "O resumo indicado diverge da base fixada.",
        )
    return data


def validate_state(folder, data, reset_domain=False):
    managed = folder / "managed"
    db = folder / "control.sqlite"
    # Uma troca interrompida pode deixar o ponteiro transitório criado antes de os.replace.
    # Ele e os ponteiros dos ensaios devem ficar dentro do respectivo diretório de versões.
    for path in folder.rglob("*"):
        if path == managed / "current":
            continue
        st = path.lstat()
        require(st.st_uid == os.geteuid())
        if stat.S_ISLNK(st.st_mode) and re.fullmatch(
            r"managed/(?:drills/[0-9a-f]{64}/current|\.switch-[0-9a-f]{32})",
            path.relative_to(folder).as_posix(),
        ):
            target = os.readlink(path)
            require(re.fullmatch(r"releases/[0-9a-f]{64}", target))
            require(
                (path.parent / target).resolve() == path.parent / target
                and (path.parent / target).is_dir()
            )
            continue
        require(
            stat.S_ISDIR(st.st_mode) or (stat.S_ISREG(st.st_mode) and st.st_nlink == 1)
        )
    require((folder / "queue").is_dir() and (managed / "catalog.sqlite").is_file())
    with closing(sqlite3.connect(db.as_uri() + "?mode=ro", uri=True)) as conn:
        require(conn.execute("PRAGMA quick_check").fetchall() == [("ok",)])
        require(
            conn.execute("SELECT nonce FROM lab_identity").fetchall()
            == [(data["nonce"],)]
        )
        require(
            conn.execute(
                "SELECT 1 FROM admins WHERE role='owner' AND active=1"
            ).fetchone()
        )
        conn.row_factory = sqlite3.Row
        local = saas.settings(conn)["base_domain"] == "localhost"
    trust, history = trust_files(folder, data)
    set_history(history)
    updater = upgrade.Updater(managed, trust, db_path=db, backend=True)
    status = updater.status()
    require(updater._assert_release(data["package"])["version"] in (*LEGACY, TARGET))
    manifest = updater._assert_release(status["sha256"])
    require(
        manifest["version"] == status["version"] and upgrade.suite(manifest["files"])
    )
    if status["pending"]:
        recovered = updater.recover()
        require(not recovered["pending"] and recovered["sha256"] == status["sha256"])
        print("Promoção interrompida. Versão anterior recuperada antes da abertura.")
    updater._link(status["sha256"])
    if not local:
        require(
            reset_domain,
            "O domínio deste laboratório mudou. Use --restaurar-localhost para voltar ao domínio local.",
        )
        with closing(auth.dbopen(db)) as conn:
            saas.dispatch(
                conn,
                (folder / "data.key").read_bytes(),
                "laboratorio-local",
                "saas.settings",
                {"base_domain": "localhost"},
                str(uuid.uuid4()),
            )
        print("Domínio do laboratório restaurado para localhost.")
    return status["version"]


def stop_requested(*_):
    global STOP
    STOP = True


def terminate(process, seconds):
    if process.poll() is None:
        process.terminate()
        try:
            process.wait(timeout=seconds)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait()


def serve(folder, admin, portal, version, data, hosts=()):
    check_ports(admin, portal)
    root, db, queue = folder / "managed", folder / "control.sqlite", folder / "queue"
    admin_origin, portal_origin = origin(admin), origin(portal, True)
    env = environment(portal_origin)
    trust, history = trust_files(folder, data)
    env["GESTOR_RUNTIME_KEY"] = str(trust.resolve(strict=True))
    if history is not None:
        env[upgrade.HISTORY_ENV] = str(history.resolve(strict=True))
    set_history(history)
    updater = upgrade.Updater(root, trust, db_path=db, backend=True)
    args = [
        "--db",
        db,
        "--root",
        root,
        "--queue",
        queue,
        "--origin",
        admin_origin,
        "--port",
        str(admin),
    ]
    commands = [
        [
            "worker",
            "--key",
            trust,
            *args,
            "--portal-origin",
            portal_origin,
            "--portal-port",
            str(portal),
        ],
        ["admin", "--key", folder / "data.key", *args],
        [
            "portal",
            "--key",
            folder / "data.key",
            "--db",
            db,
            "--root",
            root / "current" / "portal",
            "--origin",
            portal_origin,
            "--port",
            str(portal),
        ],
    ]
    children = []
    previous = {
        sig: signal.signal(sig, stop_requested)
        for sig in (signal.SIGINT, signal.SIGTERM, signal.SIGHUP)
    }
    try:
        for cmd in commands:
            children.append(
                subprocess.Popen(
                    [sys.executable, "-m", "control", *cmd],
                    cwd=BACKEND,
                    stdin=subprocess.DEVNULL,
                    env={**env, "GESTOR_NOTIFY_HOSTS": ",".join(hosts)}
                    if cmd[0] in ("admin", "portal") and hosts
                    else env,
                    start_new_session=True,
                )
            )
        health = worker.runtime_health(
            updater, admin_origin, admin, portal_origin, portal
        )
        ready = False
        deadline = time.monotonic() + 35
        while not STOP:
            require(
                all(p.poll() is None for p in children),
                "Um dos três serviços encerrou. Confira a configuração local.",
            )
            if not ready:
                require(
                    time.monotonic() < deadline,
                    "Os serviços não confirmaram a inicialização no prazo.",
                )
                if (root / "queue.lock").exists() and health(
                    (root / "current").resolve()
                ):
                    with (root / "queue.lock").open("rb") as lock:
                        try:
                            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
                        except BlockingIOError:
                            ready = True
                    if ready:
                        print(f"Laboratório pronto • versão {version}", flush=True)
                        print("Superadmin  " + admin_origin + "/", flush=True)
                        print("Portal      " + portal_origin + "/", flush=True)
                        print(
                            "Aguarde o fim de qualquer operação antes de encerrar com Ctrl+C.",
                            flush=True,
                        )
            time.sleep(0.25)
    finally:
        # Deixe os pedidos em andamento terminarem antes de desligar o atualizador.
        for child in reversed(children[1:]):
            terminate(child, 125)
        if children:
            deadline = time.monotonic() + 125
            while (
                children[0].poll() is None
                and time.monotonic() < deadline
                and (any(queue.glob("*.running")) or any(queue.glob("*.ready")))
            ):
                time.sleep(0.2)
            terminate(children[0], 5)
        for sig, handler in previous.items():
            signal.signal(sig, handler)
        print("Processos do laboratório encerrados.", flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--lab",
        type=Path,
        default=Path.home() / "Gestor-XUI-Lab-212",
        help="Pasta nova ou laboratório criado por este iniciador.",
    )
    parser.add_argument(
        "--releases",
        type=Path,
        default=BACKEND.parent / "releases",
        help="Pasta com a chave pública e a distribuição 0.3.2.",
    )
    parser.add_argument("--admin-port", type=int)
    parser.add_argument("--portal-port", type=int)
    parser.add_argument("--key-sha256")
    parser.add_argument("--base-sha256")
    parser.add_argument("--owner")
    parser.add_argument(
        "--operator-public-key",
        type=Path,
        help="PEM público Ed25519 próprio, em conjunto com --package.",
    )
    parser.add_argument(
        "--package", type=Path, help="ZIP completo 0.3.2 assinado pelo operador."
    )
    parser.add_argument(
        "--aprovar-transicao-032",
        action="store_true",
        help="Autoriza substituir a confiança local pela série 0.3.2 após validar os três hashes. Não instala o pacote.",
    )
    parser.add_argument(
        "--history-sha256",
        help="SHA-256 aprovado de historico-032.json para a transição explícita.",
    )
    parser.add_argument(
        "--notification-host",
        action="append",
        default=[],
        type=saas._host,
        help="Autoriza este domínio de envio SMTP ou Evolution nesta execução. Sem URL, porta ou credenciais.",
    )
    parser.add_argument(
        "--restaurar-localhost",
        action="store_true",
        help="Repor o domínio local se ele foi trocado na interface deste laboratório.",
    )
    args = parser.parse_args()
    for name in list(os.environ):
        if name.startswith("GESTOR_"):
            os.environ.pop(name)
    try:
        require(
            sys.platform.startswith("linux") and os.getuid() != 0 and os.geteuid() != 0,
            "Use Linux com uma conta local sem privilégios.",
        )
        os.umask(0o077)
        raw = args.lab.expanduser()
        folder = raw.parent.resolve(strict=True) / raw.name
        require(raw.name not in ("", ".", "..") and not folder.is_symlink())
        require(
            not args.history_sha256 or args.aprovar_transicao_032,
            "O hash do mapa só se aplica à transição explícita.",
        )
        require(
            (args.operator_public_key is None) == (args.package is None),
            "Use --operator-public-key e --package em conjunto.",
        )
        require(
            args.operator_public_key is None
            or not folder.exists()
            or args.aprovar_transicao_032,
            "A chave própria só pode ser indicada na criação ou na transição explícita.",
        )
        if args.aprovar_transicao_032:
            require(
                folder.exists() and not args.restaurar_localhost,
                "Use a transição somente em laboratório anterior, sem redefinir o domínio.",
            )
            require(
                args.key_sha256 and args.base_sha256 and args.history_sha256,
                "Informe --key-sha256, --base-sha256 e --history-sha256 conferidos para a transição.",
            )
        if not folder.exists():
            args.admin_port = 19371 if args.admin_port is None else args.admin_port
            args.portal_port = 19372 if args.portal_port is None else args.portal_port
            prepare(args, folder)
        recognize(folder, args)
        with (folder / "lab.lock").open("rb") as lock:
            try:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                raise Invalid("Este laboratório já está aberto.") from None
            data = recognize(folder, args)
            version = validate_state(folder, data, args.restaurar_localhost)
            if args.aprovar_transicao_032:
                check_ports(
                    args.admin_port if args.admin_port is not None else data["admin"],
                    args.portal_port
                    if args.portal_port is not None
                    else data["portal"],
                )
                transition(folder, data, args, version)
                data = recognize(folder, args)
                require(validate_state(folder, data) == version)
            serve(
                folder,
                args.admin_port if args.admin_port is not None else data["admin"],
                args.portal_port if args.portal_port is not None else data["portal"],
                version,
                data,
                args.notification_host,
            )
    except (KeyboardInterrupt, EOFError):
        parser.exit(1, "Inicialização cancelada.\n")
    except (Invalid, upgrade.UpgradeError) as exc:
        parser.exit(1, str(exc) + "\n")
    except FileNotFoundError:
        parser.exit(
            1,
            "Arquivo ou diretório ausente. Confira a pasta pai, releases e a integridade do laboratório.\n",
        )
    except subprocess.CalledProcessError:
        parser.exit(
            1,
            "Cadastro inicial não concluído. Repita a criação e registre a nova chave do autenticador.\n",
        )
    except (OSError, ValueError, TypeError, KeyError, AttributeError, sqlite3.Error):
        parser.exit(
            1,
            "Inicialização interrompida. Confira os arquivos, as permissões e o guia 032-Laboratorio.md.\n",
        )


if __name__ == "__main__":
    main()
