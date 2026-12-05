"""Transição inicial do domínio existente. A recuperação sempre cria uma cópia isolada."""

import argparse
import base64
import contextlib
import ctypes
import fcntl
import hashlib
import http.client
import json
import os
import re
import shutil
import signal
import sqlite3
import stat
import subprocess
import tempfile
import threading
import time
from pathlib import Path

ROOT = Path("/opt/gestor-saas-multiagente/domain-v1")
UNIT = "gestor-saas-domain-v1.service"
VERSION = "0.40.6"
PORT = 19201
# Binário extraído do ZIP oficial Linux amd64 conferido na preparação do laboratório.
PB_SHA256 = "8e9805c9d92c50a4ff2bce97579d13e2ddfa138cab10cf6f9e8f6db8016ffa30"
PATHS = ("data", "hooks", "public")
OPTIONAL_COMMANDS = (
    "ExecStartPre",
    "ExecStartPost",
    "ExecStop",
    "ExecStopPost",
    "ExecCondition",
)
BLOCKING = (
    *OPTIONAL_COMMANDS,
    "BoundBy",
    "ConsistsOf",
    "PropagatesStopTo",
    "TriggeredBy",
    "OnFailure",
    "OnSuccess",
)
FIELDS = (
    "Id",
    "LoadState",
    "ActiveState",
    "SubState",
    "MainPID",
    "WorkingDirectory",
    "ExecStart",
    "FragmentPath",
    "NeedDaemonReload",
    "RefuseManualStart",
    "RefuseManualStop",
    *BLOCKING,
)
LIMIT = 128 * 1024 * 1024
DB_NAMES = ("data.db", "auxiliary.db", "logs.db")
ACCESS_ACL = "system.posix_acl_access"
SYSTEMD = "org.freedesktop.systemd1"
UNIT_OBJECT = "/org/freedesktop/systemd1/unit/gestor_2dsaas_2ddomain_2dv1_2eservice"


class TransitionError(Exception):
    """Mensagem fixa própria para o relatório externo."""


def need(ok, message="Estrutura ou estado incompatível. Mantenha a instalação atual."):
    if not ok:
        raise TransitionError(message)


def _safe(action):
    try:
        return action()
    except TransitionError:
        raise
    except Exception:  # noqa: BLE001 — não expor arquivos, argumentos ou dados SQLite.
        raise TransitionError(
            "Operação interrompida. Confira permissões, caminhos, espaço e integridade local."
        ) from None


def _canonical(p):
    p = Path(p)
    need(
        p.is_absolute() and p.resolve(strict=True) == p,
        "Exige caminho absoluto existente e sem links.",
    )
    return p


def _hash(data):
    return hashlib.sha256(data).hexdigest()


def _json(value):
    return json.dumps(
        value, sort_keys=True, ensure_ascii=True, separators=(",", ":")
    ).encode()


def _regular(path):
    st = path.lstat()
    need(
        stat.S_ISREG(st.st_mode) and st.st_nlink == 1,
        "Exige arquivos regulares sem links.",
    )
    return st


