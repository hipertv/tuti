"""Transição aditiva e local. Toda a implantação inicial é executada pelo operador fora do painel."""

import argparse, contextlib, ctypes, fcntl, hashlib, io, json, os, platform, pwd, re, shutil, socket
import sqlite3, stat, subprocess, sys, tempfile, time, uuid, zipfile
from pathlib import Path

SOURCE = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(SOURCE / "tools"))
import transition_backup as backup

ROOT = backup.ROOT
PROFILES = {
    "original": ("gestor-control", "gestor-controle"),
    "prepared": ("saas-control", "gestorcontrol"),
}
BASE = ROOT / PROFILES["original"][0]
ACCOUNT = PROFILES["original"][1]
UNIT = "gestor-saas-domain-v1-control.service"
SERVICE = Path("/etc/systemd/system") / UNIT
PACKAGE = "GESTOR-XUI-UPGRADE-0.3.2.zip"
PUB = "assinatura-032.pem"
ENV = {
    "PATH": "/usr/bin:/bin",
    "LANG": "C.UTF-8",
    "HOME": "/nonexistent",
    "TERM": "xterm",
    "PYTHONDONTWRITEBYTECODE": "1",
}


class Blocked(Exception):
    pass


def need(value, msg="Verificação incompatível. Confira o guia da transição."):
    if not value:
        raise Blocked(msg)


def findings(errors):
    if errors:
        raise Blocked(
            "Conferência bloqueada. Preserve a instalação.\n" + "\n".join(errors)
        )


def examine(errors, label, operation):
    """Agrupe apenas diagnósticos locais. Nunca continue uma alteração após falha."""
    try:
        return operation()
    except (Blocked, backup.TransitionError) as exc:
        errors.append(label + " — " + str(exc))
    except (OSError, ValueError, KeyError, sqlite3.Error, subprocess.SubprocessError):
        errors.append(label + " — não foi possível concluir a verificação local.")


def sha(b):
    return hashlib.sha256(b).hexdigest()


def read(p, limit=64000000):
    need(not p.is_symlink() and p.is_file() and p.stat().st_size <= limit)
    return p.read_bytes()


def write(p, b, mode=0o644):
    p.parent.mkdir(parents=True, exist_ok=True, mode=0o755)
    with p.open("xb") as f:
        os.fchmod(f.fileno(), mode)
        f.write(b)
        f.flush()
        os.fsync(f.fileno())


def command(*args, cwd="/", show=False, timeout=150):
    try:
        return subprocess.run(
            args,
            check=True,
            cwd=cwd,
            timeout=timeout,
            env=ENV,
            stdin=None if show else subprocess.DEVNULL,
            stdout=None if show else subprocess.PIPE,
            stderr=None if show else subprocess.PIPE,
        ).stdout
    except (subprocess.SubprocessError, OSError):
        raise Blocked(
            "Etapa local não confirmada. Confira pré-requisitos, logs privados da unidade e estado da transição."
        ) from None


def signature(public, raw, sig):
    need(
        len(sig) == 64
        and re.fullmatch(
            rb"-----BEGIN PUBLIC KEY-----\r?\nMCowBQYDK2VwAyEA[A-Za-z0-9+/]{43}=\r?\n-----END PUBLIC KEY-----\r?\n?",
            public,
        ),
        "Use somente a pública Ed25519 em PEM.",
    )
    with tempfile.TemporaryDirectory() as t:
        d = Path(t)
        for name, b in [("public", public), ("raw", raw), ("sig", sig)]:
            write(d / name, b, 0o600)
        command(
            "/usr/bin/openssl",
            "pkeyutl",
            "-verify",
            "-pubin",
            "-inkey",
            d / "public",
            "-rawin",
            "-in",
            d / "raw",
            "-sigfile",
            d / "sig",
        )


def verify_tree(folder, expected):
    raw = read(folder / "SHA256SUMS")
    need(
        re.fullmatch("[0-9a-f]{64}", expected) and sha(raw) == expected,
        "Manifesto divergente da referência independente.",
    )
    signature(read(folder / "releases" / PUB), raw, read(folder / "SHA256SUMS.sig"))
    entries = {}
    for line in raw.decode().splitlines():
        digest, name = line.split("  ", 1)
        need(
            name not in entries
            and re.fullmatch(r"[A-Za-z0-9_+@./-]+", name)
            and all(x not in ("", ".", "..") for x in name.split("/"))
        )
        entries[name] = digest
    got = set()
    for p in folder.rglob("*"):
        need(not p.is_symlink())
        if p.is_dir():
            continue
        name = p.relative_to(folder).as_posix()
        if name in ("SHA256SUMS", "SHA256SUMS.sig"):
            continue
        need(
            name in entries and sha(read(p)) == entries[name],
            "Arquivo divergente da entrega assinada.",
        )
        got.add(name)
    need(got == set(entries), "Pacote incompleto.")
    return entries


