"""Publicação opcional do build React em uma cópia local previamente autorizada."""

import argparse
import base64
import getpass
import http.client
import json
import os
import re
import secrets
import shutil
import stat
import tempfile
import uuid
from pathlib import Path

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import (
    Ed25519PrivateKey,
    Ed25519PublicKey,
)

from .upgrade import (
    SUITE,
    FULL,
    Updater,
    UpgradeError,
    _digest,
    _file_hash,
    _json,
    _need,
    _space,
    _sync,
    _write,
)

INDEX = "index.html"
LIMIT = 512 * 1024 * 1024


def configure(up):
    # O processo fixa o destino e o arquivo de política fora dos parâmetros HTTP.
    if not hasattr(up, "_publication_config"):
        up._publication_config = tuple(
            os.environ.get(k, "")
            for k in (
                "GESTOR_PUBLIC_DIR",
                "GESTOR_PUBLIC_APPROVAL",
                "GESTOR_PUBLIC_HEALTH_PORT",
                "GESTOR_PUBLIC_HOST",
                "GESTOR_PUBLIC_APPROVAL_KEY_FILE",
            )
        )
        up._approval_fingerprint = None
        if up._publication_config[4]:
            try:
                f = Path(up._publication_config[4])
                _need(
                    f.is_absolute() and f.resolve() == f and _regular(f).st_size <= 4096
                )
                k = serialization.load_pem_public_key(f.read_bytes())
                _need(isinstance(k, Ed25519PublicKey))
                up._approval_fingerprint = _digest(
                    k.public_bytes(
                        serialization.Encoding.Raw, serialization.PublicFormat.Raw
                    )
                )
            except Exception:  # noqa: BLE001 — Falha de leitura ou de criptografia desativa apenas o recurso opcional.
                # A ausência ou divergência de chave desabilita somente a publicação.
                up._approval_fingerprint = None
    return up._publication_config


def _paths(up):
    raw, legacy, port, host, offline = configure(up)
    _need(
        bool(legacy) != bool(offline),
        "Configure exatamente um modo de aprovação de compatibilidade.",
    )
    policy = offline or legacy
    target, approval = Path(raw), Path(policy)
    _need(
        target.is_absolute()
        and target.parts[-2:] == ("domain-v1", "public")
        and target.is_dir()
        and target.resolve() == target
        and not (target.is_relative_to(up.root) or up.root.is_relative_to(target)),
        "Destino isolado domain-v1/public indisponível.",
    )
    _need(
        approval.is_absolute()
        and approval.resolve() == approval
        and not approval.is_relative_to(up.root)
        and not approval.is_relative_to(target),
        "Defina a aprovação local fora das áreas de publicação e atualização.",
    )
    _need(
        (not port and not host)
        or (
            port.isdigit()
            and 1 <= int(port) <= 65535
            and re.fullmatch(r"[a-zA-Z0-9.-]+(?::[0-9]{1,5})?", host)
        ),
        "Sonda local inválida.",
    )
    if offline:
        _verification_key(up, approval)
    return target, approval, up.root / "public-history"


def _regular(p):
    s = p.lstat()
    _need(
        stat.S_ISREG(s.st_mode) and s.st_nlink == 1 and not s.st_mode & 0o7000,
        "A árvore pública contém um arquivo incompatível.",
    )
    return s


def _index(target):
    p = target / INDEX
    _need(
        p.exists() and 0 < _regular(p).st_size <= 12 * 1024 * 1024,
        "Entrada pública ausente ou inválida.",
    )
    return p.read_bytes()


def _walk(target):
    # Propague erros de leitura. Uma pasta inacessível não pode virar uma cópia "completa".
    _need(
        target.resolve() == target and target.is_dir(),
        "Diretório da cópia indisponível.",
    )
    device = target.stat().st_dev
    pending = [target]
    while pending:
        for child in pending.pop().iterdir():
            info = child.lstat()
            _need(
                not stat.S_ISLNK(info.st_mode) and info.st_dev == device,
                "A árvore contém vínculo ou outro sistema de arquivos.",
            )
            if stat.S_ISDIR(info.st_mode):
                pending.append(child)
            yield child