def _digest(path):
    _regular(path)
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def _sync(path):
    fd = os.open(path, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def _write(path, value):
    with path.open("xb") as f:
        os.fchmod(f.fileno(), 0o600)
        f.write(value)
        f.flush()
        os.fsync(f.fileno())


class _System:
    root, port = ROOT, PORT
    confirmed = ()

    @staticmethod
    def _run(action, *args):
        proc = subprocess.run(
            [
                "/usr/bin/systemctl",
                "--system",
                "--no-pager",
                "--no-ask-password",
                action,
                *args,
                UNIT,
            ],
            env={
                "PATH": "/usr/sbin:/usr/bin:/sbin:/bin",
                "LANG": "C",
                "SYSTEMD_COLORS": "0",
            },
            cwd="/",
            stdin=subprocess.DEVNULL,
            capture_output=True,
            timeout=180,
            check=False,
        )
        need(
            proc.returncode == 0 and (action != "show" or not proc.stderr),
            "O gerenciador não confirmou a operação da unidade esperada.",
        )
        return proc.stdout.decode()

    @staticmethod
    def _bus(field):
        need(field in ("Id", *OPTIONAL_COMMANDS))
        interface = SYSTEMD + (".Unit" if field == "Id" else ".Service")
        error = f"{field} sem confirmação por D-Bus. Confira o acesso ao busctl e a unidade."
        try:
            result = subprocess.run(
                [
                    "/usr/bin/busctl",
                    "--system",
                    "--no-pager",
                    "--auto-start=no",
                    "--allow-interactive-authorization=no",
                    "--timeout=5",
                    "get-property",
                    SYSTEMD,
                    UNIT_OBJECT,
                    interface,
                    field,
                ],
                env={
                    "PATH": "/usr/sbin:/usr/bin:/sbin:/bin",
                    "LANG": "C",
                    "SYSTEMD_COLORS": "0",
                },
                cwd="/",
                stdin=subprocess.DEVNULL,
                capture_output=True,
                timeout=8,
                check=False,
            )
        except (OSError, subprocess.TimeoutExpired):
            raise TransitionError(error) from None
        need(result.returncode == 0 and not result.stderr, error)
        return result.stdout

    def show(self):
        self.confirmed = ()
        raw = self._run("show", "--property=" + ",".join(FIELDS), "--all")
        result = {}
        errors = []
        for row in raw.splitlines():
            if not row.strip():
                continue
            key, sep, value = row.partition("=")
            if key not in FIELDS:
                errors.append("Linha inesperada em systemctl show.")
            elif not sep or key in result:
                errors.append(f"{key} repetido ou sem separador em systemctl show.")
            else:
                result[key] = value
        errors.extend(
            f"{field} ausente em systemctl show."
            for field in FIELDS
            if field not in result and field not in OPTIONAL_COMMANDS
        )
        errors.extend(
            f"{field} não está vazio em systemctl show. Revise o ciclo de vida da unidade."
            for field in BLOCKING
            if result.get(field)
        )
        if errors:
            raise TransitionError("\n".join(errors))
        missing = tuple(field for field in OPTIONAL_COMMANDS if field not in result)
        if missing:
            need(result["Id"] == UNIT, "Id diferente da unidade prevista.")
            need(
                self._bus("Id") == f's "{UNIT}"\n'.encode(),
                "Id da unidade divergente ou ambíguo no D-Bus.",
            )
            for field in missing:
                try:
                    raw = self._bus(field)
                except TransitionError as exc:
                    errors.append(f"{field} ausente em systemctl show. {exc}")
                    continue
                if re.match(rb"a\(sasbttttuii\) [1-9][0-9]*(?:\s|$)", raw):
                    errors.append(
                        f"{field} ausente em systemctl show. D-Bus informou uma ou mais ações configuradas."
                    )
                elif raw != b"a(sasbttttuii) 0\n":
                    errors.append(
                        f"{field} ausente em systemctl show. D-Bus não confirmou a lista tipada vazia."
                    )
                else:
                    result[field] = ""
            if errors:
                raise TransitionError("\n".join(errors))
            self.confirmed = missing
        return result

    @staticmethod
    @contextlib.contextmanager
    def hold():
        # Sem referência persistente, o gerenciador pode descarregar o objeto
        # inativo entre a parada e a nova conferência das listas pelo D-Bus.
        error = "RefUnit indisponível. Não foi possível manter a referência temporária antes da parada."
        handle = ctypes.c_void_p()
        try:
            lib = ctypes.CDLL("/usr/lib/x86_64-linux-gnu/libsystemd.so.0")
            ptr = ctypes.c_void_p
            string = ctypes.c_char_p
            for name, args in (
                ("sd_bus_new", [ctypes.POINTER(ptr)]),
                ("sd_bus_set_address", [ptr, string]),
                ("sd_bus_set_bus_client", [ptr, ctypes.c_int]),
                ("sd_bus_start", [ptr]),
                (
                    "sd_bus_call_method",
                    [ptr, string, string, string, string, ptr, ptr, string],
                ),
                ("sd_bus_flush_close_unref", [ptr]),
            ):
                fn = getattr(lib, name)
                fn.argtypes = args
                fn.restype = ptr if name == "sd_bus_flush_close_unref" else ctypes.c_int
        except (AttributeError, OSError):
            raise TransitionError(error) from None
        try:
            need(lib.sd_bus_new(ctypes.byref(handle)) >= 0 and handle.value, error)
            need(
                lib.sd_bus_set_address(handle, b"unix:path=/run/dbus/system_bus_socket")
                >= 0,
                error,
            )
            need(lib.sd_bus_set_bus_client(handle, 1) >= 0, error)
            need(lib.sd_bus_start(handle) >= 0, error)
            need(
                lib.sd_bus_call_method(
                    handle,
                    SYSTEMD.encode(),
                    b"/org/freedesktop/systemd1",
                    b"org.freedesktop.systemd1.Manager",
                    b"RefUnit",
                    None,
                    None,
                    b"s",
                    UNIT.encode(),
                )
                >= 0,
                error,
            )
            yield
        finally:
            if handle.value:
                # O gerenciador libera as referências quando o cliente desconecta.
                lib.sd_bus_flush_close_unref(handle)

    def stop(self):
        self._run("stop")

    def start(self):
        self._run("start")


def _health(port):
    try:
        with contextlib.closing(
            http.client.HTTPConnection("127.0.0.1", port, timeout=2)
        ) as c:
            c.request("GET", "/api/health", headers={"Connection": "close"})
            res = c.getresponse()
            data = res.read(16385)
            if res.status != 200 or len(data) > 16384:
                return False
            result = json.loads(data)
            return (
                isinstance(result, dict)
                and result.get("code") == 200
                and "data" in result
            )
    except (OSError, ValueError, http.client.HTTPException):
        return False


def _paths(root, cwd, args, port):
    value_flags = {
        "dir",
        "publicDir",
        "hooksDir",
        "migrationsDir",
        "http",
        "hooksPool",
        "origins",
        "queryTimeout",
        "encryptionEnv",
    }
    bool_flags = {"automigrate", "dev", "hooksWatch", "indexFallback"}
    opts = {}
    serve = 0
    tokens = iter(args)
    for item in tokens:
        if item == "serve":
            serve += 1
            continue
        name, equal, value = item.removeprefix("--").partition("=")
        need(
            item.startswith("--")
            and name not in opts
            and name in value_flags | bool_flags,
            "Parâmetros da unidade fora do perfil direto do PocketBase.",
        )
        if name in bool_flags:
            value = value if equal else "true"
            need(value in ("true", "false"))
        elif not equal:
            value = next(tokens, "")
        need(value and not value.startswith("--"))
        opts[name] = value
    need(
        serve == 1 and opts.get("http") == f"127.0.0.1:{port}",
        "Exige serve e --http no endereço de loopback previsto.",
    )
    for key, folder in (
        ("dir", "data"),
        ("hooksDir", "hooks"),
        ("publicDir", "public"),
    ):
        need(
            key in opts
            and _canonical(cwd / opts[key]) == root / folder
            and (root / folder).is_dir(),
            f"Confira --{key} e o diretório {folder} da instalação.",
        )
    if "migrationsDir" in opts:
        migrations = cwd / opts["migrationsDir"]
        need(
            migrations.resolve() == migrations and migrations.is_relative_to(root),
            "Diretório de migrações externo ou indireto. Reconcilie o escopo antes da parada.",
        )
    for required in ("data/data.db", "public/index.html"):
        need(
            (root / required).is_file(),
            f"Arquivo necessário indisponível em {required}.",
        )
        _regular(root / required)


def _profile(root, service, info, *, running):
    missing = [
        f"{field} ausente nos metadados da unidade."
        for field in FIELDS
        if field not in info
    ]
    if missing:
        raise TransitionError("\n".join(missing))
    expected = {
        "Id": UNIT,
        "LoadState": "loaded",
        "ActiveState": "active" if running else "inactive",
        "SubState": "running" if running else "dead",
        "NeedDaemonReload": "no",
        "RefuseManualStart": "no",
        "RefuseManualStop": "no",
        **{field: "" for field in BLOCKING},
    }
    errors = []
    for field, value in expected.items():
        if info[field] != value:
            errors.append(
                f"{field} não está vazio. Revise o ciclo de vida da unidade."
                if field in BLOCKING
                else f"{field} incompatível com a etapa atual."
            )
    if errors:
        raise TransitionError("\n".join(errors))
    try:
        fragment = _canonical(info["FragmentPath"])
        need(fragment.name == UNIT)
        _regular(fragment)
        fragment_hash = _digest(fragment)
    except (OSError, TransitionError, ValueError):
        raise TransitionError(
            "FragmentPath ausente, indireto ou incompatível."
        ) from None
    try:
        cwd = _canonical(info["WorkingDirectory"])
        need(cwd.is_dir())
    except (OSError, TransitionError, ValueError):
        raise TransitionError(
            "WorkingDirectory ausente, indireto ou incompatível."
        ) from None
    pid = info["MainPID"]
    need(
        re.fullmatch(r"[1-9][0-9]*", pid) if running else pid == "0",
        "MainPID incompatível com a etapa atual.",
    )
    # ExecStart e cmdline ficam só em memória. Exige comando direto, literal e inequívoco.
    parsed = re.fullmatch(
        r"\{\s*path=([^\s;]+)\s*;\s*argv\[\]=([^;]+?)\s*;[^{}]*\}", info["ExecStart"]
    )
    need(
        parsed,
        "ExecStart deve declarar diretamente um único binário e argumentos literais.",
    )
    argv = parsed[2].split()
    try:
        exe = _canonical(parsed[1])
        need(argv and argv[0] == str(exe) and _digest(exe) == PB_SHA256)
    except (OSError, TransitionError, ValueError):
        raise TransitionError(
            "ExecStart incompatível com o binário PocketBase 0.40.6 Linux amd64 conferido."
        ) from None
    if running:
        proc = Path("/proc") / pid
        try:
            actual = (
                (proc / "cmdline").read_bytes().decode().removesuffix("\0").split("\0")
            )
            need(
                argv == actual
                and (proc / "cwd").resolve(strict=True) == cwd
                and (proc / "exe").samefile(exe)
                and os.readlink(proc / "exe") == str(exe)
            )
        except (OSError, TransitionError, ValueError):
            raise TransitionError(
                "MainPID, ExecStart ou WorkingDirectory divergem da execução atual."
            ) from None
    try:
        _paths(root, cwd, argv[1:], service.port)
    except TransitionError as exc:
        raise TransitionError(f"ExecStart ou caminhos incompatíveis. {exc}") from None
    except (OSError, ValueError):
        raise TransitionError("ExecStart ou caminhos incompatíveis.") from None
    if running:
        need(
            _health(service.port), "O GET local /api/health não confirmou o PocketBase."
        )
    return _hash(_json([str(cwd), argv, str(fragment), fragment_hash]))


def _active(root, service):
    return _profile(root, service, service.show(), running=True)


def _target(root, service):
    need(
        Path(root) == service.root and Path(root).is_dir(),
        "Confira o caminho fixo de domain-v1 e seus diretórios data, hooks e public.",
    )
    root = _canonical(root)
    need(
        root == service.root and root.is_dir(),
        "Destino diferente do domain-v1 documentado.",
    )
    return root


def _mount_table():
    def decode(value):
        return Path(re.sub(r"\\([0-7]{3})", lambda m: chr(int(m[1], 8)), value))

    for line in Path("/proc/self/mountinfo").read_text().splitlines():
        fields = line.split()
        yield decode(fields[4]), fields[2], decode(fields[3])


def _mounts(root):
    for mount, _, _ in _mount_table():
        need(
            mount == root or not mount.is_relative_to(root),
            "Montagem interna encontrada. Delimite a cópia antes da transição.",
        )


def _physical(path):
    # Considera aliases de montagem bind, inclusive quando a saída ainda não existe.
    matches = [row for row in _mount_table() if path.is_relative_to(row[0])]
    mount, device, base = max(matches, key=lambda row: len(row[0].parts))
    return device, base / path.relative_to(mount)


def _apart(a, b):
    da, pa = _physical(a)
    db, pb = _physical(b)
    return (
        not a.is_relative_to(b)
        and not b.is_relative_to(a)
        and (da != db or (not pa.is_relative_to(pb) and not pb.is_relative_to(pa)))
    )


def _metadata(path, st, device):
    directory = stat.S_ISDIR(st.st_mode)
    need(
        st.st_dev == device
        and (
            directory
            or (
                stat.S_ISREG(st.st_mode)
                and st.st_nlink == 1
                and not st.st_mode & 0o6000
            )
        ),
        "A árvore contém links, arquivo especial, montagem ou executável privilegiado.",
    )
    attrs = set(os.listxattr(path, follow_symlinks=False))
    need(
        attrs <= ({ACCESS_ACL} if directory else set()),
        "Apenas ACL POSIX de acesso em diretórios é admitida. Confira os outros atributos.",
    )
    result = {
        "type": "dir" if directory else "file",
        "mode": stat.S_IMODE(st.st_mode),
        "uid": st.st_uid,
        "gid": st.st_gid,
        "mtime_ns": st.st_mtime_ns,
        "size": 0 if directory else st.st_size,
        "id": [st.st_dev, st.st_ino, st.st_ctime_ns],
    }
    # O manifesto conserva os bytes originais sem conceder acesso à cópia privada.
    if ACCESS_ACL in attrs:
        value = os.getxattr(path, ACCESS_ACL, follow_symlinks=False)
        result["posix_acl_access_b64"] = base64.b64encode(value).decode("ascii")
    return result


VENVS = {".venv", "venv", "env", "python"}


def _venv_link(path, rel, item, device):
    # O destino textual é preservado em arquivo regular, sem atravessar
    # nem recriar um link durante a cópia, conferência ou restauração.
    parts = Path(rel).parts
    error = "Link fora dos formatos de ambiente Python admitidos na preparação. Preserve a árvore para revisão."
    need(len(parts) >= 2 and parts[0] == "saas-control", error)
    tail = parts[2:] if parts[1] in VENVS else parts[1:]
    target = os.readlink(path)
    if tail == ("lib64",):
        need(target == "lib", error)
    else:
        names = ("python", "python3", "python3.12")
        need(len(tail) == 2 and tail[0] == "bin" and tail[1] in names, error)
        need(
            target in names
            or target
            in (
                "/usr/bin/python3",
                "/usr/bin/python3.12",
                "/usr/local/bin/python3",
                "/usr/local/bin/python3.12",
            ),
            error,
        )
    need(
        item.st_dev == device
        and item.st_nlink == 1
        and not os.listxattr(path, follow_symlinks=False),
        error,
    )
    return {
        "type": "file",
        "inactive_link_target": target,
        "mode": stat.S_IMODE(item.st_mode),
        "uid": item.st_uid,
        "gid": item.st_gid,
        "mtime_ns": item.st_mtime_ns,
        "size": len(target.encode()),
        "id": [item.st_dev, item.st_ino, item.st_ctime_ns],
    }


def _tree(root, *, prepared_base=False):
    _mounts(root)
    device = root.lstat().st_dev
    tree = {}
    stack = [root]
    while stack:
        item = stack.pop()
        rel = item.relative_to(root).as_posix()
        need(all(ord(ch) >= 32 and ord(ch) != 127 for ch in rel))
        st = item.lstat()
        row = (
            _venv_link(
                item, "saas-control/" + rel if prepared_base else rel, st, device
            )
            if stat.S_ISLNK(st.st_mode)
            else _metadata(item, st, device)
        )
        tree[rel] = row
        if row["type"] == "dir":
            stack.extend(item.iterdir())
    for rel, row in tree.items():
        if "inactive_link_target" in row:
            prefix = Path() if prepared_base else Path("saas-control")
            head = Path(rel).relative_to(prefix).parts[0]
            if head in VENVS:
                prefix = prefix / head
            config = tree.get((prefix / "pyvenv.cfg").as_posix(), {})
            need(
                config.get("type") == "file" and "inactive_link_target" not in config,
                "Ambiente Python não identificado.",
            )
    return tree


def _stats(tree):
    return {
        "bytes": sum(e["size"] for e in tree.values()),
        "files": sum(e["type"] == "file" for e in tree.values()),
        "directories": sum(e["type"] == "dir" for e in tree.values()),
    }


def _report(service, tree):
    return {
        "ok": True,
        "unit": UNIT,
        "version": VERSION,
        "port": service.port,
        "health": True,
        "paths": list(PATHS),
        "scope": "domain-v1",
        "estimated_free_bytes": _budget(tree),
        "service_active": True,
        "systemctl_fields": len(FIELDS) - len(getattr(service, "confirmed", ())),
        "empty_confirmed_by_dbus": list(getattr(service, "confirmed", ())),
        **_stats(tree),
    }


def _preflight(root, service):
    root = _target(root, service)
    _active(root, service)
    return _report(service, _tree(root))


def preflight(root):
    return _safe(lambda: _preflight(root, _System()))


def _private(path):
    path = _canonical(path)
    st = path.stat()
    need(
        path.is_dir()
        and st.st_uid == os.geteuid()
        and stat.S_IMODE(st.st_mode) == 0o700
        and not os.listxattr(path),
        "Escolha uma pasta privada existente, própria, modo 0700 e sem ACL adicional.",
    )
    return path


def _destination(dest, excluded):
    dest = Path(dest)
    _private(dest.parent)
    need(
        dest.is_absolute()
        and dest.name not in ("", ".", "..")
        and not os.path.lexists(dest)
        and all(_apart(dest, x) for x in excluded),
        "Escolha uma pasta nova fora da instalação e da cópia de origem.",
    )
    return dest


def _budget(tree):
    return 3 * _stats(tree)["bytes"] + len(tree) * 16384 + 64 * 1024 * 1024


def _space(path, tree, *, restoring=False):
    # Quando a cópia já existe, só é preciso espaço para a restauração e SQLite.
    budget = _budget(tree) - (_stats(tree)["bytes"] if restoring else 0)
    need(
        shutil.disk_usage(path).free >= budget,
        "Espaço insuficiente para a cópia e o ensaio isolado.",
    )


def _file(src, dst, meta):
    fd = os.open(src, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    h = hashlib.sha256()
    with os.fdopen(fd, "rb") as f:
        before = os.fstat(fd)
        need(
            _metadata(src, before, meta["id"][0]) == meta,
            "A origem mudou durante a cópia.",
        )
        with dst.open("xb") as out:
            os.fchmod(out.fileno(), 0o600)
            for chunk in iter(lambda: f.read(1024 * 1024), b""):
                h.update(chunk)
                out.write(chunk)
            out.flush()
            os.fsync(out.fileno())
            need(
                out.tell() == before.st_size
                and _metadata(src, os.fstat(fd), meta["id"][0]) == meta,
                "Arquivo alterado durante a cópia.",
            )
    return h.hexdigest()


@contextlib.contextmanager
def _read_below(root, name, device):
    """Abre um item inventariado sem seguir links em nenhum componente."""
    parts = Path(name).parts
    need(parts and all(p not in ("/", ".", "..") for p in parts))
    flags = os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK
    with contextlib.ExitStack() as stack:
        parent = os.open(root, flags | os.O_DIRECTORY)
        stack.callback(os.close, parent)
        for part in parts[:-1]:
            parent = os.open(part, flags | os.O_DIRECTORY, dir_fd=parent)
            stack.callback(os.close, parent)
            need(os.fstat(parent).st_dev == device)
        fd = os.open(parts[-1], flags, dir_fd=parent)
        src = stack.enter_context(os.fdopen(fd, "rb"))
        st = os.fstat(fd)
        need(stat.S_ISREG(st.st_mode) and st.st_nlink == 1 and st.st_dev == device)
        yield src


def _prepare(root, scratch, tree):
    # Bases, WAL e diários de data/ ficam para a janela. O material antecipado
    # é descartável e nunca serve de manifesto ou ponto de recuperação.
    staged = {}
    for i, (name, item) in enumerate(tree.items()):
        if item["type"] != "file" or not name.startswith(
            ("public/", "hooks/", "data/storage/")
        ):
            continue
        tmp = scratch / str(i)
        try:
            with _read_below(root, name, item["id"][0]) as src, tmp.open("xb") as out:
                os.fchmod(out.fileno(), 0o600)
                h = hashlib.sha256()
                remaining = item["size"]
                while remaining:
                    block = src.read(min(remaining, 1024 * 1024))
                    if not block:
                        break
                    h.update(block)
                    out.write(block)
                    remaining -= len(block)
                if remaining or src.read(1):
                    # Tamanho mudou enquanto a aplicação estava atendendo.
                    continue
                out.flush()
                os.fsync(out.fileno())
            staged[name] = (tmp, h.hexdigest(), item["size"])
        except (FileNotFoundError, NotADirectoryError):
            # Anexo removido ou movido. O inventário com a unidade parada prevalece.
            continue
    _sync(scratch)
    return staged


def _reuse(root, name, destination, item, staged):
    candidate = staged.get(name)
    if not candidate:
        return None
    tmp, expected, size = candidate
    if size != item["size"]:
        return None
    # Exige todos os bytes da origem final, inclusive se tamanho, mtime e inode
    # parecerem idênticos. A cópia passa por outra leitura após a retomada.
    with _read_below(root, name, item["id"][0]) as src:
        if hashlib.file_digest(src, "sha256").hexdigest() != expected:
            return None
    need(not os.path.lexists(destination))
    tmp.rename(destination)
    return expected


def _copy(src, dst, tree, *, staged=None, metrics=None):
    records = {}
    dirs = []
    for name in sorted(tree, key=lambda k: len(Path(k).parts)):
        item = tree[name]
        row = {k: v for k, v in item.items() if k != "id"}
        if item["type"] == "dir":
            (dst / name).mkdir(mode=0o700)
            dirs.append(dst / name)
        elif "inactive_link_target" in item:
            raw = item["inactive_link_target"].encode()
            _write(dst / name, raw)
            row["sha256"] = _hash(raw)
        else:
            digest = _reuse(src, name, dst / name, item, staged) if staged else None
            if digest is None:
                digest = _file(src / name, dst / name, item)
            elif metrics is not None:
                metrics["reused_files"] += 1
                metrics["reused_bytes"] += item["size"]
            row["sha256"] = digest
        records[name] = row
    for path in reversed(dirs):
        _sync(path)
    need(_tree(src) == tree, "A árvore mudou durante a cópia.")
    return records


def _sqlite(payload, scratch):
    # Nunca abre o banco original. WAL e diários acompanham a cópia descartável.
    verified = 0
    for name in DB_NAMES:
        source = payload / "data" / name
        if name != "data.db" and not source.exists():
            continue
        _regular(source)
        with tempfile.TemporaryDirectory(dir=scratch) as tmp:
            db = Path(tmp) / name
            for suffix in ("", "-wal", "-shm", "-journal"):
                file = source.with_name(name + suffix)
                if file.exists():
                    _regular(file)
                    shutil.copyfile(file, db.with_name(name + suffix))
            with contextlib.closing(
                sqlite3.connect(db.as_uri() + "?mode=rw", uri=True)
            ) as conn:
                conn.execute("PRAGMA trusted_schema=OFF")
                conn.execute("PRAGMA query_only=ON")
                need(
                    conn.execute("PRAGMA integrity_check").fetchall() == [("ok",)],
                    "A integridade SQLite da cópia não foi confirmada.",
                )
                if name == "data.db":
                    need(
                        conn.execute("SELECT count(*) FROM _collections").fetchone()[0]
                        > 0,
                        "Não foi possível confirmar o catálogo PocketBase na cópia.",
                    )
        verified += 1
    return verified


def _compare(tree, reference):
    need(
        tree.keys() == reference.keys(),
        "A cópia contém entradas ausentes ou inesperadas.",
    )
    for name, row in tree.items():
        other = reference[name]
        need(
            "inactive_link_target" not in row,
            "A cópia de recuperação deve conter somente arquivos regulares e diretórios.",
        )
        if "inactive_link_target" in other:
            need(
                other.get("sha256") == _hash(other["inactive_link_target"].encode()),
                "Destino textual divergente do manifesto.",
            )
        need(
            row["type"] == other["type"] and row["size"] == other["size"],
            "A árvore da cópia diverge do manifesto.",
        )


def _check_copy(directory, records):
    tree = _tree(directory)
    _compare(tree, records)
    for name, entry in tree.items():
        if entry["type"] == "file":
            need(
                _digest(directory / name) == records[name]["sha256"],
                "O conteúdo da cópia diverge do manifesto.",
            )
    need(_tree(directory) == tree, "A cópia foi alterada durante a conferência.")
    return tree


def _manifest(source, expected):
    path = source / "manifest.json"
    need(
        _regular(path).st_size <= LIMIT
        and isinstance(expected, str)
        and re.fullmatch("[a-fA-F0-9]{64}", expected),
        "Confira o SHA-256 independente do manifesto.",
    )
    raw = path.read_bytes()
    need(_hash(raw) == expected.lower(), "SHA-256 do manifesto divergente.")
    manifest = json.loads(raw)
    need(
        raw == _json(manifest)
        and set(manifest) == {"format", "unit", "version", "binary_sha256", "entries"}
        and manifest["format"] == 1
        and manifest["unit"] == UNIT
        and manifest["version"] == VERSION
        and manifest["binary_sha256"] == PB_SHA256
    )
    records = manifest["entries"]
    need(all(records[n]["type"] == "dir" for n in (".", *PATHS)))
    need(
        all(records[n]["type"] == "file" for n in ("data/data.db", "public/index.html"))
    )
    return records, raw


def _restore(source, destination, expected):
    source = _private(source)
    need(
        _apart(source, ROOT),
        "A origem da recuperação deve ficar fora da instalação.",
    )
    destination = _destination(destination, [source, ROOT])
    records, raw = _manifest(source, expected)
    payload = source / "payload"
    _private(payload)
    tree = _tree(payload)
    _compare(tree, records)
    _space(destination.parent, tree, restoring=True)
    destination.mkdir(mode=0o700)
    restored = destination / "payload"
    # A travessia usa exclusivamente os nomes reais da árvore inventariada.
    copy = _copy(payload, restored, tree)
    for name, entry in copy.items():
        if entry["type"] == "file":
            need(
                entry["sha256"] == records[name]["sha256"],
                "SHA-256 de arquivo divergente na restauração.",
            )
    _check_copy(restored, records)
    count = _sqlite(restored, destination)
    _write(destination / "manifest.json", raw)
    _sync(destination)
    _sync(destination.parent)
    return {
        "ok": True,
        "isolated": True,
        "backup_verified": True,
        "isolated_restore_verified": True,
        "manifest_sha256": _hash(raw),
        "sqlite_verified": count,
        **_stats(tree),
    }


def restore_copy(source, destination, expected_sha256):
    return _safe(lambda: _restore(source, destination, expected_sha256))


def _verify(source, expected):
    source = _private(source)
    _private(source.parent)
    need(_apart(source, ROOT), "Use uma cópia externa à instalação.")
    with tempfile.TemporaryDirectory(dir=source.parent, prefix=".conferencia-") as tmp:
        return _restore(source, Path(tmp) / "isolada", expected)


def verify_backup(source, expected_sha256):
    return _safe(lambda: _verify(source, expected_sha256))


def _resume(root, service, binding, previous):
    try:
        state = service.show()
        if state.get("ActiveState") == "active":
            # A parada pode ter sido rejeitada. Não solicitar outro início.
            need(_profile(root, service, state, running=True) == binding)
            return
        _inactive(service, previous, binding, state)
        service.start()
        deadline = time.monotonic() + 30
        while True:
            try:
                current = _active(root, service)
                break
            except Exception:
                if time.monotonic() >= deadline:
                    raise
                time.sleep(0.25)
        need(current == binding)
    except TransitionError as exc:
        raise TransitionError(
            f"URGENTE. Retomada não confirmada. {exc} Confira a unidade original antes de prosseguir."
        ) from None
    except BaseException:  # noqa: BLE001 — até interrupções exigem aviso se a retomada não foi confirmada.
        raise TransitionError(
            "URGENTE. A retomada da unidade original não foi confirmada. Suspenda a transição e confira localmente a unidade e a saúde."
        ) from None


def _inactive(service, previous, binding, state=None):
    if state is None:
        state = service.show()
    need(
        _profile(service.root, service, state, running=False) == binding,
        "FragmentPath, WorkingDirectory ou ExecStart mudou após a parada.",
    )
    need(
        not (Path("/proc") / previous).exists(),
        "MainPID anterior ainda presente. Parada não confirmada.",
    )


def _offline(root, service, dest, binding, staged=None, metrics=None):
    state = service.show()
    need(
        _profile(root, service, state, running=True) == binding,
        "Unidade alterada antes da parada.",
    )
    previous = state["MainPID"]
    started = time.monotonic()
    try:
        service.stop()
        _inactive(service, previous, binding)
        tree = _tree(root)
        # A pré-cópia ocupa até uma árvore. Ela será descartada antes do ensaio.
        _space(dest.parent, tree, restoring=staged is not None)
        records = _copy(root, dest / "payload", tree, staged=staged, metrics=metrics)
        if staged is not None:
            _sync(dest / ".precopy")
        _inactive(service, previous, binding)
        raw = _json(
            {
                "format": 1,
                "unit": UNIT,
                "version": VERSION,
                "binary_sha256": PB_SHA256,
                "entries": records,
            }
        )
        need(len(raw) <= LIMIT, "Manifesto excede o limite.")
        _write(dest / "manifest.json", raw)
        _sync(dest)
        _sync(dest.parent)
        return _hash(raw)
    finally:
        # Inclusive se a solicitação de parada expirou ou a cópia não coube no disco.
        _resume(root, service, binding, previous)
        if metrics is not None:
            metrics["stop_to_health_seconds"] = round(time.monotonic() - started, 3)


@contextlib.contextmanager
def _finish_restart():
    # Em terminal local, uma desconexão ou SIGTERM não deve abandonar a unidade parada.
    if threading.current_thread() is not threading.main_thread():
        yield
        return
    pending = []

    def defer(signum, frame):
        pending.append(signum)

    previous = {}
    try:
        for signum in (signal.SIGHUP, signal.SIGTERM):
            previous[signum] = signal.signal(signum, defer)
        yield
    finally:
        for signum, handler in previous.items():
            signal.signal(signum, handler)
    need(
        not pending,
        "Interrupção recebida. Unidade retomada. Confira a cópia antes de repetir.",
    )


def _backup(root, destination, service, *, precopy=False):
    root = _target(root, service)
    dest = _destination(destination, [root])
    fd = os.open(root, os.O_DIRECTORY | os.O_RDONLY | os.O_NOFOLLOW)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        binding = _active(root, service)
        live = _tree(root)
        parent = dest.parent.stat()
        need(
            not any(
                row["id"][:2] == [parent.st_dev, parent.st_ino] for row in live.values()
            ),
            "A pasta de backup aponta para a árvore ativa.",
        )
        _space(dest.parent, live)
        dest.mkdir(mode=0o700)
        _sync(dest.parent)
        metrics = {
            "mode": "precopy" if precopy else "offline",
            "precopy_seconds": 0,
            "reused_files": 0,
            "reused_bytes": 0,
        }
        staged = None
        scratch = dest / ".precopy"
        if precopy:
            started = time.monotonic()
            scratch.mkdir(mode=0o700)
            staged = _prepare(root, scratch, live)
            metrics["precopy_seconds"] = round(time.monotonic() - started, 3)
        need(_active(root, service) == binding, "A unidade mudou antes da parada.")
        with _finish_restart(), service.hold():
            digest = _offline(root, service, dest, binding, staged, metrics)
        if precopy:
            # Descarta apenas os temporários da nova cópia privada, após a retomada.
            shutil.rmtree(scratch)
            _sync(dest)
        result = _verify(dest, digest)
        need(
            _active(root, service) == binding,
            "A unidade mudou após a verificação da cópia.",
        )
        return {
            **_report(service, live),
            **result,
            **metrics,
            "production_restored": False,
        }
    finally:
        os.close(fd)


def backup(root, destination, *, precopy=False):
    """A chamada explícita autoriza parar e reiniciar somente a unidade fixa."""
    return _safe(lambda: _backup(root, destination, _System(), precopy=precopy))


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    modes = cli.add_subparsers(dest="action", required=True)
    for name in ("preflight", "backup", "verify", "restore-copy"):
        p = modes.add_parser(name)
        if name in ("preflight", "backup"):
            p.add_argument("--root", type=Path, default=ROOT)
        else:
            p.add_argument("--source", type=Path, required=True)
            p.add_argument("--sha256", required=True)
        if name in ("backup", "restore-copy"):
            p.add_argument("--destination", type=Path, required=True)
        if name == "backup":
            p.add_argument(
                "--precopy",
                action="store_true",
                help="Antecipa arquivos estáticos e anexos. Ainda exige parada autorizada.",
            )
            p.add_argument(
                "--confirm-stop",
                action="store_true",
                required=True,
                help="Autoriza a interrupção e retomada da unidade fixa para a cópia",
            )
    args = cli.parse_args()
    try:
        if args.action == "preflight":
            result = preflight(args.root)
        elif args.action == "backup":
            result = backup(args.root, args.destination, precopy=args.precopy)
        elif args.action == "verify":
            result = verify_backup(args.source, args.sha256)
        else:
            result = restore_copy(args.source, args.destination, args.sha256)
    except TransitionError as exc:
        print(json.dumps({"ok": False, "error": str(exc)}, ensure_ascii=False))
        raise SystemExit(2) from None
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