def approved(folder, key, key_sha, package):
    public = read(key, 256)
    need(sha(public) == key_sha, "Impressão da chave da organização divergente.")
    supplied = read(package, 32 * 1024 * 1024)
    source = read(folder / "releases" / PACKAGE)
    # Reassinar preserva todos os bytes, inclusive nomes, tamanhos e posições. Só muda a assinatura e CRC.
    from binascii import crc32

    with zipfile.ZipFile(io.BytesIO(source)) as z:
        item = z.getinfo("manifest.sig")
        start = item.header_offset + 30 + len(item.filename)
        signed = supplied[start : start + 64]
        signature(public, z.read("manifest.json"), signed)
        need(signed != z.read(item), "Use uma chave permanente da organização.")
        match = bytearray(source)
        match[start : start + 64] = signed
        crc = crc32(signed).to_bytes(4, "little")
        match[item.header_offset + 14 : item.header_offset + 18] = crc
        central = z.start_dir + 46 + len("manifest.json")
        need(source[central : central + 4] == b"PK\x01\x02")
        match[central + 16 : central + 20] = crc
        need(
            supplied == match,
            "O pacote autorizado deve preservar integralmente o conteúdo original.",
        )
    return public, supplied


def unit_text():
    return f"""[Unit]
Description=Gestor domain-v1 - controle e atualizacoes locais
After=network.target {backup.UNIT}

[Service]
Type=simple
User={ACCOUNT}
WorkingDirectory={BASE}/backend
ExecStart={BASE}/python/bin/python -B -m control.installed serve
Restart=on-failure
RestartSec=5
KillMode=mixed
TimeoutStopSec=180
UMask=0077
NoNewPrivileges=yes
CapabilityBoundingSet=
PrivateTmp=yes
PrivateDevices=yes
ProtectSystem=strict
ProtectHome=yes
ReadWritePaths={BASE}/state
InaccessiblePaths={ROOT}/data {ROOT}/hooks {ROOT}/public
ProtectKernelTunables=yes
ProtectKernelModules=yes
ProtectControlGroups=yes
RestrictSUIDSGID=yes
RestrictAddressFamilies=AF_UNIX AF_INET AF_INET6
LockPersonality=yes

[Install]
WantedBy=multi-user.target
""".encode()


def system(*a):
    return command("/usr/bin/systemctl", *a, timeout=240).decode().strip()


def service_absent():
    seen = subprocess.run(
        ["/usr/bin/systemctl", "show", UNIT, "-p", "LoadState", "--value"],
        env=ENV,
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
        timeout=20,
    )
    need(
        not os.path.lexists(SERVICE)
        and seen.returncode in (0, 4)
        and seen.stdout.strip() == b"not-found",
        "Já existe unidade auxiliar. Não será substituída.",
    )


def profile(name):
    global BASE, ACCOUNT
    directory, ACCOUNT = PROFILES[name]
    BASE = ROOT / directory


def prepared():
    return BASE.name == PROFILES["prepared"][0]


def reserve():
    return ROOT / ".gestor-preparo-032"


def identity(path):
    item = path.lstat()
    return [item.st_dev, item.st_ino]


# SHA-256 do catálogo SQLite ordenado e do catálogo com todas as linhas.
# Referências produzidas por auth.init, web.setup e portal.init nas entregas
# anteriores. Apenas o estado inicial exato, sem contas nem ajustes, é aceito.
EMPTY_SCHEMAS = {
    "f34556bf9146bd23a54ebfb278e616d605ac6818156424b46e2b8fb1a85d9df6": {
        "2c6107b5672d386c897eed1df83cbbb59b7bddb7fb988dc633b4c4a607e07a06"
    },
    "7b078bc4f9c31b5339c0f148df4089d99e39b410dea71e2d39cc2eed73fd3da6": {
        "2b0426c8ce7389f5077995c0e94944c841faf831af4d3bb3d1cd41af0456d4b6",
        "5b48d13598b00399da88a2df97ead95a6040321521c96dc029498050eb63a980",
    },
    "c49c1b7c64a1852c760d1ffd3f6a89a186eced77f0da1333eeece3b4b9ff306a": {
        "e37f9f90e9d0262cd646bacbd400063b096622f1577c1ca938e73b0cdfbab42f"
    },
    "4cd1ce3e0cf79c2215e96006041c0e702e5a8dd5dea90e1b92f7aa09aebde0c": {
        "61a66a4711aca2e861b77e5ee57bb6dddb509010708013baba2fe45ebc3cac29"
    },
    "3bc538800104ea17cc05b261fb049827a5fa2b24c23dab0dfa9b124728f404bd": {
        "6a16d460d05b305fdca7610bbbc03fab0d4686890953177b1a5b3a6bf5389bab",
        "10c01b7c793766f259c95e87f22e07b59122d5b73c2347272b7dc10121fa2969",
    },
}


