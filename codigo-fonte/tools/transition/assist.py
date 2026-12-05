"""Preparação local interativa da transição 0.3.2. Não é uma rota HTTP."""

import argparse
import getpass
import io
import json
import re
import resource
import os
from pathlib import Path
import stat
import subprocess
import sys
import tempfile
import warnings
import zipfile

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import install as inst

STORE = Path("/var/backups/gestor-xui")
OWNER = "superadminwebstream"
OPENSSL = "/usr/bin/openssl"
ENCRYPTED_HEADER = b"-----BEGIN " + b"ENCRYPTED PRIVATE KEY" + b"-----"
need = inst.need


def private_dir(p):
    if not os.path.lexists(p):
        p.mkdir(mode=0o700)
    st = p.lstat()
    need(
        p.resolve() == p
        and stat.S_ISDIR(st.st_mode)
        and st.st_uid == os.geteuid()
        and stat.S_IMODE(st.st_mode) == 0o700,
        "Use diretório privado 0700, sem links e do operador.",
    )


def owned_file(p, limit):
    st = p.lstat()
    need(
        stat.S_ISREG(st.st_mode)
        and st.st_nlink == 1
        and st.st_uid == os.geteuid()
        and not st.st_mode & 0o022,
        "Material de aprovação sem proteção ou titularidade esperada.",
    )
    return inst.read(p, limit)


def hidden(prompt):
    with warnings.catch_warnings():
        warnings.simplefilter("error", getpass.GetPassWarning)
        return getpass.getpass(prompt)


def openssl(args, phrase):
    result = subprocess.run(
        [OPENSSL, *args],
        input=phrase + b"\n",
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
        check=False,
        timeout=25,
        cwd="/",
        env=inst.ENV,
    )
    need(
        result.returncode == 0,
        "OpenSSL não confirmou a operação. Confira a frase da chave e a versão local.",
    )
    return result.stdout


def sign(folder, destination, phrase):
    """Cria apenas uma chave cifrada, ou reutiliza a chave local já protegida."""
    private_dir(destination)
    priv = destination / "release-private.pem"
    pub = destination / "release-public.pem"
    approved = destination / "aprovado.zip"
    need(
        16 <= len(phrase) <= 128 and all(32 <= c < 127 for c in phrase),
        "Use de 16 a 128 caracteres ASCII imprimíveis na frase de assinatura.",
    )
    if not os.path.lexists(priv):
        need(
            not os.path.lexists(pub) and not os.path.lexists(approved),
            "Já há material de assinatura. Não será substituído.",
        )
        encrypted = openssl(
            ["genpkey", "-algorithm", "ED25519", "-aes-256-cbc", "-pass", "stdin"],
            phrase,
        )
        need(encrypted.startswith(ENCRYPTED_HEADER))
        inst.write(priv, encrypted, 0o600)
    need(
        owned_file(priv, 8192).startswith(ENCRYPTED_HEADER)
        and stat.S_IMODE(priv.stat().st_mode) == 0o600,
        "A chave local exige cifra e permissão 0600.",
    )
    public = openssl(["pkey", "-in", priv, "-passin", "stdin", "-pubout"], phrase)
    if os.path.lexists(pub):
        need(
            owned_file(pub, 256) == public,
            "A pública local diverge da privada. Nada foi substituído.",
        )
    else:
        inst.write(pub, public, 0o600)
    source = folder / "releases" / inst.PACKAGE
    with (
        zipfile.ZipFile(source) as z,
        tempfile.TemporaryDirectory(dir=destination) as tmp,
    ):
        path = Path(tmp) / "manifest.json"
        inst.write(path, z.read("manifest.json"), 0o600)
        sig = openssl(
            [
                "pkeyutl",
                "-sign",
                "-inkey",
                priv,
                "-passin",
                "stdin",
                "-rawin",
                "-in",
                path,
            ],
            phrase,
        )
        inst.signature(public, path.read_bytes(), sig)
        output = io.BytesIO()
        with zipfile.ZipFile(output, "w", allowZip64=False) as new:
            for item in z.infolist():
                new.writestr(
                    item, sig if item.filename == "manifest.sig" else z.read(item)
                )
        if os.path.lexists(approved):
            need(
                owned_file(approved, 32 * 1024 * 1024) == output.getvalue(),
                "Já existe outro pacote aprovado.",
            )
        else:
            inst.write(approved, output.getvalue(), 0o600)
    inst.approved(folder, pub, inst.sha(public), approved)
    return pub, approved


