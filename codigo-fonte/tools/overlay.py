"""Reconstrói a árvore de fontes 0.2.1 em área isolada. Sem instalação, rede ou execução do conteúdo."""

import argparse
import hashlib
import io
import json
import os
import re
import stat
import struct
import tempfile
import zipfile
import zlib
from pathlib import Path

from cryptography.exceptions import InvalidSignature, UnsupportedAlgorithm
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import (
    Ed25519PrivateKey,
    Ed25519PublicKey,
)

BASE_HASH = "ea36c085f71b1d991b19ae81ddeb3061653598f40ffbc0021c24af13aac25131"
SUMS = "SHA256SUMS"
MAX_COUNT = 4096
MAX_FILE = 48 * 1024 * 1024
MAX_TOTAL = 192 * 1024 * 1024
MAX_INDEX = 2 * 1024 * 1024
HEX = re.compile("[0-9a-f]{64}")
RESERVED = re.compile(r"(?:con|prn|aux|nul|com[0-9]|lpt[0-9])(?:\..*)?", re.IGNORECASE)
FORBIDDEN = {
    "node_modules",
    "__pycache__",
    "pb_data",
    "pb_backups",
    "backups",
    "logs",
    "sessions",
    "venv",
    "secrets",
}
SUFFIXES = {
    ".js",
    ".py",
    ".tsx",
    ".ts",
    ".csv",
    ".md",
    ".json",
    ".txt",
    ".html",
    ".css",
    ".ico",
    ".svg",
    ".png",
    ".zip",
    ".pdf",
    ".sha256",
    ".mjs",
    ".pem",
    ".webp",
    ".jpg",
    ".jpeg",
    ".woff2",
    ".toml",
    ".yaml",
    ".yml",
    ".xlsx",
    ".cjs",
    ".jsx",
    ".sh",
    ".ini",
    ".lock",
    ".service",
    ".conf",
    ".sql",
    ".map",
    ".xml",
}
PRIVATE = re.compile(rb"-----BEGIN (?:[A-Z0-9]+ )*PRIVATE KEY-----")


class Invalid(Exception):
    pass


def need(ok, reason="Pacote ou árvore incompatível."):
    if not ok:
        raise Invalid(reason)


def sha(data):
    return hashlib.sha256(data).hexdigest()


def canonical(obj):
    return json.dumps(
        obj, ensure_ascii=True, sort_keys=True, separators=(",", ":"), allow_nan=False
    ).encode()


def name(path):
    parts = path.split("/")
    need(0 < len(path) <= 500 and len(parts) <= 32 and path != SUMS)
    for part in parts:
        need(
            re.fullmatch(r"[A-Za-z0-9_+@-][A-Za-z0-9_.+@ -]{0,179}", part)
            and not part.endswith((".", " "))
            and not RESERVED.fullmatch(part)
            and part.lower() not in FORBIDDEN,
            "Caminho fora da distribuição de fontes.",
        )
    suffix = Path(path).suffix.lower()
    need(suffix in SUFFIXES, "Tipo de arquivo fora da distribuição de fontes.")
    if suffix in (".zip", ".pem"):
        need(
            parts[0] == "releases", "Arquivo de distribuição fora da pasta de versões."
        )
    return path


def parse(raw):
    need(
        0 < len(raw) <= MAX_INDEX and raw.endswith(b"\n") and b"\r" not in raw,
        "SHA256SUMS inválido.",
    )
    entries = {}
    seen = {}
    files = {SUMS.casefold()}
    directories = set()
    for line in raw.decode("utf-8").splitlines():
        digest, sep, path = line.partition("  ")
        need(sep and HEX.fullmatch(digest) and name(path) not in entries)
        prefixes = path.split("/")
        for n in range(1, len(prefixes) + 1):
            item = "/".join(prefixes[:n])
            folded = item.casefold()
            need(seen.setdefault(folded, item) == item and folded not in files)
            if n == len(prefixes):
                need(folded not in directories)
                files.add(folded)
            else:
                directories.add(folded)
        entries[path] = digest
        need(len(entries) <= MAX_COUNT)
    return entries


def read(path, limit=MAX_FILE):
    with os.fdopen(
        os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK), "rb"
    ) as f:
        info = os.fstat(f.fileno())
        need(
            stat.S_ISREG(info.st_mode) and info.st_size <= limit,
            "Arquivo irregular ou fora do limite.",
        )
        data = f.read(limit + 1)
        need(len(data) == info.st_size)
        return data


def public(data):
    key = serialization.load_pem_public_key(data)
    need(isinstance(key, Ed25519PublicKey))
    pem = key.public_bytes(
        serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo
    )
    need(data.strip().replace(b"\r\n", b"\n") == pem.strip())
    return key