def only_empty_database(folder, name, tree):
    issue = "Banco administrativo incompatível ou com dados/configurações. Preserve a preparação para migração específica."
    # Nunca abra o SQLite ativo. A cópia privada inclui o WAL e o diário.
    # SQLite pode reconstruir o índice compartilhado na pasta descartável.
    try:
        with tempfile.TemporaryDirectory(prefix="gestor-preparo-") as directory:
            local = Path(directory) / "admin.db"
            for suffix in ("", "-wal", "-journal"):
                rel = name + suffix
                if rel not in tree:
                    continue
                item = tree[rel]
                need(
                    item["size"] <= 128 * 1024**2
                    and "inactive_link_target" not in item,
                    issue,
                )
                with backup._read_below(folder, rel, folder.stat().st_dev) as f:
                    raw = f.read(128 * 1024**2 + 1)
                need(sha(raw) == item["sha256"], issue)
                write(Path(str(local) + suffix), raw, 0o600)
            with contextlib.closing(
                sqlite3.connect(local.as_uri() + "?mode=rw", uri=True)
            ) as db:
                db.execute("PRAGMA trusted_schema=OFF")
                db.execute("PRAGMA query_only=ON")
                db.setlimit(sqlite3.SQLITE_LIMIT_LENGTH, 1024 * 1024)
                schema = db.execute(
                    "SELECT type,name,tbl_name,sql FROM sqlite_schema ORDER BY type,name LIMIT 256"
                ).fetchall()
                accepted = EMPTY_SCHEMAS.get(sha(json.dumps(schema).encode()))
                need(
                    accepted
                    and not db.execute(
                        "SELECT 1 FROM sqlite_schema LIMIT 1 OFFSET 256"
                    ).fetchone(),
                    issue,
                )
                need(
                    db.execute("PRAGMA integrity_check").fetchall() == [("ok",)], issue
                )
                need(
                    not db.execute("SELECT 1 FROM admins LIMIT 1").fetchone(),
                    "Há administrador cadastrado. Preserve a instalação e planeje migração vinculada.",
                )
                rows = {}
                for kind, table, _, _ in schema:
                    if kind != "table":
                        continue
                    if table not in {
                        "saas_schema",
                        "portal_schema",
                        "business_schema",
                        "saas_settings",
                    }:
                        need(
                            not db.execute(
                                f'SELECT 1 FROM "{table}" LIMIT 1'
                            ).fetchone(),
                            issue,
                        )
                        rows[table] = []
                    else:
                        rows[table] = db.execute(
                            f'SELECT * FROM "{table}" LIMIT 2'
                        ).fetchall()
                need(
                    sha(json.dumps([schema, rows], sort_keys=True).encode())
                    in accepted,
                    issue,
                )
    except (sqlite3.Error, TypeError, OSError, ValueError):
        raise Blocked(issue) from None


def no_prepared_service(uid):
    # Somente identidade e diretório de trabalho. Nenhuma linha de comando,
    # variável, chave ou nome de cliente é lido ou incluído no diagnóstico.
    text = system("show", "--all", "--property=User,WorkingDirectory", "*.service")
    need(
        "User=" in text and "WorkingDirectory=" in text,
        "Não foi possível conferir vínculos das unidades carregadas.",
    )
    conflict = "Há unidade vinculada ou processo da conta preparada. Preserve a instalação ativa."
    for line in text.splitlines():
        key, _, value = line.partition("=")
        if key == "User":
            need(value not in {ACCOUNT, str(uid)}, conflict)
        if key == "WorkingDirectory":
            need(not Path(value.lstrip("-")).is_relative_to(BASE), conflict)
    for item in Path("/proc").iterdir():
        if not item.name.isdigit():
            continue
        try:
            need(item.stat().st_uid != uid, conflict)
        except FileNotFoundError:
            continue


def tree_digest(records):
    return sha(json.dumps(records, sort_keys=True).encode())


def inventory(folder):
    # O mesmo conjunto de nomes, conteúdo, proprietários e ACL precisa estar
    # no backup verificado e na reserva privada antes de criar o novo estado.
    raw = backup._tree(folder, prepared_base=True)
    records = {}
    databases = []
    device = folder.stat().st_dev
    for name, item in raw.items():
        row = {k: v for k, v in item.items() if k != "id"}
        if "inactive_link_target" in item:
            row["sha256"] = sha(item["inactive_link_target"].encode())
        elif item["type"] == "file":
            with backup._read_below(folder, name, device) as f:
                if f.read(16) == b"SQLite format 3\x00":
                    databases.append(name)
                f.seek(0)
                row["sha256"] = hashlib.file_digest(f, "sha256").hexdigest()
        records[(Path("saas-control") / name).as_posix()] = row
        raw[name] = row
    return raw, databases, tree_digest(records)


# Estes índices vêm da distribuição assinada. Nenhum manifesto da árvore
# examinada pode autorizar arquivos. O código e o venv antigos ficam inativos.
PREPARED_REFERENCES = {
    "releases/base-022.sha256": "4dd8ae6df45e8b894ca68ebf5fb7d0323265fbc03b6c00432b73956987548925",
    "releases/base-030.sha256": "a1a73a8961500eea79b85e068513402693a6fcfa79ddf734cc34fc6cc8279855",
    "releases/base-031.sha256": "40698420a1f289d1fbaa625667ab83b20858357b04d71f3c49d734909c4132d3",
    "releases/base-transition-031.sha256": "d1ec4d766edc2be50671aadb8546a445dd48eb549c064cdc2487faf25efb1875",
}
LOCK_PATH = "config/requirements-locked.txt"
PINS_DIGEST = "dd8eb08edfa72511c33a7e2b38c1a1025136db9d4445703c462a817443ee26f3"


