"""Verifica uma distribuição web ou completa e aplica a assinatura própria na estação do operador."""

import argparse
import getpass
import json
import os
import re
import stat
import tempfile
import warnings
from pathlib import Path

from cryptography.hazmat.primitives import serialization as pem
from cryptography.hazmat.primitives.asymmetric.ed25519 import (
    Ed25519PrivateKey,
    Ed25519PublicKey,
)

from . import upgrade as up


def _read(path, limit, *, private=False):
    # Abra uma única vez. Toda conferência utiliza o mesmo descritor.
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    with os.fdopen(fd, "rb") as f:
        info = os.fstat(fd)
        up._need(
            stat.S_ISREG(info.st_mode) and 0 < info.st_size <= limit,
            "Arquivo de entrada indisponível ou fora dos limites.",
        )
        if private:
            up._need(
                info.st_uid == os.getuid()
                and not info.st_mode & 0o077
                and info.st_nlink == 1,
                "A chave privada deve pertencer ao operador, sem outros vínculos ou acesso de terceiros.",
            )
        data = f.read(limit + 1)
        up._need(len(data) == info.st_size, "Arquivo de entrada alterado.")
        return data


def _public(path):
    raw = _read(path, 16384).strip()
    up._need(
        raw.startswith(b"-----BEGIN PUBLIC KEY-----")
        and raw.endswith(b"-----END PUBLIC KEY-----")
        and raw.count(b"-----BEGIN ") == 1,
        "Era esperada uma única chave pública PEM.",
    )
    key = pem.load_pem_public_key(raw)
    up._need(isinstance(key, Ed25519PublicKey), "Chave pública Ed25519 necessária.")
    return key


def _fingerprint(key):
    return up._digest(
        key.public_bytes(pem.Encoding.DER, pem.PublicFormat.SubjectPublicKeyInfo)
    )


def _password():
    # Sem alternativa que possa ecoar a senha em um terminal indisponível.
    with warnings.catch_warnings():
        warnings.simplefilter("error", getpass.GetPassWarning)
        return getpass.getpass("Senha da chave de distribuição do operador: ").encode()


def _save(destination, data, operator, manifest, files):
    # O nome final só aparece após sincronizar e conferir os bytes gravados.
    # link() exige destino novo, inclusive em execuções concorrentes.
    fd, scratch = tempfile.mkstemp(prefix=".gestor-assinatura-", dir=destination.parent)
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        written = _read(scratch, up.MAX_ARCHIVE)
        up._need(written == data, "A cópia gravada divergiu da assinatura local.")
        checked, contents = up._verify(written, operator)
        up._need(
            up._json(checked) == up._json(manifest) and contents == files,
            "O manifesto ou o conteúdo divergiu da origem.",
        )
        os.link(scratch, destination)
    finally:
        os.unlink(scratch)
    up._sync(destination.parent)


def _private(path, encrypted_key=False, prompt=None):
    secret = _read(path, 16384, private=True).strip()
    kind = b"ENCRYPTED PRIVATE KEY" if encrypted_key else b"PRIVATE KEY"
    up._need(
        secret.startswith(b"-----BEGIN " + kind + b"-----")
        and secret.endswith(b"-----END " + kind + b"-----")
        and secret.count(b"-----BEGIN ") == 1,
        "Confira o PEM PKCS#8 e a opção de chave cifrada.",
    )
    password = (prompt or _password)() if encrypted_key else None
    signer = pem.load_pem_private_key(secret, password=password)
    up._need(isinstance(signer, Ed25519PrivateKey), "Chave privada Ed25519 necessária.")
    return signer


def _passphrase(label):
    with warnings.catch_warnings():
        warnings.simplefilter("error", getpass.GetPassWarning)
        return getpass.getpass(label + ": ")


