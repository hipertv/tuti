"""Monta ou confere os arquivos de uma versão revisada, sem publicação."""

import argparse
import io
import json
import os
import re
import stat
import sys
import tempfile
import zipfile
from pathlib import Path

from cryptography.exceptions import InvalidSignature

if __package__:
    from . import overlay as ov
    from .transition import make_cat
else:
    import overlay as ov
    from transition import make_cat

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
from control import upgrade
from control.lab import Invalid as OutputError
from control.lab import exclusive_move

IGNORE = {
    "node_modules",
    "__pycache__",
    ".pytest_cache",
    ".ruff_cache",
    ".git",
    ".venv",
    ".mypy_cache",
}
TREES = {"backend", "frontend", "docs", "evidencias", "releases", "tools"}
TOP = {"PROJECT_RULES.md", "README.md"}
REQUIRED = TOP | {
    "frontend/package.json",
    "frontend/package-lock.json",
    "frontend/dist/index.html",
    "frontend/portal/dist/index.html",
    "backend/requirements-control.txt",
    "backend/requirements-tests.txt",
    "backend/control/portal.py",
    "backend/control/web.py",
    "backend/control/upgrade.py",
    "backend/control/lab.py",
    "docs/Instalacao.md",
    "docs/Testes.md",
    "docs/matriz/Matriz-WebStream-Gestor.html",
}


# SHA-256 dos manifestos originais publicados. A versão seguinte deve acrescentar
# o hash da sua base depois de conferi-lo por um canal independente.
BASES = {
    "0.3.3": ("0.3.2", "5dbcb21a5896b256371701a97e86f84f3362c442d7b825084518993d62ffacab"),
    "0.3.2": (
        "0.3.1",
        "40698420a1f289d1fbaa625667ab83b20858357b04d71f3c49d734909c4132d3",
    ),
    "0.2.2": (
        "0.2.1",
        "6f0f6e21cb3f8ab538ab693be932aaafdf4f9bb506671d1b4c495d10ebefa6bd",
    ),
    "0.3.0": (
        "0.2.2",
        "4dd8ae6df45e8b894ca68ebf5fb7d0323265fbc03b6c00432b73956987548925",
    ),
    "0.3.1": (
        "0.3.0",
        "a1a73a8961500eea79b85e068513402693a6fcfa79ddf734cc34fc6cc8279855",
    ),
}


def transition_name(version):
    return f"releases/GESTOR-XUI-TRANSICAO-{version}.zip"


# Fixação independente para cada instalador já revisado. Um instalador nunca
# autoriza upgrades. Os de versões passadas ficam somente no arquivo cumulativo.
TRANSITIONS = {
    "0.3.2": "8a5a9fd6cd13a6e7f269c6ae3ec18d81ecc521a14080994a4e2fa5ffde853150",
    "0.3.0": "44740b4d796442da778f57cde38347800b7296a4d05969d73da685a9630a6009",
    "0.3.1": "6333328f017aa5634bb8f6e1d3971051117e494ae8bcd6785fa77eba3641b66d",
}


def transitions():
    return {transition_name(v): h for v, h in TRANSITIONS.items()}


def verify_cat(files, version, raw):
    expected = make_cat.render_bytes(raw).encode()
    ov.need(
        artifact(files, f"docs/CAT-INSTALAR-{version}.txt") == expected,
        "O comando CAT não coincide com o ZIP autenticado desta versão.",
    )