def trusted_materials():
    records = {}
    for manifest, expected in [*PREPARED_REFERENCES.items(), ("SHA256SUMS", None)]:
        raw = read(SOURCE / manifest)
        if expected:
            need(sha(raw) == expected, "Índice de referência divergente em " + manifest)
            records.setdefault(expected, set()).add(("SHA256SUMS",))
        for line in raw.decode().splitlines():
            checksum, name = line.split("  ", 1)
            records.setdefault(checksum, set()).add(Path(name).parts)
    return records


def fixed_packages(raw, errors=None):
    # Gramática intencionalmente pequena. O arquivo local nunca é passado ao pip.
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeError:
        raise Blocked(LOCK_PATH + " precisa estar em UTF-8.") from None
    own = errors is None
    if own:
        errors = []
    pins = {}
    for number, line in enumerate(text.splitlines(), 1):
        line = line.strip(" \t")
        if not line or line.startswith("#"):
            continue
        match = re.fullmatch(
            r"([a-zA-Z0-9]+(?:[-_.]+[a-zA-Z0-9]+)*)[ \t]*==[ \t]*"
            r"([0-9]+(?:\.[0-9]+)+)(?:[ \t]+--hash=sha256:([a-fA-F0-9]{64}))?"
            r"(?:[ \t]+#.*)?",
            line,
        )
        issue = f"{LOCK_PATH}, linha {number}. Exige um pacote por linha, sem repetição, com versão exata."
        if not match:
            errors.append(issue)
            continue
        name = re.sub(r"[-_.]+", "-", match[1].lower())
        if name in pins:
            errors.append(issue)
            continue
        pins[name] = (match[2], (match[3] or "").lower())
    if own:
        findings(errors)
    return pins


def check_local_pins(folder, row):
    issue = (
        LOCK_PATH
        + " incompatível. Preserve o arquivo e confira as 20 versões da referência assinada."
    )
    need(
        row["type"] == "file"
        and "inactive_link_target" not in row
        and row["size"] <= 65536,
        issue,
    )
    ref = read(SOURCE / "tools/transition/preparation.lock", 65536)
    need(
        sha(ref) == PINS_DIGEST,
        "A referência de dependências da distribuição divergiu.",
    )
    expected = fixed_packages(ref)
    with backup._read_below(folder, LOCK_PATH, folder.stat().st_dev) as f:
        raw = f.read(65537)
    need(len(raw) <= 65536 and sha(raw) == row["sha256"], issue)
    errors = []
    found = fixed_packages(raw, errors)
    if len(expected) != 20 or found.keys() != expected.keys():
        errors.append(issue)
    for number, name in enumerate(found, 1):
        if name not in expected:
            errors.append(f"{LOCK_PATH} tem pacote fora da lista na posição {number}.")
    for name, (version, digest) in expected.items():
        if name not in found:
            errors.append(f"{LOCK_PATH} não contém {name}=={version}.")
        else:
            local_version, local_digest = found[name]
            if (
                local_version != version
                or not digest
                or local_digest not in ("", digest)
            ):
                errors.append(
                    f"{LOCK_PATH} diverge na versão ou no hash esperado de {name}=={version}."
                )
    findings(errors)
    return len(found)


def inspect_preparation(folder):
    files, databases, digest = inventory(folder)
    errors = []
    if len(databases) != 1:
        errors.append(
            "Exige exatamente um banco administrativo. Conferência do esquema impedida."
        )
    sidecars = {
        db + suffix for db in databases for suffix in ("", "-wal", "-shm", "-journal")
    }
    if len(databases) == 1:
        examine(
            errors,
            "Banco administrativo",
            lambda: only_empty_database(folder, databases[0], files),
        )
    known = trusted_materials()
    counts = dict(
        official=0,
        environment=0,
        dependency_files=0,
        keys=0,
        database_files=0,
        bytecode=0,
    )
    locked = 0
    unknown = []
    environments = []
    for base in [Path(), *(Path(n) for n in sorted(backup.VENVS))]:
        if files.get(str(base / "pyvenv.cfg"), {}).get("type") == "file":
            environments.append(base)
    if len(environments) > 1:
        errors.append("Há mais de um ambiente Python na preparação.")
    keys = 0
    for name, row in files.items():
        p = Path(name)
        if name == LOCK_PATH:
            locked = examine(errors, LOCK_PATH, lambda: check_local_pins(folder, row))
            counts["dependency_files"] += 1
            continue
        if row["type"] == "dir":
            continue
        if name in sidecars:
            counts["database_files"] += 1
            continue
        if environments and p.is_relative_to(environments[0]):
            rel = p.relative_to(environments[0])
            if rel.parts[0] in {
                "bin",
                "lib",
                "lib64",
                "include",
                "share",
                "pyvenv.cfg",
            }:
                if (
                    p.suffix.lower()
                    in {".sqlite", ".sqlite3", ".db", ".key", ".env", ".ini.local"}
                    or p.name == ".env"
                ):
                    errors.append(
                        "Revise dados ou configuração no ambiente Python em "
                        + json.dumps(name)
                    )
                counts["environment"] += 1
                continue
        if any(
            p.parts[-len(parts) :] == parts for parts in known.get(row["sha256"], ())
        ):
            counts["official"] += 1
            continue
        if "__pycache__" in p.parts and p.suffix == ".pyc":
            counts["bytecode"] += 1
            continue
        if row["size"] == 32 and (
            p.suffix.lower() == ".key"
            or p.name in {"data_key", "master_key", "control_key", "secret.key.bin"}
        ):
            keys += 1
            continue
        unknown.append(name)
    if unknown:
        # Somente caminhos relativos, escapados para o terminal privado.
        errors.append(
            f"{len(unknown)} arquivo(s) sem correspondência de caminho e SHA-256."
        )
        errors.extend(
            "Arquivo " + json.dumps(name, ensure_ascii=True) for name in sorted(unknown)
        )
    counts["keys"] = keys
    if keys > 1:
        errors.append(
            "Há múltiplas chaves na preparação. Preserve-as para análise local."
        )
    findings(errors)
    return {
        "prepared_state": "initial_without_accounts",
        "preparation_counts": counts,
        "locked_dependencies": locked,
        "database_schema": "recognized_initial",
        "database_integrity": "ok",
        "admins": 0,
        "legacy_environment": bool(environments),
        "legacy_key_reserved": bool(keys),
        "prepared_digest": digest,
    }