def create_key(directory, prompt=None):
    """Criação opcional em pasta privada nova. A privada é cifrada antes da escrita."""
    target = Path(directory)
    up._need(
        target.parent.is_dir() and not os.path.lexists(target),
        "Escolha uma pasta nova.",
    )
    ask = prompt or _passphrase
    password = ask("Nova senha da chave de distribuição (mínimo de 12 caracteres)")
    up._need(
        isinstance(password, str) and len(password) >= 12, "Senha ausente ou curta."
    )
    up._need(password == ask("Repita a nova senha"), "As senhas não coincidem.")
    key = Ed25519PrivateKey.generate()
    private = key.private_bytes(
        pem.Encoding.PEM,
        pem.PrivateFormat.PKCS8,
        pem.BestAvailableEncryption(password.encode()),
    )
    public = key.public_key().public_bytes(
        pem.Encoding.PEM, pem.PublicFormat.SubjectPublicKeyInfo
    )
    target.mkdir(mode=0o700)
    priv, pub = target / "release-private.pem", target / "release-public.pem"
    up._write(priv, private)
    up._write(pub, public)
    up._sync(target)
    up._sync(target.parent)
    check = _private(priv, True, lambda: password.encode())
    up._need(_fingerprint(check.public_key()) == _fingerprint(_public(pub)))
    return {
        "operator_key_spki_sha256": _fingerprint(key.public_key()),
        "private_file": priv.name,
        "public_file": pub.name,
    }


def resign(
    package,
    source_key,
    sha256,
    private_key,
    operator_key,
    out,
    *,
    encrypted_key=False,
    allow_backend=False,
    confirm=None,
    prompt=None,
):
    """A chave de origem, o hash e a pública já fixada vêm do registro do operador."""
    destination = Path(out)
    up._need(
        destination.parent.is_dir() and not os.path.lexists(destination),
        "Escolha um arquivo de saída novo em diretório existente.",
    )
    original = _read(package, up.MAX_ARCHIVE)
    up._need(
        isinstance(sha256, str)
        and re.fullmatch(r"[a-fA-F0-9]{64}", sha256)
        and up._digest(original) == sha256.lower(),
        "SHA-256 de origem divergente ou ausente.",
    )
    source = _public(source_key)
    manifest, files = up._verify(original, source)
    kind = (manifest["product"], manifest["format"])
    full = kind == (up.FULL, 3)
    up._need(
        kind == (up.SUITE, 2) or full,
        "Somente a distribuição web de formato 2 ou completa de formato 3 é aceita.",
    )
    up._need(
        not full or allow_backend is True,
        "A distribuição inclui código Python. Confira o código antes de usar --allow-backend.",
    )
    operator = _public(operator_key)
    up._need(
        _fingerprint(operator) != _fingerprint(source),
        "A chave própria precisa ser distinta da chave de origem.",
    )
    # A verificação canônica garante que estes bytes são os mesmos do manifesto de origem.
    raw = up._json(manifest)
    summary = {
        "version": manifest["version"],
        "minimum": manifest["minimum"],
        "format": manifest["format"],
        "product": manifest["product"],
        "files": len(files),
        "runtime_files": sum(name.startswith("runtime/") for name in files),
        "manifest_sha256": up._digest(raw),
        "source_sha256": up._digest(original),
        "source_key_spki_sha256": _fingerprint(source),
        "operator_key_spki_sha256": _fingerprint(operator),
    }
    if confirm is not None:
        up._need(confirm(summary.copy()) is True, "Assinatura cancelada.")
    # A privada é lida somente após verificar origem e integridade e confirmar a decisão.
    signer = _private(private_key, encrypted_key, prompt)
    up._need(
        _fingerprint(signer.public_key()) == _fingerprint(operator),
        "A chave privada não corresponde à chave pública Ed25519 do operador.",
    )
    result = up._zip(raw, signer.sign(raw), files)
    _save(destination, result, operator, manifest, files)
    return {**summary, "sha256": up._digest(result)}