def _inventory(target):
    data = {}
    total = 0
    for p in _walk(target):
        _need(not p.is_symlink(), "A árvore pública contém um vínculo simbólico.")
        if p.is_dir():
            continue
        s = _regular(p)
        total += s.st_size
        _need(
            total <= LIMIT and len(data) < 10000,
            "A cópia pública excede os limites locais.",
        )
        data[p.relative_to(target).as_posix()] = {
            "sha": _file_hash(p),
            "size": s.st_size,
            "mode": stat.S_IMODE(s.st_mode),
            "gid": s.st_gid,
        }
    return data


def _identity(target, active, old):
    s = target.stat()
    return {
        "format": 1,
        "product": SUITE,
        "target": str(target),
        "device": s.st_dev,
        "inode": s.st_ino,
        "package": active,
        "previous_index": old,
        "compatibility_reviewed": True,
    }


def _approved(file, identity):
    try:
        s = file.lstat()
        return bool(
            stat.S_ISREG(s.st_mode)
            and s.st_nlink == 1
            and not s.st_mode & 0o222
            and s.st_size <= 4096
            and file.read_bytes() == _json(identity)
        )
    except OSError:
        return False


# Formato assinado com separação explícita do protocolo de distribuição.
PURPOSE = b"gestor.publicacao.compatibilidade.ed25519.v1\x00"
HASH_FIELDS = (
    "installation",
    "target_sha256",
    "package",
    "previous_index",
    "approval_id",
)


def _mode(up):
    raw, legacy, _, _, offline = configure(up)
    if not raw or bool(legacy) == bool(offline):
        return "disabled"
    return "offline" if offline else "local"


def _verification_key(up, file):
    s = _regular(file)
    _need(
        not s.st_mode & 0o222 and s.st_size <= 4096,
        "A chave pública de aprovação deve ser externa e somente para leitura.",
    )
    key = serialization.load_pem_public_key(file.read_bytes())
    _need(
        isinstance(key, Ed25519PublicKey), "A chave de aprovação precisa ser Ed25519."
    )
    encode = lambda k: k.public_bytes(
        serialization.Encoding.Raw, serialization.PublicFormat.Raw
    )
    _need(
        encode(key) != encode(up.key),
        "A aprovação exige chave distinta da assinatura da distribuição.",
    )
    _need(
        _digest(encode(key)) == up._approval_fingerprint,
        "A chave de aprovação mudou. Confira a configuração local.",
    )
    return key


def _context(base, identity):
    base.mkdir(mode=0o700, exist_ok=True)
    state = _state(base)
    path = base / "installation.id"
    if not path.exists():
        _need(
            state.get("mode") != "offline" and not any(base.glob("approval-*.json")),
            "Identidade da instalação ausente. Reconcilie o histórico privado.",
        )
        _record(base, dict(state, cycle=secrets.token_hex(32)))
        _write(path, secrets.token_hex(32).encode())
        _sync(base)
    _regular(path)
    installation = path.read_text()
    _need(
        re.fullmatch("[a-f0-9]{64}", installation),
        "Identificador da instalação inválido.",
    )
    # A estação recebe apenas a impressão do destino. Caminho, dispositivo e inode ficam no worker.
    binding = {k: identity[k] for k in ("target", "device", "inode")}
    fingerprint = _digest(_json(dict(installation=installation, **binding)))
    return {"installation": installation, "target_sha256": fingerprint}