def checked(path, digest, data):
    need(len(data) <= MAX_FILE and sha(data) == digest, "Hash de arquivo divergente.")
    need(not PRIVATE.search(data), "Conteúdo privado recusado.")
    if path.lower().endswith(".pem"):
        public(data)
    return data


def tree(root, *, old=False):
    need(root.is_dir() and not root.is_symlink(), "Informe uma raiz descompactada.")
    raw = read(root / SUMS, MAX_INDEX)
    if old:
        need(sha(raw) == BASE_HASH, "O manifesto da base diverge da homologação 0.1.1.")
    entries = parse(raw)
    actual = set()
    stack = [root]
    while stack:
        folder = stack.pop()
        for p in folder.iterdir():
            need(not p.is_symlink(), "A árvore contém vínculo simbólico.")
            if p.is_dir():
                stack.append(p)
            else:
                rel = p.relative_to(root).as_posix()
                need(
                    p.is_file() and (rel == SUMS or rel in entries),
                    "Existem arquivos locais fora de SHA256SUMS. Use uma cópia limpa.",
                )
                actual.add(rel)
    need(actual == set(entries) | {SUMS}, "A árvore está incompleta.")
    blobs = {}
    size = 0
    for path, digest in entries.items():
        data = checked(path, digest, read(root / path))
        size += len(data)
        need(size <= MAX_TOTAL, "Distribuição acima do limite.")
        blobs[digest] = data
    return raw, entries, blobs


def manifest(old, new_raw, new_entries, blobs):
    old_raw, old_entries, old_blobs = old
    return {
        "format": 1,
        "product": "gestor-source-overlay",
        "from": "0.1.1",
        "to": "0.2.1",
        "input_sha256sums": sha(old_raw),
        "output_sha256sums": sha(new_raw),
        "input_files": len(old_entries),
        "output_files": len(new_entries),
        "added": sorted(set(new_entries) - set(old_entries)),
        "removed": sorted(set(old_entries) - set(new_entries)),
        "changed": sorted(
            p
            for p in new_entries
            if p in old_entries and new_entries[p] != old_entries[p]
        ),
        "blobs": {
            h: len(blobs[h]) for h in sorted(set(new_entries.values()) - set(old_blobs))
        },
    }


def archive(items):
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", allowZip64=False) as z:
        for path, data in items:
            item = zipfile.ZipInfo(path)
            item.create_system = 3
            item.external_attr = (stat.S_IFREG | 0o400) << 16
            z.writestr(item, data, compress_type=zipfile.ZIP_DEFLATED, compresslevel=9)
    result = out.getvalue()
    need(len(result) <= MAX_TOTAL)
    return result


def verify(old, data, key):
    need(22 <= len(data) <= MAX_TOTAL)
    sig, disk, start, n, count, size, offset, comment = struct.unpack(
        "<4s4H2LH", data[-22:]
    )
    need(
        sig == b"PK\x05\x06"
        and disk == start == comment == 0
        and n == count
        and 3 <= n <= MAX_COUNT + 3
        and size <= 1024 * 1024
        and offset + size == len(data) - 22
    )
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        items = z.infolist()
        need(
            len(items) == n
            and [i.filename for i in items[:3]]
            == ["manifest.json", "manifest.sig", SUMS]
        )
        need(
            items[0].file_size <= MAX_INDEX
            and items[1].file_size == 64
            and items[2].file_size <= MAX_INDEX
        )
        need(sum(i.file_size for i in items) <= MAX_TOTAL + 2 * MAX_INDEX + 64)
        cursor = 0
        for i in items:
            need(
                i.orig_filename == i.filename
                and not i.flag_bits
                and i.compress_type == zipfile.ZIP_DEFLATED
                and stat.S_ISREG(i.external_attr >> 16)
                and i.file_size <= MAX_FILE
                and not i.extra
                and not i.comment
                and i.header_offset == cursor
            )
            # O emissor usa cabeçalhos locais fixos, sem campos extras ou descritores.
            local = struct.unpack_from("<4s5H3L2H", data, cursor)
            need(
                local[0] == b"PK\x03\x04"
                and local[2] == 0
                and local[3] == i.compress_type
                and local[6:9] == (i.CRC, i.compress_size, i.file_size)
                and local[9:] == (len(i.filename.encode("ascii")), 0)
            )
            cursor += 30 + local[9] + i.compress_size
        need(cursor == offset)
        raw = z.read(items[0])
        key.verify(z.read(items[1]), raw)
        m = json.loads(raw)
        need(isinstance(m, dict) and canonical(m) == raw)
        new_raw = z.read(items[2])
        need(
            m.get("input_sha256sums") == sha(old[0])
            and m.get("output_sha256sums") == sha(new_raw)
        )
        entries = parse(new_raw)
        expected = sorted(set(entries.values()) - set(old[2]))
        need([i.filename for i in items[3:]] == ["blobs/" + h for h in expected])
        blobs = dict(old[2])
        for digest, item in zip(expected, items[3:], strict=True):
            content = z.read(item)
            need(sha(content) == digest, "Conteúdo incremental divergente.")
            blobs[digest] = content
        need(raw == canonical(manifest(old, new_raw, entries, blobs)))
        need(sum(len(blobs[h]) for h in entries.values()) <= MAX_TOTAL)
        for path, digest in entries.items():
            checked(path, digest, blobs[digest])
        return m, new_raw, entries, blobs