def _window(root):
    """Interface local. Os caminhos ficam na janela somente enquanto aberta."""
    import tkinter as tk
    from tkinter import filedialog, messagebox, simpledialog, ttk

    root.title("Gestor XUI · Assinatura offline")
    root.minsize(680, 490)
    root.columnconfigure(0, weight=1)
    body = ttk.Frame(root, name="form", padding=20)
    body.grid(sticky="nsew")
    body.columnconfigure(1, weight=1)
    ttk.Label(
        body, text="Assinar uma atualização", font=("TkDefaultFont", 16, "bold")
    ).grid(row=0, columnspan=3, sticky="w")
    ttk.Label(
        body,
        text="Confira a origem por um canal independente. A chave privada permanece nesta estação.",
    ).grid(row=1, columnspan=3, sticky="w", pady=(6, 15))
    values = {}
    encrypted = tk.BooleanVar(root, True)
    digest = tk.StringVar(root)
    notice = tk.StringVar(root)

    def reset(*_):
        digest.set("")
        notice.set("Aguardando conferência do pacote.")
        copy.configure(state="disabled")

    def choose(field):
        if field == "out":
            selected = filedialog.asksaveasfilename(
                parent=root, title="Novo ZIP local", defaultextension=".zip"
            )
        else:
            ext = "*.zip" if field == "package" else "*.pem"
            selected = filedialog.askopenfilename(
                parent=root, filetypes=[(ext, ext), ("Todos", "*")]
            )
        if selected:
            values[field].set(selected)

    fields = [
        ("package", "ZIP recebido"),
        ("sha256", "SHA-256 esperado"),
        ("source_key", "Pública da origem"),
        ("operator_key", "Pública fixada no atualizador"),
        ("private_key", "Privada da organização"),
        ("out", "Novo ZIP para o painel"),
    ]
    for row, (field, label) in enumerate(fields, start=2):
        ttk.Label(body, text=label).grid(row=row, column=0, sticky="w")
        values[field] = tk.StringVar(root)
        ttk.Entry(body, name=field, textvariable=values[field], width=52).grid(
            row=row, column=1, padx=10, pady=4, sticky="ew"
        )
        if field != "sha256":
            ttk.Button(body, text="Escolher…", command=lambda f=field: choose(f)).grid(
                row=row, column=2, sticky="ew"
            )
    ttk.Checkbutton(body, text="Privada protegida por senha", variable=encrypted).grid(
        row=8, column=1, sticky="w", pady=6, padx=10
    )
    ttk.Separator(body).grid(row=10, columnspan=3, sticky="ew", pady=14)

    def password(label):
        value = simpledialog.askstring(
            "Chave privada local", label, show="*", parent=root
        )
        up._need(value is not None, "Operação cancelada.")
        return value

    def confirm(summary):
        scope = (
            "Inclui código Python que poderá ser executado pelo serviço. "
            "Confirme somente após revisar o código e a compatibilidade."
            if summary["format"] == 3
            else "Distribuição das interfaces web."
        )
        return messagebox.askyesno(
            "Autorizar a assinatura desta versão?",
            f"Versão {summary['version']} · Mínima {summary['minimum']} · Formato {summary['format']}\n"
            f"{summary['files']} arquivos, incluindo {summary['runtime_files']} módulos Python.\n\n"
            f"{scope}\n\nSHA-256 do pacote recebido\n{summary['source_sha256']}\n\n"
            f"Impressão da pública de origem\n{summary['source_key_spki_sha256']}\n\n"
            f"Impressão da pública da organização\n{summary['operator_key_spki_sha256']}\n\n"
            "Conferiu as referências e autoriza assinar?",
            parent=root,
            default="no",
            icon="warning",
        )

    def failure(error):
        reset()
        text = (
            str(error)
            if isinstance(error, up.UpgradeError)
            else "Confira os arquivos, a senha e as permissões. Use somente uma saída confirmada."
        )
        messagebox.showerror("Operação não concluída", text, parent=root)

    def sign():
        reset()
        try:
            args = {name: value.get() for name, value in values.items()}
            args["sha256"] = args["sha256"].strip()
            up._need(all(args.values()), "Preencha todos os campos.")
            result = resign(
                **args,
                encrypted_key=encrypted.get(),
                allow_backend=True,
                confirm=confirm,
                prompt=lambda: password("Senha da chave de distribuição").encode(),
            )
            notice.set(
                f"ZIP local {result['version']} conferido. Compare o hash abaixo na prévia do painel."
            )
            digest.set(result["sha256"])
            copy.configure(state="normal")
        except Exception as exc:  # noqa: BLE001 — fronteira da interface, sem detalhes privados.
            failure(exc)

    def generate():
        parent = filedialog.askdirectory(
            parent=root, title="Onde criar a nova pasta de chaves?"
        )
        if not parent:
            return
        name = simpledialog.askstring(
            "Primeira configuração",
            "Nome de uma pasta nova. Se já usa chave própria, preserve-a.",
            parent=root,
        )
        if not name:
            return
        try:
            up._need(
                name == Path(name).name and name not in (".", ".."),
                "Nome de pasta inválido.",
            )
            target = Path(parent) / name
            result = create_key(target, password)
            values["operator_key"].set(str(target / result["public_file"]))
            values["private_key"].set(str(target / result["private_file"]))
            encrypted.set(True)
            messagebox.showinfo(
                "Par de chaves criado",
                "Guarde uma cópia protegida da privada e da senha. Somente release-public.pem pode ser transferida "
                "para configuração inicial do atualizador. Criar o par não altera a confiança do servidor.\n\n"
                + result["operator_key_spki_sha256"],
                parent=root,
            )
        except Exception as exc:  # noqa: BLE001 — fronteira da interface, sem detalhes privados.
            failure(exc)

    def copy_hash():
        if digest.get():
            root.clipboard_clear()
            root.clipboard_append(digest.get())

    ttk.Button(
        body, name="generate", text="Criar par de chaves…", command=generate
    ).grid(row=9, column=0, sticky="w")
    ttk.Button(body, name="sign", text="Verificar e assinar…", command=sign).grid(
        row=9, column=1, columnspan=2, sticky="e"
    )
    ttk.Label(body, textvariable=notice).grid(
        row=11, columnspan=3, sticky="w", pady=(0, 6)
    )
    ttk.Label(body, text="SHA-256 do novo ZIP").grid(row=12, column=0, sticky="w")
    ttk.Entry(body, name="digest", textvariable=digest, state="readonly").grid(
        row=12, column=1, padx=10, sticky="ew"
    )
    copy = ttk.Button(body, name="copy", text="Copiar hash", command=copy_hash)
    copy.grid(row=12, column=2, sticky="ew")
    for value in [*values.values(), encrypted]:
        value.trace_add("write", reset)
    reset()