def _request(base, identity, version):
    context = _context(base, identity)
    unsigned = dict(
        format=1,
        product=SUITE,
        version=version,
        package=identity["package"],
        previous_index=identity["previous_index"],
        **context,
    )
    cycle = _state(base).get("cycle", "")
    _need(
        isinstance(cycle, str) and re.fullmatch(r"[a-f0-9]{64}", cycle),
        "Ciclo da aprovação indisponível. Reconcilie o histórico privado.",
    )
    approval_id = _digest(PURPOSE + _json({"cycle": cycle, "request": unsigned}))
    return dict(unsigned, approval_id=approval_id)


def _validate_request(obj):
    _need(
        isinstance(obj, dict)
        and set(obj) == {"format", "product", "version", *HASH_FIELDS}
        and type(obj["format"]) is int
        and obj["format"] == 1
        and obj["product"] == SUITE
        and isinstance(obj["version"], str)
        and re.fullmatch(r"[0-9]{1,6}(?:\.[0-9]{1,6}){2}", obj["version"])
        and all(
            isinstance(obj[k], str) and re.fullmatch("[a-f0-9]{64}", obj[k])
            for k in HASH_FIELDS
        ),
        "Solicitação de aprovação inválida.",
    )


def _validate_document(up, file, document, expected):
    _need(
        isinstance(document, dict)
        and set(document) == {"request", "signature"}
        and isinstance(document["signature"], str)
        and len(document["signature"]) == 88,
        "Documento de aprovação inválido.",
    )
    _validate_request(document["request"])
    _need(
        _json(document["request"]) == _json(expected),
        "A solicitação não corresponde à versão, ao destino ou à operação atual.",
    )
    try:
        sig = base64.b64decode(document["signature"], validate=True)
        _need(base64.b64encode(sig).decode() == document["signature"])
        _verification_key(up, file).verify(sig, PURPOSE + _json(expected))
    except Exception:  # noqa: BLE001 — Não propagar detalhes do provedor de assinatura à interface.
        raise UpgradeError("A assinatura da aprovação não foi confirmada.") from None


def _signed_path(base, request):
    return base / ("approval-" + request["approval_id"] + ".json")


def _valid(up, file, identity, version):
    if _mode(up) == "local":
        return _approved(file, identity)
    if _mode(up) != "offline":
        return False
    base = up.root / "public-history"
    request = _request(base, identity, version)
    try:
        path = _signed_path(base, request)
        _need(_regular(path).st_size <= 8192)
        _validate_document(up, file, json.loads(path.read_bytes()), request)
        return True
    except Exception:  # noqa: BLE001 — Qualquer falha ao conferir a prova invalida a autorização.
        return False


def sign_request(
    request, private_key, sha256, previous_index, target_sha256, password=None
):
    """Exclusivamente na estação do aprovador. Nenhuma leitura do estado da VPS."""
    _validate_request(request)
    _need(
        request["package"] == sha256
        and request["previous_index"] == previous_index
        and request["target_sha256"] == target_sha256,
        "Os hashes conferidos não coincidem com a solicitação.",
    )
    key = serialization.load_pem_private_key(
        Path(private_key).read_bytes(), password=password
    )
    _need(isinstance(key, Ed25519PrivateKey), "Chave privada Ed25519 necessária.")
    return {
        "request": request,
        "signature": base64.b64encode(key.sign(PURPOSE + _json(request))).decode(),
    }


def import_approval(up, document):
    def apply(c):
        _need(_mode(up) == "offline", "A aprovação assinada não está configurada.")
        info = _describe(up, c)
        request = info["approval_request"]
        _need(request is not None, "Não há solicitação vigente para importar.")
        _t, key, base = _paths(up)
        _validate_document(up, key, document, request)
        data = _json(document)
        _need(len(data) <= 8192, "Documento de aprovação excede o limite.")
        tmp = base / (".approval-" + uuid.uuid4().hex)
        _write(tmp, data)
        os.replace(tmp, _signed_path(base, request))
        _sync(base)
        result = _describe(up, c)
        _need(
            result["approved"],
            "O estado mudou durante a importação. Revise a solicitação.",
        )
        with c:
            up._event(
                c,
                "public_approve",
                info["version"],
                "ok",
                "Aprovação Ed25519 conferida. " + request["approval_id"],
            )
        return result

    return up._run("public_approve", apply)