def check_transition(files, version, *, historical=False):
    name = transition_name(version)
    raw = artifact(files, name)
    ov.need(ov.sha(raw) == TRANSITIONS[version], "Instalador divergente em " + name)
    tag = version.replace(".", "")
    key_name = f"releases/assinatura-{tag}.pem"
    required = {
        key_name,
        f"releases/GESTOR-XUI-UPGRADE-{version}.zip",
        f"releases/historico-{tag}.json",
        f"docs/{tag}-Transicao.md",
        f"docs/{tag if version != '0.3.2' else '031'}-Backup.md",
        "LEIA-ME.md",
        "tools/transition/install.py",
        "tools/transition/verify_local.py",
        "tools/transition_backup.py",
        "requirements.lock",
    }
    if version in {"0.3.1", "0.3.2"}:
        required |= {f"docs/031-{s}.md" for s in ("Identidade", "Licencas", "Dominios")}
        required |= {
            f"docs/{tag}-{s}.md" for s in ("Entrega", "Assinatura", "Instalador")
        }
        if version == "0.3.2":
            required.update({"releases/base-031.sha256","releases/base-022.sha256",
                             "releases/base-transition-031.sha256","tools/transition/preparation.lock",
                             "docs/032-Preparacao.md"})
            if not historical:
                verify_cat(files, version, raw)
                ov.need(artifact(files, f"docs/CAT-CONFERIR-{version}.txt") ==
                        make_cat.render_bytes(raw, check_only=True).encode(),
                        "O CAT de conferência diverge do ZIP da transição.")
        required |= {
            "docs/030-Backend.md",
            "docs/031-Integracoes.md",
            "releases/base-030.sha256",
            "tools/transition/assist.py",
            "docs/030-Rotas.md",
            "backend/requirements-control.txt",
            "unidade/gestor-saas-domain-v1-control.service",
            "unidade/prepared/gestor-saas-domain-v1-control.service",
        }
        if not historical:
            required |= {
                path
                for path in files
                if path.rpartition("/")[0]
                in {"backend/control", "backend/comercial", "backend/compat/022"}
                and path.endswith(".py")
                and not Path(path).name.startswith("test_")
            }
    with zipfile.ZipFile(io.BytesIO(raw)) as z:

        def get(path):
            return z.read("Transicao/" + path)

        names = z.namelist()
        ov.need(len(names) == len(set(names)), "Entrada repetida no instalador.")
        ov.need({"Transicao/SHA256SUMS", "Transicao/SHA256SUMS.sig"} <= set(names))
        manifest = get("SHA256SUMS")
        try:
            public_key(artifact(files, key_name)).verify(
                get("SHA256SUMS.sig"), manifest
            )
        except InvalidSignature:
            raise ov.Invalid("Assinatura do instalador divergente.") from None
        seen = set()
        wheels = []
        for line in manifest.decode().splitlines():
            digest, sep, path = line.partition("  ")
            ov.need(
                sep
                and re.fullmatch(r"[A-Za-z0-9_+@./-]+", path)
                and all(part not in ("", ".", "..") for part in path.split("/"))
                and path not in seen
                and path not in ("SHA256SUMS", "SHA256SUMS.sig")
                and "Transicao/" + path in names
            )
            seen.add(path)
            content = get(path)
            if path.startswith("wheels/") and path.endswith(".whl"):
                wheels.append(digest)
            ov.need(
                ov.sha(content) == digest
                and not ov.PRIVATE.search(content)
                and not content.startswith(b"SQLite format 3\0")
            )
            compare_source = not historical and (
                path.startswith(("backend/", "tools/"))
                or (version != "0.3.0" and path.startswith("docs/"))
            )
            if compare_source or path.startswith("releases/"):
                ov.need(
                    artifact(files, path) == content,
                    "Componente da transição divergente: " + path,
                )
        ov.need(required <= seen, "Instalador sem componentes obrigatórios.")
        if version in {"0.3.1", "0.3.2"}:
            locked = re.findall(
                r"--hash=sha256:([0-9a-f]{64})", get("requirements.lock").decode()
            )
            ov.need(
                wheels and sorted(wheels) == sorted(locked),
                "Dependências offline divergentes.",
            )
        ov.need(z.testzip() is None and len(names) == len(seen) + 2)


def safe(name, b):
    ov.name(name)
    ov.checked(name, ov.sha(b), b)
    ov.need(not b.startswith(b"SQLite format 3\x00"), "Banco de dados recusado.")
    if name in transitions():
        ov.need(
            ov.sha(b) == transitions()[name],
            "Transição diferente do artefato conferido.",
        )
        return
    if name.lower().endswith(".zip"):
        # A assinatura e o formato completo de cada ZIP também são verificados
        # por upgrade._verify em sua revisão, antes de concluir a distribuição.
        with zipfile.ZipFile(io.BytesIO(b)) as z:
            entries = z.infolist()
            ov.need(
                z.namelist()[:2] == ["manifest.json", "manifest.sig"]
                and len(entries) <= upgrade.MAX_FILES + 2
                and sum(e.file_size for e in entries) <= upgrade.MAX_ARCHIVE,
                "Arquivo compactado fora do padrão de upgrade.",
            )
            for e in entries:
                ov.need(e.file_size <= upgrade.MAX_FILE)
                content = z.read(e)
                ov.need(
                    not ov.PRIVATE.search(content), "Chave privada no pacote interno."
                )
                ov.need(
                    not content.startswith(b"SQLite format 3\x00"),
                    "Banco no pacote interno.",
                )