def matching_backup(destination, checked, details):
    if "prepared_digest" not in details:
        return
    records, _ = backup._manifest(destination, checked["manifest_sha256"])
    selected = {
        k: v
        for k, v in records.items()
        if k == "saas-control" or k.startswith("saas-control/")
    }
    need(
        tree_digest(selected) == details["prepared_digest"],
        "A preparação diverge do backup. Preserve o estado atual.",
    )


def safe_existing(path, uid, *, allow_contents=False):
    need(
        not path.is_symlink()
        and path.is_dir()
        and path.stat().st_uid in {os.geteuid(), uid}
        and not path.stat().st_mode & stat.S_IWOTH
        and path.stat().st_dev == ROOT.stat().st_dev
        and (allow_contents or not any(path.iterdir())),
        "Confira saas-control local, sem link, sob root ou gestorcontrol e sem escrita pública. Para preparação inicial não vazia use --preserve-prepared após revisão.",
    )
    return identity(path)


def unique_profile():
    for directory, _ in PROFILES.values():
        other = ROOT / directory
        need(
            other == BASE or not os.path.lexists(other),
            "Outro caminho de controle já existe. Não crie uma segunda instalação. Para saas-control use --profile prepared.",
        )


def candidate(user, preserve=False, details=None):
    unique_profile()
    need(
        not os.path.lexists(reserve())
        and not os.path.lexists(ROOT / ".gestor-preparo-031"),
        "Existe uma reserva da preparação anterior. Confira o estado privado antes de prosseguir.",
    )
    if prepared():
        original = safe_existing(BASE, user.pw_uid, allow_contents=preserve)
        if preserve:
            no_prepared_service(user.pw_uid)
        if any(BASE.iterdir()):
            need(preserve and details is not None)
            details.update(inspect_preparation(BASE))
        elif details is not None:
            details["prepared_state"] = "empty"
        return original
    need(not os.path.lexists(BASE), "Existe controle anterior. Nada será sobrescrito.")
    return None


def rename(source, destination, *, exchange=False):
    # Linux/glibc. RENAME_EXCHANGE mantém o nome ativo. RENAME_NOREPLACE
    # impede substituição de um destino preexistente, mesmo que esteja vazio.
    libc = ctypes.CDLL(None, use_errno=True)
    rc = libc.renameat2(
        -100, os.fsencode(source), -100, os.fsencode(destination), 2 if exchange else 1
    )
    need(
        rc == 0,
        "Troca atômica indisponível ou caminho alterado. Confira a preparação preservada.",
    )


def allocate(previous):
    if previous is None:
        BASE.mkdir(mode=0o755)
        return
    # A pasta preparada pode ser gravável pela conta do serviço. Guarde seu
    # inode e ACL sem modificar permissões. A árvore de código pertence a root.
    holder = reserve()
    holder.mkdir(mode=0o700)
    saved = holder / BASE.name
    try:
        saved.mkdir(mode=0o755)
        try:
            need(identity(BASE) == previous, "A pasta preparada mudou.")
            rename(BASE, saved, exchange=True)
        except BaseException:
            saved.rmdir()
            raise
    except BaseException:
        holder.rmdir()
        raise


def preserved(previous):
    holder = reserve()
    saved = holder / BASE.name
    need(
        not holder.is_symlink()
        and holder.is_dir()
        and holder.stat().st_uid == os.geteuid()
        and stat.S_IMODE(holder.stat().st_mode) == 0o700
        and list(holder.iterdir()) == [saved]
        and not saved.is_symlink()
        and saved.is_dir()
        and identity(saved) == previous,
        "Reserva da preparação divergente. Confira a situação local sem sobrescrever os diretórios.",
    )
    return saved


def account():
    try:
        user = pwd.getpwnam(ACCOUNT)
    except KeyError:
        raise Blocked(
            "Conta dedicada ausente. Confira o perfil escolhido no guia. Para gestorcontrol use --profile prepared."
        ) from None
    need(
        user.pw_uid > 0
        and user.pw_gid > 0
        and user.pw_shell.endswith(("/nologin", "/false"))
        and set(os.getgrouplist(ACCOUNT, user.pw_gid)) == {user.pw_gid},
        "Use conta dedicada sem login, privilégios ou grupos adicionais.",
    )
    return user