def _unique(pairs):
    d = dict(pairs)
    _need(len(d) == len(pairs), "Campo JSON repetido.")
    return d


def _state(base):
    if not base.exists():
        return {}
    _need(
        not base.is_symlink() and base.is_dir() and not base.stat().st_mode & 0o077,
        "Histórico privado indisponível.",
    )
    f = base / "state.json"
    if not f.exists():
        return {}
    _regular(f)
    return json.loads(f.read_bytes())


def _record(base, s):
    tmp = base / (".state-" + uuid.uuid4().hex)
    _write(tmp, _json(s))
    os.replace(tmp, base / "state.json")
    _sync(base)


def _active(up, c):
    h, _, v, _ = up._ready(c)
    _need(h, "Instale primeiro uma distribuição assinada.")
    manifest, files = up._load(h)
    _need(
        manifest["product"] in (SUITE, FULL),
        "A distribuição ativa não inclui o Gestor.",
    )
    return h, v, {n[7:]: b for n, b in files.items() if n.startswith("gestor/")}


def _additions(files, tree):
    names = []
    for name, data in files.items():
        if name == INDEX:
            continue
        if name in tree:
            _need(
                tree[name]["sha"] == _digest(data),
                "Há um arquivo diferente com o mesmo nome. Publicação bloqueada.",
            )
        else:
            names.append(name)
    return names


def _empty(up):
    return {
        "enabled": bool(configure(up)[0]),
        "approved": False,
        "approval_mode": _mode(up),
        "approval_request": None,
        "can_publish": False,
        "can_rollback": False,
        "pending": False,
        "version": "",
        "sha256": "",
        "public_sha256": "",
        "rollback_sha256": "",
        "files": 0,
        "new_files": 0,
        "size": 0,
        "backup": "",
        "message": "Publicação local desativada.",
    }


def _describe(up, c):
    out = _empty(up)
    if not out["enabled"]:
        return out
    try:
        s = _state(up.root / "public-history")
        out["pending"] = s.get("phase") == "pending"
        t, a, b = _paths(up)
        before = _digest(_index(t))
        h, v, files = _active(up, c)
        after = _digest(files[INDEX])
        pending = s.get("phase") == "pending"
        previous = s.get("before", "")
        match = (
            s.get("package") == h
            and s.get("after") == after
            and s.get("target") == str(t)
        )
        reversible = match and (
            (s.get("phase") == "active" and before == after)
            or (pending and before in (previous, after))
        )
        out.update(
            version=v,
            sha256=h,
            public_sha256=before,
            files=len(files),
            size=sum(map(len, files.values())),
            backup=s.get("backup", ""),
            pending=pending,
            rollback_sha256=previous if reversible else "",
        )
        identity = _identity(t, h, previous if reversible else before)
        approved = _valid(up, a, identity, v)
        if reversible and s.get("mode", "local") != _mode(up):
            approved = False
        if (
            _mode(up) == "offline"
            and not approved
            and reversible
            and s.get("mode") == "offline"
        ):
            out["approval_request"] = _request(b, identity, v)
        out.update(approved=approved, can_rollback=approved and reversible)
        if pending:
            out["message"] = (
                "Publicação interrompida. Recupere o índice anterior antes de continuar."
            )
            return out
        out["new_files"] = len(_additions(files, _inventory(t)))
        if before == after and out["new_files"] == 0:
            out["message"] = (
                "O índice e os arquivos da distribuição ativa já estão no destino."
            )
        elif not approved:
            if _mode(up) == "offline" and before != after:
                out["approval_request"] = _request(b, identity, v)
                out["message"] = (
                    "Confira a solicitação e importe a aprovação assinada fora da VPS."
                )
            else:
                out["message"] = (
                    "Falta aprovação local para este pacote, diretório e índice de origem."
                )
        elif before == after:
            out["message"] = (
                "O índice coincide, mas faltam arquivos. Confira a cópia antes de prosseguir."
            )
        else:
            out.update(
                can_publish=True,
                message="Compatibilidade aprovada localmente. A publicação preserva os arquivos antigos.",
            )
    except UpgradeError as exc:
        out["message"] = str(exc)
    except Exception:  # noqa: BLE001 — Ocultar caminhos e detalhes locais na resposta pública.
        out["message"] = "Não foi possível validar o destino ou a aprovação local."
    return out


