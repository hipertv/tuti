# Gerador do ZIP de auditoria — Atualização 0.3.8 do Gestor XUI
# Projeto: github.com/hipertv/tuti (NÃO recriar o projeto)
#
# Executar NA VPS (ou em ambiente com shell) ANTES de rodar INSTALAR-038.sh:
#   python3 GERAR-ZIP-038.py
# Ele:
#   1. Calcula os SHA-256 reais dos 6 arquivos do instalador e preenche o
#      MANIFESTO-SHA256-038.txt (substituindo os placeholders) — item 14:
#      o instalador REJEITA o manifesto com placeholders.
#   2. Empacota os 6 arquivos em um novo ZIP de auditoria
#      (instalador-038-correcoes.zip).
#
# Este ambiente (Skip) não executa shell nem calcula hashes: por isso o
# manifesto versionado mantém os placeholders e o GERAR-ZIP-038.py é quem os
# resolve na VPS — desenho mantido por decisão do dono.

import hashlib
import zipfile
from pathlib import Path

DIR = Path(__file__).resolve().parent

FILES = [
    "INSTALAR-038.sh",
    "ROLLBACK-038.sh",
    "VALIDAR-038.sh",
    "GERAR-ZIP-038.py",
    "README-038.md",
    "MANIFESTO-SHA256-038.txt",
]

MANIFESTO = DIR / "MANIFESTO-SHA256-038.txt"
ZIP_OUT = DIR / "instalador-038-correcoes.zip"


def sha256_of(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def main() -> None:
    missing = [n for n in FILES if not (DIR / n).is_file()]
    if missing:
        raise SystemExit(f"ERRO: arquivos ausentes: {', '.join(missing)}")

    # 1) Preencher o manifesto com os hashes reais (remove PLACEHOLDER)
    hashes = {n: sha256_of(DIR / n) for n in FILES}
    lines = [
        "# MANIFESTO-SHA256-038.txt — hashes dos arquivos do instalador 0.3.8",
        "# Gerado por GERAR-ZIP-038.py na VPS. O instalador RECUSA manifesto com PLACEHOLDER (item 14).",
    ]
    for n in FILES:
        lines.append(f"{hashes[n]}  {n}")
    MANIFESTO.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"OK: manifesto preenchido com hashes reais: {MANIFESTO}")

    # 2) Empacotar o novo ZIP de auditoria (recalculando o hash do manifesto
    #    já preenchido, para que o ZIP leve o manifesto final)
    lines[-1] = f"{sha256_of(MANIFESTO)}  MANIFESTO-SHA256-038.txt"
    MANIFESTO.write_text("\n".join(lines) + "\n", encoding="utf-8")

    with zipfile.ZipFile(ZIP_OUT, "w", zipfile.ZIP_DEFLATED) as zf:
        for n in FILES:
            zf.write(DIR / n, arcname=n)
    print(f"OK: ZIP de auditoria gerado: {ZIP_OUT}")
    for n in FILES:
        print(f"  {hashes[n][:16]}…  {n}")


if __name__ == "__main__":
    main()
