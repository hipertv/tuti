"""Montagem offline de distribuições web ou completas na estação do operador."""

import argparse
import hashlib
import shutil
import tempfile
from pathlib import Path

from . import resign, upgrade


def build(
    frontend,
    key,
    out,
    *,
    version=None,
    minimum=None,
    notes=None,
    backend=None,
    encrypted_key=False,
    operator_key=None,
):
    frontend, key, out = Path(frontend), Path(key), Path(out)
    backend = Path(backend) if backend is not None else None
    if backend is not None or any(x is not None for x in (version, minimum, notes)):
        upgrade._need(
            all((version, minimum, notes)), "Informe versão, mínimo e notas juntos."
        )
    else:
        # Compatibilidade com o comando de montagem web da entrega 0.2.2.
        version, minimum = "0.2.2", "0.0.0"
        notes = (
            "Estatísticas da carteira e das revendas, vencimentos, preferências de clientes, "
            "prévia de marca e relatórios do Superadmin. Requer a central de formato 2 e "
            "confiança na assinatura. O banco comercial e os serviços permanecem inalterados."
        )
    upgrade._version(version)
    upgrade._version(minimum)
    for area in (frontend, backend):
        if area is not None:
            upgrade._need(
                not key.resolve().is_relative_to(area.resolve()),
                "Mantenha a privada fora das árvores de distribuição.",
            )
    out.mkdir(parents=True, exist_ok=True)
    dest = out / ("GESTOR-XUI-UPGRADE-" + version + ".zip")
    upgrade._need(
        not dest.exists() and not dest.is_symlink(), "Escolha uma saída nova."
    )
    with tempfile.TemporaryDirectory() as tmp:
        src = Path(tmp) / "web"
        shutil.copytree(frontend / "superadmin", src, symlinks=True)
        for name, dist in [
            ("gestor", frontend / "dist"),
            ("portal", frontend / "portal" / "dist"),
        ]:
            target = src / name
            shutil.copytree(dist / "assets", target / "assets", symlinks=True)
            for file in ["index.html", "favicon.ico", "og-image.png", "skip.png"]:
                if (dist / file).is_file():
                    if (dist / file).is_symlink():
                        raise ValueError("Arquivo vinculado fora do build.")
                    shutil.copyfile(dist / file, target / file)
        if any(f.is_symlink() for f in src.rglob("*")):
            raise ValueError("O pacote não aceita links.")
        signer = resign._private(key, encrypted_key)
        public = resign._public(operator_key) if operator_key else signer.public_key()
        upgrade._need(
            resign._fingerprint(public) == resign._fingerprint(signer.public_key()),
            "Chave de distribuição divergente da pública fixada.",
        )
        data = upgrade.pack(
            src, signer, version, minimum, notes, [upgrade.INDEX], backend=backend
        )
        manifest, files = upgrade._verify(data, public)
        expected = (
            (upgrade.FULL, 3) if backend is not None else (upgrade.SUITE, 2)
        )
        upgrade._need((manifest["product"], manifest["format"]) == expected)
        resign._save(dest, data, public, manifest, files)
        print(hashlib.sha256(data).hexdigest(), dest.name)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    for flag in ("frontend", "key", "out"):
        p.add_argument("--" + flag, type=Path, required=True)
    p.add_argument(
        "--backend",
        type=Path,
        help="Diretório backend/control revisado para distribuição completa",
    )
    p.add_argument(
        "--operator-key", type=Path, help="Cópia da pública de distribuição já fixada"
    )
    p.add_argument(
        "--encrypted-key",
        action="store_true",
        help="Solicitar senha da privada cifrada",
    )
    p.add_argument("--version")
    p.add_argument("--minimum")
    p.add_argument("--notes-file", type=Path)
    a = p.parse_args()
    try:
        build(
            a.frontend,
            a.key,
            a.out,
            version=a.version,
            minimum=a.minimum,
            notes=a.notes_file.read_text(encoding="utf-8") if a.notes_file else None,
            backend=a.backend,
            encrypted_key=a.encrypted_key,
            operator_key=a.operator_key,
        )
    except upgrade.UpgradeError as exc:
        p.exit(2, str(exc) + "\n")
    except Exception:  # noqa: BLE001 — não imprimir dados das chaves ou caminhos privados.
        p.exit(
            2,
            "Falha ao montar a distribuição. Confira o build, os módulos, a chave e o destino.\n",
        )


if __name__ == "__main__":
    main()