def status(up):
    return up._run("public_status", lambda c: _describe(up, c))


def preview(up):
    return status(up)


def _copy(up, c, t, b):
    b.mkdir(mode=0o700, exist_ok=True)
    tree = _inventory(t)
    size = sum(row["size"] for row in tree.values())
    _space(b, size)
    up._backup(c, size)
    name = uuid.uuid4().hex
    with tempfile.TemporaryDirectory(dir=b) as tmp:
        folder = Path(tmp) / "snapshot"
        folder.mkdir(mode=0o700)
        for src in _walk(t):
            dst = folder / "public" / src.relative_to(t)
            _need(not src.is_symlink())
            if src.is_dir():
                dst.mkdir(parents=True, exist_ok=True)
                continue
            _regular(src)
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(src, dst)
            dst.chmod(0o600)
            with dst.open("rb") as f:
                os.fsync(f.fileno())
            _need(
                _file_hash(dst) == tree[src.relative_to(t).as_posix()]["sha"],
                "Cópia pública divergente.",
            )
        _need(_inventory(t) == tree, "O destino mudou durante o backup.")
        raw = _json(tree)
        _write(folder / "manifest.json", raw)
        for d in reversed([folder] + [p for p in folder.rglob("*") if p.is_dir()]):
            _sync(d)
        os.rename(folder, b / name)
        _sync(b)
    return name, _digest(raw), tree


def _previous(b, s):
    name = s["backup"]
    _need(re.fullmatch("[a-f0-9]{32}", name))
    folder = b / name
    _need(not folder.is_symlink())
    raw = (folder / "manifest.json").read_bytes()
    _need(_digest(raw) == s["manifest"], "Manifesto da recuperação divergente.")
    tree = json.loads(raw)
    observed = _inventory(folder / "public")
    _need(
        set(observed) == set(tree)
        and all(observed[n]["sha"] == v["sha"] for n, v in tree.items()),
        "Integridade da cópia pública não confirmada.",
    )
    data = _index(folder / "public")
    _need(_digest(data) == s["before"])
    return data, tree


def _place(dst, data, mode, gid, replace):
    parent = dst.parent
    if not parent.exists():
        parent.mkdir(mode=0o750)
        os.chown(parent, -1, gid)
        _sync(parent.parent)
    _need(parent.resolve() == parent and parent.is_dir())
    fd, tmp = tempfile.mkstemp(prefix=".gestor-", dir=parent)
    try:
        with os.fdopen(fd, "wb") as f:
            if os.fstat(fd).st_gid != gid:
                os.fchown(fd, -1, gid)
            os.fchmod(fd, mode)
            f.write(data)
            f.flush()
            os.fsync(fd)
        if replace:
            os.replace(tmp, dst)
        else:
            os.link(tmp, dst)
        _sync(parent)
    finally:
        Path(tmp).unlink(missing_ok=True)


def _check(up, t, data, files=None):
    _need(_index(t) == data, "Índice publicado divergente.")
    for n, raw in (files or {}).items():
        _regular(t / n)
        _need(_file_hash(t / n) == _digest(raw), "Arquivo publicado divergente.")
    _, _, port, host, _ = configure(up)
    if port:
        for n, raw in (files or {INDEX: data}).items():
            conn = http.client.HTTPConnection("127.0.0.1", int(port), timeout=3)
            try:
                conn.request(
                    "GET",
                    "/" if n == INDEX else "/" + n,
                    headers={
                        "Host": host,
                        "Accept-Encoding": "identity",
                        "Cache-Control": "no-cache",
                    },
                )
                response = conn.getresponse()
                _need(
                    response.status == 200 and response.read(len(raw) + 1) == raw,
                    "Verificação HTTP da interface falhou.",
                )
            finally:
                conn.close()