def as_service(*a, cwd=None, show=False, timeout=150):
    return command(
        "/usr/sbin/runuser",
        "-u",
        ACCOUNT,
        "--",
        *a,
        cwd=cwd or BASE / "backend",
        show=show,
        timeout=timeout,
    )


def permissions():
    errors = []

    def access(label, *args):
        examine(errors, label, lambda: as_service("/usr/bin/test", *args, cwd="/"))

    access("Travessia de domain-v1", "-x", ROOT)
    for directory in (
        ROOT.parent,
        ROOT,
        ROOT / "data",
        ROOT / "hooks",
        ROOT / "public",
    ):
        access("Separação de escrita em " + directory.name, "!", "-w", directory)
    for name in backup.DB_NAMES:
        for suffix in ("", "-wal", "-shm", "-journal"):
            path = ROOT / "data" / (name + suffix)
            if os.path.lexists(path):
                for flag in ("-r", "-w"):
                    access("Isolamento de " + path.name + " " + flag, "!", flag, path)
    if errors:
        errors.insert(
            0,
            "Confira a travessia da conta e a separação dos diretórios e bancos originais. O instalador não altera as ACL existentes.",
        )
    findings(errors)


def runtime(*args, show=False):
    return as_service(
        BASE / "python/bin/python",
        "-B",
        "-m",
        "control.installed",
        *args,
        show=show,
        timeout=1200 if show else 145,
    )


def ports_free():
    errors = []
    with contextlib.ExitStack() as stack:
        for port in (19371, 19372, 19373):
            s = stack.enter_context(socket.socket())
            try:
                s.bind(("127.0.0.1", port))
            except OSError:
                errors.append(
                    f"Porta auxiliar {port} indisponível. Nenhum processo será substituído."
                )
    findings(errors)


def stage(folder, base, entries, public, package, hosts, uid, gid, *, allocated=False):
    if not allocated:
        base.mkdir(mode=0o755)
    need(
        not base.is_symlink()
        and base.is_dir()
        and base.stat().st_uid == os.geteuid()
        and not any(base.iterdir())
    )
    # Restringe a leitura da instalação ao operador e ao grupo de serviço.
    os.chown(base, os.geteuid(), gid)
    os.chmod(base, 0o750)
    for name, digest in entries.items():
        if (
            not name.startswith(("backend/", "wheels/", "releases/"))
            and name != "requirements.lock"
        ):
            continue
        b = read(folder / name)
        need(sha(b) == digest)
        write(base / name, b)
    write(base / "operator.pem", public)
    write(base / "approved.zip", package)
    write(base / "notification-hosts.txt", "".join(h + "\n" for h in hosts).encode())
    for name in ("python", "state"):
        p = base / name
        p.mkdir(mode=0o700)
        os.chown(p, uid, gid)


def provision(base, run):
    python = base / "python/bin/python"
    run(sys.executable, "-I", "-m", "venv", "--copies", base / "python", cwd=base)
    run(
        python,
        "-I",
        "-m",
        "pip",
        "--isolated",
        "--disable-pip-version-check",
        "install",
        "--no-index",
        "--no-cache-dir",
        "--only-binary=:all:",
        "--require-hashes",
        "--find-links",
        base / "wheels",
        "-r",
        base / "requirements.lock",
        cwd=base,
    )
    run(python, "-I", "-m", "pip", "check", cwd=base)


def wait_ready():
    for _ in range(60):
        try:
            if system("is-active", UNIT) == "active":
                result = json.loads(runtime("probe"))
                if result.get("ok") and backup._health(19201):
                    return result
        except (Blocked, ValueError):
            pass
        time.sleep(0.5)
    raise Blocked("A saúde local dos serviços não foi confirmada.")


def retire(has_unit, previous=None):
    unique_profile()
    need(not BASE.is_symlink() and BASE.is_dir() and BASE.stat().st_uid == os.geteuid())
    if prepared():
        if previous is None:
            previous = json.loads(read(BASE / "transition.json"))["previous"]
        saved = preserved(previous)
    else:
        need(not os.path.lexists(reserve()))
    if has_unit:
        need(
            read(SERVICE) == unit_text(),
            "Unidade alterada. Reversão automática interrompida.",
        )
        system("disable", "--now", UNIT)
        need(
            system("show", UNIT, "-p", "ActiveState", "--value")
            in ("inactive", "failed")
        )
        SERVICE.unlink()
        system("daemon-reload")
    dst = ROOT / (BASE.name + "-retirado-" + uuid.uuid4().hex)
    os.chmod(BASE, 0o700)
    if prepared():
        rename(BASE, saved, exchange=True)
        rename(saved, dst)
        reserve().rmdir()
    else:
        rename(BASE, dst)
    need(
        backup._health(19201),
        "Confira o serviço original. O controle foi retirado e os dados preservados.",
    )
    return {
        "retired": dst.name,
        "original_health": True,
        "data_preserved": True,
        "preparation_restored": prepared(),
    }