def outside(path, *roots):
    need(
        not path.is_symlink()
        and not any(path.resolve().is_relative_to(r.resolve()) for r in roots),
        "Use caminhos externos às árvores de entrada.",
    )


def write(path, data):
    with path.open("xb") as f:
        os.fchmod(f.fileno(), 0o600)
        f.write(data)
        f.flush()
        os.fsync(f.fileno())


def report(m):
    return {
        "from": m["from"],
        "to": m["to"],
        "files": m["output_files"],
        "added": len(m["added"]),
        "removed": len(m["removed"]),
        "changed": len(m["changed"]),
        "blobs": len(m["blobs"]),
        "sha256sums": m["output_sha256sums"],
    }


def build(old, new, out, key):
    outside(out, old, new)
    outside(key, old, new)
    outside(new, old)
    outside(old, new)
    need(
        not os.path.lexists(out) and out.parent.is_dir(),
        "O ZIP deve ser novo e a pasta pai deve existir.",
    )
    signing = serialization.load_pem_private_key(read(key, 16384), password=None)
    need(isinstance(signing, Ed25519PrivateKey))
    before = tree(old, old=True)
    after, entries, blobs = tree(new)
    m = manifest(before, after, entries, blobs)
    raw = canonical(m)
    data = archive(
        [("manifest.json", raw), ("manifest.sig", signing.sign(raw)), (SUMS, after)]
        + [("blobs/" + h, blobs[h]) for h in m["blobs"]]
    )
    verify(before, data, signing.public_key())
    with tempfile.TemporaryDirectory(dir=out.parent) as tmp:
        stage = Path(tmp) / "package"
        write(stage, data)
        os.link(stage, out)
    return {**report(m), "package_sha256": sha(data)}


def apply(old, package, public_key, dest):
    outside(dest, old)
    outside(old, dest)
    outside(package, old)
    outside(public_key, old)
    need(
        dest.parent.is_dir()
        and (
            not os.path.lexists(dest)
            or (dest.is_dir() and not dest.is_symlink() and not any(dest.iterdir()))
        ),
        "O destino precisa estar vazio ou ausente, com pasta pai existente.",
    )
    before = tree(old, old=True)
    data = read(package, MAX_TOTAL)
    key = public(read(public_key, 16384))
    m, raw, entries, blobs = verify(before, data, key)
    with tempfile.TemporaryDirectory(dir=dest.parent) as tmp:
        stage = Path(tmp) / "tree"
        stage.mkdir(mode=0o700)
        for path, digest in entries.items():
            p = stage / path
            p.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
            write(p, blobs[digest])
        write(stage / SUMS, raw)
        need(tree(stage)[:2] == (raw, entries), "A conferência final falhou.")
        need(
            not dest.is_symlink()
            and (not dest.exists() or (dest.is_dir() and not any(dest.iterdir())))
        )
        os.rename(stage, dest)
    return {**report(m), "package_sha256": sha(data), "isolated": True}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    actions = parser.add_subparsers(dest="action", required=True)
    b = actions.add_parser("build")
    a = actions.add_parser("apply")
    for flag in ("old", "new", "out", "key"):
        b.add_argument("--" + flag, type=Path, required=True)
    for flag in ("old", "package", "public-key", "dest"):
        a.add_argument("--" + flag, type=Path, required=True)
    args = vars(parser.parse_args())
    operation = args.pop("action")
    try:
        result = (build if operation == "build" else apply)(**args)
    except Invalid as exc:
        parser.exit(2, str(exc) + "\n")
    except (
        OSError,
        ValueError,
        TypeError,
        KeyError,
        OverflowError,
        RuntimeError,
        struct.error,
        zlib.error,
        zipfile.BadZipFile,
        InvalidSignature,
        UnsupportedAlgorithm,
    ):
        parser.exit(
            2,
            "Falha ao verificar assinatura, arquivos ou destino. Nenhum serviço foi acionado.\n",
        )
    print(json.dumps(result, ensure_ascii=False, sort_keys=True))


if __name__ == "__main__":
    main()
