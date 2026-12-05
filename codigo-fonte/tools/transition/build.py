"""Monta a transição offline. A chave da distribuição fica fora de qualquer árvore distribuída."""

import argparse
import hashlib
import re
import stat
import zipfile
from pathlib import Path

import install
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey


def build(root, deps, key, out):
    files = {}
    for area in ["backend/control", "backend/comercial", "backend/compat/022"]:
        for p in (root / area).glob("*.py"):
            if not p.name.startswith("test_"):
                files[area + "/" + p.name] = p.read_bytes()
    for name in [
        "tools/transition/install.py",
        "tools/transition/assist.py",
        "tools/transition/verify_local.py",
        "tools/transition_backup.py",
        "backend/requirements-control.txt",
        "releases/" + install.PACKAGE,
        "releases/" + install.PUB,
        "releases/historico-032.json",
        "releases/base-030.sha256",
        "releases/base-031.sha256",
        "releases/base-022.sha256",
        "releases/base-transition-031.sha256",
        "tools/transition/preparation.lock",
        "docs/032-Preparacao.md",
        "docs/032-Transicao.md",
        "docs/032-Instalador.md",
        "docs/032-Entrega.md",
        "docs/031-Identidade.md",
        "docs/031-Integracoes.md",
        "docs/031-Licencas.md",
        "docs/031-Dominios.md",
        "docs/030-Backend.md",
        "docs/031-Backup.md",
        "docs/030-Rotas.md",
        "docs/032-Assinatura.md",
    ]:
        files[name] = (root / name).read_bytes()
    # A cópia de entrada fica na raiz. Os guias em docs/ conservam os bytes
    # do cumulativo para conferência independente das referências da versão.
    guide = files["docs/032-Transicao.md"]
    digest = install.sha(files["releases/" + install.PACKAGE]).encode()
    for doc in ("docs/032-Transicao.md", "docs/032-Assinatura.md"):
        if b"HASH_UPGRADE_032" in files[doc] or digest not in files[doc]:
            raise ValueError(f"Confirme o SHA-256 do upgrade em {doc}.")
    files["LEIA-ME.md"] = re.sub(
        rb"\[([^\]]+)\]\(([^)]+[.]md)\)",
        lambda m: (
            b"[" + m[1] + b"](docs/" + m[2] + b")"
            if "docs/" + m[2].decode() in files
            else m[1] + b" (" + m[2] + b", no ZIP completo)"
        ),
        guide,
    )
    install.profile("original")
    files["unidade/" + install.UNIT] = install.unit_text()
    try:
        install.profile("prepared")
        files["unidade/prepared/" + install.UNIT] = install.unit_text()
    finally:
        install.profile("original")
    files["requirements.lock"] = (deps / "requirements.lock").read_bytes()
    if files["requirements.lock"] != files["tools/transition/preparation.lock"]:
        raise ValueError("A referência para o preparo precisa coincidir com as dependências offline.")
    hashes = set(
        re.findall(rb"--hash=sha256:([0-9a-f]{64})", files["requirements.lock"])
    )
    for wheel in (deps / "wheels").glob("*.whl"):
        raw = wheel.read_bytes()
        hashes.remove(hashlib.sha256(raw).hexdigest().encode())
        files["wheels/" + wheel.name] = raw
    if hashes or not any(n.startswith("wheels/") for n in files):
        raise ValueError("Dependências incompletas")
    for name, content in files.items():
        if re.search(
            rb"-----BEGIN (?:[A-Z0-9 ]+ )?PRIVATE KEY-----", content
        ) or content.startswith(b"SQLite format 3\0"):
            raise ValueError("Conteúdo privado recusado.")
    private = serialization.load_pem_private_key(key.read_bytes(), password=None)
    if not isinstance(private, Ed25519PrivateKey):
        raise TypeError("A assinatura exige uma chave privada Ed25519.")
    manifest = "".join(
        install.sha(b) + "  " + n + "\n" for n, b in sorted(files.items())
    ).encode()
    sig = private.sign(manifest)
    install.signature(files["releases/" + install.PUB], manifest, sig)
    files.update({"SHA256SUMS": manifest, "SHA256SUMS.sig": sig})
    with zipfile.ZipFile(out, "x", allowZip64=False) as z:
        for n, b in sorted(files.items()):
            info = zipfile.ZipInfo("Transicao/" + n)
            info.create_system = 3
            info.external_attr = (stat.S_IFREG | 0o644) << 16
            z.writestr(info, b, compress_type=zipfile.ZIP_DEFLATED, compresslevel=6)
    with zipfile.ZipFile(out) as z:
        if z.testzip() or any(z.read("Transicao/" + n) != b for n, b in files.items()):
            raise TypeError("A assinatura exige uma chave privada Ed25519.")
    print(install.sha(manifest), "SHA256SUMS")
    print(install.sha(out.read_bytes()), out.name)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    for a in ("deps", "key", "out"):
        p.add_argument("--" + a, type=Path, required=True)
    a = p.parse_args()
    build(install.SOURCE, a.deps, a.key, a.out)