def sources(root):
    got = {}

    def take(f):
        rel = f.relative_to(root).as_posix()
        ov.need(
            not f.is_symlink() and f.is_file() and stat.S_ISREG(f.stat().st_mode),
            "Vínculo ou arquivo especial recusado.",
        )
        data = ov.read(f)
        safe(rel, data)
        got[rel] = data

    for name in TOP:
        take(root / name)
    for top in TREES:
        base = root / top
        ov.need(base.is_dir() and not base.is_symlink())
        for folder, dirs, names in os.walk(
            base, onerror=lambda e: (_ for _ in ()).throw(e)
        ):
            dirs[:] = [d for d in dirs if d not in IGNORE]
            ov.need(
                not any((Path(folder) / d).is_symlink() for d in dirs),
                "Diretório vinculado recusado.",
            )
            for n in names:
                if not n.endswith((".pyc", ".tsbuildinfo")):
                    take(Path(folder) / n)
    ov.need(REQUIRED <= set(got), "Distribuição incompleta.")
    for d in (
        "backend/migrations/",
        "backend/addons/pocketbase/",
        "frontend/src/",
        "frontend/superadmin/",
    ):
        ov.need(any(p.startswith(d) for p in got), "Componente obrigatório ausente.")
    return got


def verify_frontend(files, web):
    expected = {}
    for path, b in files.items():
        for prefix, dest in [
            ("frontend/superadmin/", ""),
            ("frontend/dist/", "gestor/"),
            ("frontend/portal/dist/", "portal/"),
        ]:
            if not path.startswith(prefix):
                continue
            suffix = path[len(prefix) :]
            if (
                not dest
                or suffix.startswith("assets/")
                or suffix in ("index.html", "favicon.ico", "og-image.png", "skip.png")
            ):
                expected[dest + suffix] = b
    ov.need(web == expected, "O pacote diverge dos builds ou do Superadmin.")


def previous_check(files, manifest, removed):
    previous = ov.parse(
        manifest if isinstance(manifest, bytes) else ov.read(manifest, ov.MAX_INDEX)
    )
    for path, digest in previous.items():
        if (
            path.lower().endswith(".pdf")
            or path.startswith("docs/CAT-INSTALAR-")
            or (
                path.startswith("releases/")
                and (
                    path.endswith((".zip", ".pem", ".json"))
                    or path.startswith("releases/base-")
                )
            )
        ):
            ov.need(
                path in files and ov.sha(files[path]) == digest,
                "Uma referência histórica foi removida ou alterada em " + path + ".",
            )
    lost = {
        p
        for p in previous
        if p not in files
        and not p.startswith(("frontend/dist/", "frontend/portal/dist/"))
    }
    ov.need(
        lost == set(removed),
        "Revise as remoções em relação à versão anterior para "
        + ", ".join(sorted(lost.symmetric_difference(set(removed)))),
    )


def archive(files):
    raw = "".join(
        ov.sha(b) + "  " + name + "\n" for name, b in sorted(files.items())
    ).encode()
    ov.parse(raw)
    stream = io.BytesIO()
    with zipfile.ZipFile(stream, "w") as z:
        for name, data in sorted({**files, "SHA256SUMS": raw}.items()):
            item = zipfile.ZipInfo("Gestor-XUI/" + name, (1980, 1, 1, 0, 0, 0))
            item.create_system = 3
            item.external_attr = (stat.S_IFREG | 0o644) << 16
            z.writestr(item, data, compress_type=zipfile.ZIP_DEFLATED, compresslevel=9)
    with zipfile.ZipFile(stream) as z:
        ov.need(
            z.testzip() is None
            and z.read("Gestor-XUI/SHA256SUMS") == raw
            and len(z.infolist()) == len(files) + 1
        )
        for path, digest in ov.parse(z.read("Gestor-XUI/SHA256SUMS")).items():
            ov.need(ov.sha(z.read("Gestor-XUI/" + path)) == digest)
    return stream.getvalue()