def _restore(up, t, b, s):
    _need(
        _identity(t, s["package"], s["before"]) == s.get("binding")
        and t.resolve() == t,
        "O diretório mudou. Recuperação interrompida.",
    )
    t2, key, b2 = _paths(up)
    _need(
        t == t2
        and b == b2
        and s.get("mode", "local") == _mode(up)
        and _valid(up, key, s["binding"], s.get("version", "")),
        "Aprovação da recuperação indisponível. Reconcilie a autorização antes de continuar.",
    )
    old, tree = _previous(b, s)
    current = _digest(_index(t))
    _need(
        current in (s["before"], s["after"]),
        "O índice foi alterado externamente. Recuperação interrompida.",
    )
    now = _inventory(t)
    _need(
        all(
            n == INDEX or (n in now and now[n]["sha"] == v["sha"])
            for n, v in tree.items()
        ),
        "Arquivos anteriores mudaram. Confira a cópia antes de recuperar.",
    )
    if current != s["before"]:
        _place(t / INDEX, old, tree[INDEX]["mode"], tree[INDEX]["gid"], True)
    _check(up, t, old)
    _record(b, dict(s, phase="restored", cycle=secrets.token_hex(32)))


def publish(up, expected_sha256):
    def apply(c):
        info = _describe(up, c)
        _need(
            info["can_publish"] and expected_sha256 == info["sha256"],
            "Publicação não autorizada ou prévia desatualizada.",
        )
        t, a, b = _paths(up)
        h, v, files = _active(up, c)
        _space(t, sum(map(len, files.values())))
        name, manifest, tree = _copy(up, c, t, b)
        before = tree[INDEX]["sha"]
        identity = _identity(t, h, before)
        _need(
            before == info["public_sha256"] and _valid(up, a, identity, v),
            "A aprovação mudou durante a preparação.",
        )
        new = _additions(files, tree)
        state = {
            "phase": "pending",
            "target": str(t),
            "package": h,
            "before": before,
            "after": _digest(files[INDEX]),
            "backup": name,
            "manifest": manifest,
            "binding": identity,
            "mode": _mode(up),
            "version": v,
            "cycle": _state(b).get("cycle", secrets.token_hex(32)),
        }
        _record(b, state)
        try:
            old = tree[INDEX]
            for n in new:
                _place(t / n, files[n], old["mode"] & 0o666, old["gid"], False)
            now = _inventory(t)
            _need(
                _valid(up, a, identity, v)
                and _identity(t, h, before) == identity
                and all(now.get(n) == v for n, v in tree.items()),
                "O destino mudou durante a publicação.",
            )
            _place(t / INDEX, files[INDEX], old["mode"], old["gid"], True)
            _check(up, t, files[INDEX], files)
            _record(b, dict(state, phase="active"))
        except Exception:  # noqa: BLE001 — Toda falha após a marcação exige tentativa de recuperação.
            try:
                _restore(up, t, b, state)
            except Exception:  # noqa: BLE001 — Manter a pendência e informar recuperação inconclusiva.
                raise UpgradeError(
                    "Não foi possível confirmar a reversão. Verifique o destino e recupere o índice anterior."
                ) from None
            raise UpgradeError(
                "Publicação interrompida. Índice anterior confirmado."
            ) from None
        with c:
            up._event(
                c,
                "public_publish",
                v,
                "ok",
                "Índice e arquivos conferidos. "
                + (
                    "HTTP local confirmado. "
                    if configure(up)[2]
                    else "Sem sonda HTTP. "
                )
                + name,
            )
        return _describe(up, c)

    return up._run("public_publish", apply)