def apply(args, entries, public, package):
    user = account()
    service_absent()
    ports_free()
    preserve = getattr(args, "preserve_prepared", False)
    details = {}
    previous = candidate(user, preserve, details)
    need(
        args.confirm_window
        and args.backup
        and args.owner
        and sys.stdin.isatty()
        and sys.stdout.isatty(),
        "A aplicação requer terminal privado, proprietário, destino externo novo e janela de parada autorizada.",
    )
    need(re.fullmatch(r"[A-Za-z0-9_.@-]{3,64}", args.owner))
    need(all(re.fullmatch(r"[A-Za-z0-9.-]{1,253}", s) for s in args.notify_host))
    need(
        shutil.disk_usage(ROOT).free > 512 * 1024 * 1024,
        "Reserve espaço para o controle e as próximas versões.",
    )
    need(os.path.isfile("/usr/sbin/runuser") and shutil.which("systemctl"))
    # Verifica acesso da conta aos diretórios pais e suporte à instalação antes da parada.
    permissions()
    as_service(
        sys.executable,
        "-I",
        "-B",
        "-c",
        'import venv,ensurepip,ssl,sqlite3,zoneinfo; zoneinfo.ZoneInfo("America/Sao_Paulo")',
        cwd="/",
    )
    generated = args.owner == "superadminwebstream"
    if generated:
        need(
            all(stream.isatty() for stream in (sys.stdin, sys.stdout, sys.stderr))
            and len(
                {
                    os.ttyname(stream.fileno())
                    for stream in (sys.stdin, sys.stdout, sys.stderr)
                }
            )
            == 1,
            "Use entrada, saída e erros no mesmo terminal privado para registrar o primeiro administrador.",
        )
    checked = (
        backup.backup(ROOT, args.backup, precopy=True)
        if args.precopy
        else backup.backup(ROOT, args.backup)
    )
    need(
        checked.get("backup_verified")
        and checked.get("isolated_restore_verified")
        and checked.get("service_active")
    )
    print("Backup verificado • SHA-256 " + checked["manifest_sha256"], flush=True)
    has_unit = False
    service_absent()
    ports_free()
    matching_backup(args.backup, checked, details)
    after = {}
    need(
        candidate(user, preserve, after) == previous and after == details,
        "A preparação mudou durante o backup. Nada foi instalado.",
    )
    permissions()
    allocate(previous)
    try:
        if prepared():
            saved = preserved(previous)
            safe_existing(saved, user.pw_uid, allow_contents=preserve)
            if "prepared_digest" in details:
                need(
                    inventory(saved)[2] == details["prepared_digest"],
                    "Reserva divergente. Retirada necessária.",
                )
        stage(
            SOURCE,
            BASE,
            entries,
            public,
            package,
            args.notify_host,
            user.pw_uid,
            user.pw_gid,
            allocated=True,
        )
        write(
            BASE / "transition.json",
            json.dumps(
                dict(
                    manifest=args.manifest_sha256,
                    backup=checked["manifest_sha256"],
                    previous=previous,
                    preparation=details,
                    account=ACCOUNT,
                )
            ).encode(),
            0o600,
        )
        provision(BASE, as_service)
        runtime("verify")
        runtime(
            "prepare",
            "--owner",
            args.owner,
            *(["--generate-password"] if generated else []),
            show=True,
        )
        write(SERVICE, unit_text())
        has_unit = True
        system("daemon-reload")
        need(
            system("show", UNIT, "-p", "FragmentPath", "--value") == str(SERVICE)
            and not system("show", UNIT, "-p", "DropInPaths", "--value"),
            "Configuração adicional inesperada. Confira a unidade.",
        )
        system("start", UNIT)
        result = wait_ready()
        system("enable", UNIT)
        need(system("is-enabled", UNIT) == "enabled")
        return {
            **result,
            **details,
            "backup": checked["manifest_sha256"],
            "backup_metrics": {
                k: checked[k]
                for k in (
                    "mode",
                    "precopy_seconds",
                    "reused_files",
                    "reused_bytes",
                    "stop_to_health_seconds",
                )
                if k in checked
            },
            "directory": str(BASE),
            "account": ACCOUNT,
            "public_routing": "requires_review",
        }
    except BaseException:
        if BASE.exists():
            print(json.dumps(retire(has_unit, previous)), flush=True)
        raise