def public_key(data):
    try:
        return ov.public(data)
    except (ov.Invalid, ValueError, TypeError, ov.UnsupportedAlgorithm):
        raise ov.Invalid("Chave pública Ed25519 inválida.") from None


def history_keys(data):
    def unique(pairs):
        result = dict(pairs)
        ov.need(len(result) == len(pairs), "Mapa histórico com identificador repetido.")
        return result

    ov.need(len(data) <= 262144, "Mapa histórico excessivo.")
    try:
        entries = json.loads(data.decode("utf-8"), object_pairs_hook=unique)
    except (ValueError, RecursionError):
        raise ov.Invalid("JSON do histórico inválido.") from None
    ov.need(
        type(entries) is dict and 0 < len(entries) <= 512, "Mapa histórico inválido."
    )
    result = {}
    for digest, pem in entries.items():
        ov.need(
            ov.HEX.fullmatch(digest) and type(pem) is str and pem.isascii(),
            "O histórico exige SHA-256 hexadecimal minúsculo e chave pública PEM.",
        )
        result[digest] = public_key(pem.encode("ascii"))
    return result


def verify_history(files, current, history, previous):
    """Somente pacotes anteriores conferidos, sem conceder confiança à chave para outros ZIPs."""
    trusted = history_keys(history)
    versions = set()
    for path, raw in sorted(files.items()):
        if (
            not path.lower().endswith(".zip")
            or path == current
            or path in transitions()
        ):
            continue
        digest = ov.sha(raw)
        ov.need(
            digest in trusted, "Falta uma referência histórica exata para " + path + "."
        )
        meta, _ = upgrade._verify(raw, trusted.pop(digest), historical=True)
        version = upgrade._version(meta["version"])
        ov.need(
            version not in versions and version <= upgrade._version(previous),
            "Versão repetida ou posterior à base no histórico.",
        )
        versions.add(version)
    ov.need(
        not trusted,
        "O mapa inclui um ZIP que não integra o histórico desta distribuição.",
    )
    ov.need(
        versions and max(versions) == upgrade._version(previous),
        "O último pacote histórico precisa corresponder à base da distribuição.",
    )


def verify_package(files, version, raw, public):
    legacy = version == "0.2.2"
    meta, contents = upgrade._verify(raw, public_key(public), historical=legacy)
    product = upgrade.SUITE if legacy else upgrade.FULL
    ov.need(
        meta["version"] == version and meta["product"] == product,
        "Versão ou produto divergente.",
    )
    if version == "0.3.3":
        ov.need(meta["minimum"] == "0.3.2", "Base mínima divergente.")
    if version in {"0.3.1", "0.3.2"}:
        ov.need(
            meta["minimum"] == upgrade.EMPTY,
            "O instalador inicial exige catálogo vazio compatível.",
        )
    runtime = {p: b for p, b in contents.items() if p.startswith("runtime/")}
    expected = {} if legacy else upgrade.runtime_files(ROOT / "backend" / "control")
    ov.need(
        (legacy or bool(expected)) and runtime == expected,
        "O conteúdo de controle assinado diverge dos módulos previstos.",
    )
    for path, data in expected.items():
        name = path.removeprefix("runtime/")
        ov.need(
            re.fullmatch(r"[a-zA-Z0-9_]+[.]py", name)
            and files.get("backend/control/" + name) == data,
            "Um módulo assinado diverge da árvore cumulativa.",
        )
    verify_frontend(files, {p: b for p, b in contents.items() if p not in runtime})


def artifact(files, path):
    ov.need(path in files, "Artefato obrigatório ausente em " + path + ".")
    return files[path]