def approvals(folder, store):
    target = store / "assinatura-032"
    private_dir(target)
    public, package = target / "release-public.pem", target / "aprovado.zip"
    if os.path.lexists(package):
        digest = inst.sha(owned_file(public, 256))
        owned_file(package, 32 * 1024 * 1024)
        inst.approved(folder, public, digest, package)
    else:
        need(
            not os.path.lexists(store / "assinatura-031"),
            "Há uma pasta de aprovação da versão 0.3.1. Preserve a chave anterior. "
            "Se a central já estiver instalada, use o upgrade. Caso a preparação "
            "esteja inativa, autorize o pacote atual com a chave da organização "
            "na estação e deposite a pública e o ZIP na pasta assinatura-032.",
        )
        print(
            "Para usar assinatura externa, encerre e deposite a pública e o ZIP já aprovado conforme o guia."
        )
        print(
            "A opção local cria ou reutiliza a chave de assinatura cifrada em", target
        )
        print(
            "Após a instalação, transfira a privada cifrada ao cofre externo e confira a cópia antes de retirá-la da VPS."
        )
        if (
            input("Digite LOCAL para usar esta opção ou Enter para sair. ").strip()
            != "LOCAL"
        ):
            return None
        phrase = hidden(
            "Frase da assinatura (16 a 128 caracteres ASCII, guarde no cofre) > "
        )
        need(phrase == hidden("Repita a frase > "), "As frases não coincidem.")
        public, package = sign(folder, target, phrase.encode())
        digest = inst.sha(owned_file(public, 256))
    print("SHA-256 da pública que autorizará os próximos upgrades", digest)
    print("SHA-256 do pacote aprovado", inst.sha(owned_file(package, 32 * 1024 * 1024)))
    return [
        "--operator-key",
        str(public),
        "--key-sha256",
        digest,
        "--package",
        str(package),
    ]


def invoke(folder, manifest, action, *extra):
    args = [
        sys.executable,
        "-I",
        "-B",
        str(folder / "tools/transition/install.py"),
        action,
        "--profile",
        "prepared",
        "--manifest-sha256",
        manifest,
        *extra,
    ]
    if action == "check":
        args += ["--backup", str(folder.parent / "antes-032")]
    result = subprocess.run(
        args,
        cwd=folder,
        env=inst.ENV,
        check=False,
        stdout=subprocess.PIPE if action == "check" else None,
        stderr=subprocess.PIPE if action == "check" else None,
    )
    if action == "check" and result.returncode != 0:
        message = result.stderr.decode("utf-8", "replace").strip()
        dest = folder.parent / ("bloqueios-" + os.urandom(6).hex() + ".json")
        inst.write(
            dest,
            json.dumps(
                dict(
                    preflight_ok=False,
                    apply_started_at_check=False,
                    diagnostics=message.splitlines(),
                ),
                ensure_ascii=False,
                indent=2,
            ).encode()
            + b"\n",
            0o600,
        )
        print(message, file=sys.stderr, flush=True)
        print("Lista privada de bloqueios em", dest, file=sys.stderr, flush=True)
    need(
        result.returncode == 0,
        "Etapa "
        + action
        + " não confirmada. Confira a mensagem acima e o estado local antes de repetir.",
    )

    if action == "check":
        data = json.loads(result.stdout)
        print(json.dumps(data, ensure_ascii=False), flush=True)
        version = (
            inst.command("/usr/bin/systemctl", "--version").decode().splitlines()[0]
        )
        need(
            re.fullmatch(r"systemd [0-9]+(?: \([A-Za-z0-9+:.~_ -]+\))?", version),
            "Não foi possível identificar a versão do systemd.",
        )
        receipt = {
            "systemd": version,
            "manifest_sha256": manifest,
            "python": ".".join(map(str, sys.version_info[:3])),
            **{
                key: data[key]
                for key in (
                    "systemctl_fields",
                    "empty_confirmed_by_dbus",
                    "operator_package",
                    "profile",
                )
            },
            **{
                k: data[k]
                for k in (
                    "database_schema",
                    "database_integrity",
                    "prepared_state",
                    "preparation_counts",
                    "locked_dependencies",
                    "admins",
                    "legacy_environment",
                    "legacy_key_reserved",
                )
                if k in data
            },
            "preflight_ok": True,
            "apply_started_at_check": False,
        }
        dest = folder.parent / ("conferencia-" + data["operator_package"] + ".json")
        inst.write(
            dest,
            json.dumps(receipt, ensure_ascii=False, indent=2).encode() + b"\n",
            0o600,
        )
        print(
            "Conferência local", version, "• comprovante privado em", dest, flush=True
        )