def precheck(a):
    # A integridade do instalador, a plataforma, o caminho raiz e a exclusão
    # mútua são pré-condições. Depois delas, execute todos os grupos seguros.
    errors, details = [], {}
    examine(errors, "Unidade auxiliar", service_absent)
    examine(errors, "Portas", ports_free)
    user = examine(errors, "Conta Linux", account)
    if user is not None:
        examine(
            errors, "Preparação", lambda: candidate(user, a.preserve_prepared, details)
        )
        examine(errors, "Permissões", permissions)
        examine(
            errors,
            "Python da conta de serviço",
            lambda: as_service(
                sys.executable,
                "-I",
                "-B",
                "-c",
                'import venv,ensurepip,ssl,sqlite3,zoneinfo; zoneinfo.ZoneInfo("America/Sao_Paulo")',
                cwd="/",
            ),
        )
    else:
        errors.append(
            "Preparação, ACL e Python da conta dependem da confirmação da identidade Linux."
        )

    def local_space():
        need(
            shutil.disk_usage(ROOT).free > 512 * 1024 * 1024,
            "Reserve espaço para o controle e as próximas versões.",
        )

    examine(errors, "Espaço da instalação", local_space)
    state = examine(
        errors, "PocketBase, unidade e árvore", lambda: backup.preflight(ROOT)
    )
    if a.backup:

        def destination():
            dest = backup._destination(a.backup, [ROOT])
            if state is not None:
                need(
                    shutil.disk_usage(dest.parent).free
                    >= state["estimated_free_bytes"],
                    "Espaço insuficiente para cópia e restauração isolada.",
                )

        examine(errors, "Destino de backup", destination)
    pair = None
    if a.action == "apply" or any((a.package, a.operator_key, a.key_sha256)):

        def approval():
            need(
                a.package and a.operator_key and a.key_sha256,
                "Forneça o ZIP reassinado, a pública e seu hash.",
            )
            return approved(SOURCE, a.operator_key, a.key_sha256, a.package)

        pair = examine(errors, "Aprovação da organização", approval)
    findings(errors)
    return dict(
        state,
        profile=a.profile,
        directory=str(BASE),
        account=ACCOUNT,
        precopy_requested=a.precopy,
        operator_package="verified" if pair else "pending",
        public_routing="requires_review",
        **details,
    ), pair


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "action", choices=["verify", "check", "apply", "status", "rollback"]
    )
    parser.add_argument("--manifest-sha256", required=True)
    parser.add_argument("--operator-key", type=Path)
    parser.add_argument("--key-sha256")
    parser.add_argument("--package", type=Path)
    parser.add_argument("--backup", type=Path)
    parser.add_argument("--owner")
    parser.add_argument("--notify-host", action="append", default=[])
    parser.add_argument("--confirm-window", action="store_true")
    parser.add_argument(
        "--profile",
        choices=list(PROFILES),
        default="original",
        help="prepared reaproveita saas-control vazio e gestorcontrol. original usa gestor-control e gestor-controle.",
    )
    parser.add_argument(
        "--precopy",
        action="store_true",
        help="Pré-cópia online e reconciliação durante a parada autorizada.",
    )
    parser.add_argument(
        "--preserve-prepared",
        action="store_true",
        help="Guardar de forma reversível uma preparação inativa e reconhecidamente inicial. Somente com --profile prepared.",
    )
    a = parser.parse_args()
    profile(a.profile)
    need(
        not a.preserve_prepared or (prepared() and a.action in ("check", "apply")),
        "Use --preserve-prepared somente com --profile prepared em check e apply.",
    )
    need(
        not a.precopy or a.action in ("check", "apply"),
        "Pré-cópia apenas em check ou apply.",
    )
    os.umask(0o022)
    entries = verify_tree(SOURCE, a.manifest_sha256)
    if a.action == "verify":
        print(json.dumps({"verified": True, "files": len(entries)}))
        return
    need(
        os.geteuid() == 0
        and sys.version_info[:2] == (3, 12)
        and platform.machine() == "x86_64"
        and platform.libc_ver()[0] == "glibc"
        and tuple(map(int, platform.libc_ver()[1].split(".")[:2])) >= (2, 34),
        "Requer Linux x86_64, glibc 2.34+, Python 3.12 e operador administrativo local.",
    )
    need(ROOT.is_dir() and ROOT.resolve() == ROOT and not SOURCE.is_relative_to(ROOT))
    with contextlib.ExitStack() as stack:
        fd = os.open(ROOT.parent, os.O_RDONLY | os.O_DIRECTORY)
        stack.callback(os.close, fd)
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        if a.action in ("check", "apply"):
            report, pair = precheck(a)
            if a.action == "check":
                print(json.dumps(report))
                return
            need(pair)
            public, package = pair
            result = apply(a, entries, public, package)
        else:
            unique_profile()
            need(
                BASE.is_dir()
                and not BASE.is_symlink()
                and BASE.stat().st_uid == os.geteuid()
            )
            present = os.path.lexists(SERVICE)
            need(
                (present and read(SERVICE) == unit_text())
                or (not present and a.action == "rollback")
            )
            if not present:
                service_absent()
            receipt = json.loads(read(BASE / "transition.json"))
            need(
                receipt["manifest"] == a.manifest_sha256
                and receipt["account"] == ACCOUNT
            )
            if prepared():
                saved = preserved(receipt["previous"])
                expected = receipt.get("preparation", {}).get("prepared_digest")
                if expected:
                    need(
                        inventory(saved)[2] == expected,
                        "Reserva alterada. Confira localmente antes da retirada.",
                    )
            if a.action == "rollback":
                need(
                    a.confirm_window,
                    "Autorize a retirada do controle durante a janela.",
                )
                result = retire(present)
            else:
                result = wait_ready()
        print(json.dumps(result))


if __name__ == "__main__":
    try:
        main()
    except (Blocked, backup.TransitionError) as ex:
        sys.exit(str(ex))
    except (Exception, KeyboardInterrupt):
        sys.exit(
            "Etapa interrompida. Confira o estado privado da transição antes de repetir."
        )