def assemble(version, key, previous, removed=()):
    upgrade._version(version)
    ov.need(
        version in BASES,
        "Registre a versão anterior e o SHA-256 conferido de seu manifesto em BASES.",
    )
    base, base_hash = BASES[version]
    tag = version.replace(".", "")
    complete = f"GESTOR-XUI-COMPLETO-{version}.zip"
    update = f"GESTOR-XUI-UPGRADE-{version}.zip"
    report = f"RELATORIO-{version}.pdf"
    pem = f"assinatura-{tag}.pem"
    history = f"historico-{tag}.json"
    files = sources(ROOT)
    base_path = "releases/base-" + base.replace(".", "") + ".sha256"
    prior = ov.read(previous, ov.MAX_INDEX)
    ov.need(
        ov.sha(prior) == base_hash and prior == artifact(files, base_path),
        "O manifesto anterior precisa coincidir com a base conferida e sua cópia interna.",
    )
    previous_check(files, prior, removed)
    current = "releases/" + update
    expected_installers = {p for p in ov.parse(prior) if p in transitions()}
    if version in TRANSITIONS:
        expected_installers.add(transition_name(version))
    ov.need(
        set(files).intersection(transitions()) == expected_installers,
        "Falta a transição obrigatória ou há um instalador sem vínculo com a base.",
    )
    historical_zips = {
        path
        for path in ov.parse(prior)
        if path.lower().endswith(".zip") and path not in transitions()
    }
    ov.need(
        {
            path
            for path in files
            if path.lower().endswith(".zip") and path not in transitions()
        }
        == historical_zips | {current},
        "A lista de ZIPs deve conter somente a base histórica conferida e a atualização da versão.",
    )
    raw = artifact(files, current)
    pdf = artifact(files, "docs/" + report)
    ov.need(
        pdf.startswith(b"%PDF-") and pdf.rstrip().endswith(b"%%EOF"),
        "Relatório PDF indisponível.",
    )
    public = artifact(files, "releases/" + pem)
    ov.need(
        public == ov.read(key, 16384), "A pública fornecida diverge da cópia da versão."
    )
    historical = artifact(files, "releases/" + history)
    verify_history(files, current, historical, base)
    verify_package(files, version, raw, public)
    extra = {}
    for release in TRANSITIONS:
        path = transition_name(release)
        if path in expected_installers:
            check_transition(files, release, historical=release != version)
            if release == version:
                extra[Path(path).name] = files[path]
    return {
        **extra,
        complete: archive(files),
        update: raw,
        report: pdf,
        pem: public,
        history: historical,
    }


def check_outputs(folder, outputs):
    ov.need(
        folder.is_dir()
        and not folder.is_symlink()
        and {p.name for p in folder.iterdir()} == set(outputs),
        "A pasta deve conter exatamente os arquivos da versão.",
    )
    for name, data in outputs.items():
        ov.need(
            ov.read(folder / name, len(data)) == data,
            "Arquivo divergente em " + name + ".",
        )


def build(version, key, out, previous, removed=(), *, verify_only=False):
    out = Path(os.path.abspath(out))
    ov.need(
        not out.is_symlink()
        and out.parent.resolve(strict=True) == out.parent
        and not out.is_relative_to(ROOT)
        and (verify_only or not out.exists()),
        "Use uma pasta externa à árvore, nova para montagem, existente para conferência.",
    )
    outputs = assemble(version, key, previous, removed)
    if verify_only:
        check_outputs(out, outputs)
    else:
        with tempfile.TemporaryDirectory(dir=out.parent) as tmp:
            target = Path(tmp) / "entrega"
            target.mkdir()
            for name, data in outputs.items():
                with (target / name).open("xb") as f:
                    f.write(data)
                    f.flush()
                    os.fsync(f.fileno())
            check_outputs(target, outputs)
            exclusive_move(target, out)
        check_outputs(out, outputs)
    for name, data in outputs.items():
        print(ov.sha(data) + "  " + name)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--version", required=True)
    p.add_argument(
        "--key", required=True, type=Path, help="Chave pública Ed25519 já conferida."
    )
    p.add_argument("--out", required=True, type=Path)
    p.add_argument("--previous-manifest", required=True, type=Path)
    p.add_argument("--removed", action="append", default=[])
    p.add_argument(
        "--verify-only",
        action="store_true",
        help="Reconstruir em memória e comparar uma pasta existente sem gravá-la.",
    )
    a = p.parse_args()
    try:
        build(
            a.version,
            a.key,
            a.out,
            a.previous_manifest,
            a.removed,
            verify_only=a.verify_only,
        )
    except (ov.Invalid, upgrade.UpgradeError) as exc:
        p.error(str(exc))
    except (
        OutputError,
        OSError,
        ValueError,
        TypeError,
        zipfile.BadZipFile,
        RuntimeError,
    ):
        p.error(
            "Não foi possível concluir. Confira arquivos, formatos, espaço e permissões."
        )