def run(folder, manifest, store, check_only=False):
    inst.verify_tree(folder, manifest)
    options = ["--precopy", "--preserve-prepared"]
    invoke(folder, manifest, "check", *options)
    if check_only:
        return
    print("Conferência inicial concluída. Enter encerra sem parar o PocketBase.")
    if (
        input("Para preparar a aplicação após homologação, digite PREPARAR > ").strip()
        != "PREPARAR"
    ):
        return
    auth = approvals(folder, store)
    if auth is None:
        return
    invoke(folder, manifest, "check", *options, *auth)
    backup = folder.parent / "antes-032"
    print("O PocketBase será parado temporariamente para concluir a cópia em", backup)
    print(
        "A preparação anterior ficará reservada. A nova central usará o mesmo caminho e a conta",
        OWNER,
    )
    print(
        "Use terminal sem gravação. Guarde a senha gerada e cadastre o autenticador no próprio aparelho."
    )
    if input("Somente com janela autorizada, digite INSTALAR > ").strip() != "INSTALAR":
        return
    invoke(
        folder,
        manifest,
        "apply",
        *options,
        *auth,
        "--owner",
        OWNER,
        "--backup",
        str(backup),
        "--confirm-window",
    )
    invoke(folder, manifest, "status")
    print("Controle local verificado. Confirme as rotas HTTPS separadamente.")
    print(
        "Mantenha o instalador, o backup e as chaves sob custódia. Pasta da transição",
        folder,
    )
    print("Para consultar novamente, na pasta Transicao, use")
    print(
        "sudo /usr/bin/python3.12 -I -B tools/transition/install.py status --profile prepared --manifest-sha256",
        manifest,
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest-sha256", required=True)
    parser.add_argument("--check-only", action="store_true")
    a = parser.parse_args()
    os.umask(0o077)
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
    need(
        os.geteuid() == 0 and all(os.isatty(fd) for fd in (0, 1, 2)),
        "Use terminal administrativo privado.",
    )
    folder = inst.SOURCE
    need(folder.parent.parent == STORE and folder.resolve() == folder)
    for d in (STORE, folder.parent, folder):
        private_dir(d)
    run(folder, a.manifest_sha256, STORE, a.check_only)


if __name__ == "__main__":
    try:
        main()
    except inst.Blocked as exc:
        sys.exit(str(exc))
    except (Exception, KeyboardInterrupt):
        sys.exit(
            "Assistente interrompido. Confira o estado local e os arquivos protegidos antes de repetir."
        )