def rollback(up, expected_sha256):
    def apply(c):
        info = _describe(up, c)
        _need(
            info["can_rollback"] and expected_sha256 == info["rollback_sha256"],
            "Reversão indisponível ou prévia desatualizada.",
        )
        t, a, b = _paths(up)
        s = _state(b)
        _previous(b, s)
        name, _, _ = _copy(up, c, t, b)
        _need(
            _valid(up, a, _identity(t, info["sha256"], s["before"]), info["version"]),
            "A aprovação local mudou.",
        )
        s = dict(s, phase="pending", rollback_backup=name)
        _record(b, s)
        _restore(up, t, b, s)
        with c:
            up._event(
                c,
                "public_rollback",
                info["version"],
                "ok",
                "Índice anterior recuperado. Cópia anterior à reversão " + name,
            )
        return _describe(up, c)

    return up._run("public_rollback", apply)


def approve(up, sha256):
    def check(c):
        _need(_mode(up) == "local", "Use a assinatura offline para este modo.")
        t, a, b = _paths(up)
        h, v, files = _active(up, c)
        _need(sha256 == h, "Hash da distribuição divergente.")
        _need(_state(b).get("phase") != "pending", "Resolva a recuperação pendente.")
        old = _digest(_index(t))
        _additions(files, _inventory(t))
        _need(
            not a.exists() and not a.is_symlink(),
            "Preserve a aprovação anterior e escolha um arquivo novo.",
        )
        _write(a, _json(_identity(t, h, old)), 0o440)
        _sync(a.parent)
        return {"version": v, "sha256": h, "previous_index": old}

    return up._run("public_approval", check)


def fingerprint(up):
    def read(c):
        _need(_mode(up) == "offline", "Modo de assinatura offline não configurado.")
        t, _key, b = _paths(up)
        return dict(
            **_context(b, _identity(t, "", "")), previous_index=_digest(_index(t))
        )

    return up._run("public_fingerprint", read)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    subs = p.add_subparsers(dest="action", required=True)
    for name in ("approve", "fingerprint", "sign"):
        q = subs.add_parser(name)
        q.add_argument("--key", required=True)
        if name != "sign":
            q.add_argument("--root", required=True)
        if name != "fingerprint":
            q.add_argument("--sha256", required=True)
            q.add_argument(
                "--confirm-compatibility", action="store_true", required=True
            )
        if name == "sign":
            q.add_argument("--request", type=Path, required=True)
            q.add_argument("--previous-index", required=True)
            q.add_argument("--target-sha256", required=True)
            q.add_argument("--out", type=Path, required=True)
            q.add_argument("--encrypted-key", action="store_true")
    args = p.parse_args()
    try:
        if args.action == "sign":
            _need(
                _regular(args.request).st_size <= 8192, "Solicitação excede o limite."
            )
            request = json.loads(args.request.read_bytes(), object_pairs_hook=_unique)
            password = (
                getpass.getpass("Senha da chave local: ").encode()
                if args.encrypted_key
                else None
            )
            document = sign_request(
                request,
                args.key,
                args.sha256,
                args.previous_index,
                args.target_sha256,
                password,
            )
            _write(args.out, _json(document))
            result = {
                "approval_id": request["approval_id"],
                "version": request["version"],
                "signed": True,
            }
        elif args.action == "fingerprint":
            result = fingerprint(Updater(args.root, args.key))
        else:
            result = approve(Updater(args.root, args.key), args.sha256)
        print(json.dumps(result, indent=2))
    except UpgradeError as exc:
        p.exit(2, str(exc) + "\n")
    except Exception:  # noqa: BLE001 — Não imprimir caminhos privados nem erros internos de chaves na CLI.
        p.exit(
            2,
            "Aprovação não concluída. Confira a solicitação, as chaves e as permissões locais.\n",
        )


if __name__ == "__main__":
    main()