def desktop():
    try:
        import tkinter as tk
    except ImportError as exc:
        raise up.UpgradeError("A janela requer Python com suporte a Tk.") from exc
    try:
        root = tk.Tk()
    except (tk.TclError, RuntimeError, OSError) as exc:
        raise up.UpgradeError(
            "A janela requer Python com Tk e uma sessão gráfica local."
        ) from exc
    _window(root)
    root.mainloop()


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    modes = cli.add_mutually_exclusive_group()
    modes.add_argument(
        "--gui", action="store_true", help="Abrir a janela local de assinatura"
    )
    modes.add_argument(
        "--create-key",
        type=Path,
        metavar="PASTA_NOVA",
        help="Criar par Ed25519 persistente, com privada cifrada",
    )
    cli.add_argument(
        "--allow-backend",
        action="store_true",
        help="Confirmar revisão e autorização dos módulos Python do formato 3",
    )
    cli.add_argument("--package", help="ZIP assinado de origem")
    cli.add_argument("--source-key", help="PEM público Ed25519 da origem")
    cli.add_argument("--sha256", help="SHA-256 esperado do ZIP de origem")
    cli.add_argument("--private-key", help="PEM privado PKCS#8 do operador, local")
    cli.add_argument(
        "--operator-key",
        help="Cópia da chave pública de distribuição fixada no atualizador",
    )
    cli.add_argument(
        "--encrypted-key",
        action="store_true",
        help="Solicitar senha da chave cifrada pelo terminal",
    )
    cli.add_argument("--out", help="Novo ZIP local, sem substituição")
    opts = vars(cli.parse_args())
    gui = opts.pop("gui")
    create = opts.pop("create_key")
    if gui or create:
        if any(opts.values()):
            cli.error("Use o modo gráfico ou a criação de chaves separadamente.")
    elif any(
        not opts[k]
        for k in (
            "package",
            "source_key",
            "sha256",
            "private_key",
            "operator_key",
            "out",
        )
    ):
        cli.error(
            "Informe o pacote, as chaves, o SHA-256 esperado e a saída. Veja --help."
        )
    try:
        if gui:
            return desktop()
        result = create_key(create) if create else resign(**opts)
    except up.UpgradeError as exc:
        cli.exit(2, str(exc) + "\n")
    except Exception:  # noqa: BLE001 — não exibir detalhes da chave, da senha ou dos arquivos locais.
        cli.exit(
            2,
            "Assinatura local não confirmada. Confira os arquivos, o acesso ao terminal, a senha e o destino. Não importe uma saída sem confirmação.\n",
        )
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
