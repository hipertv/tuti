import argparse, base64, getpass, os, secrets
from pathlib import Path
from contextlib import closing
import uvicorn
from . import auth, web, worker


def require_terminal():
    # runuser pode herdar os descritores sem ter permissão de reabrir /dev/tty.
    # Nunca recorrer a pipes, arquivos de log ou leitura com eco.
    if not all(os.isatty(fd) for fd in (0, 1, 2)) or not all(
        os.path.samestat(os.fstat(0), os.fstat(fd)) for fd in (1, 2)
    ):
        raise ValueError()


def _display(text):
    data = text.encode("utf-8")
    while data:
        n = os.write(2, data)
        if n <= 0:
            raise OSError()
        data = data[n:]


def enroll(db, key, owner):
    import re
    import resource
    import signal
    import termios

    require_terminal()
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
    if not re.fullmatch(r"[A-Za-z0-9_.@-]{3,64}", owner):
        raise ValueError()
    seed = base64.b32encode(secrets.token_bytes(20)).decode("ascii")
    while True:
        pw = secrets.token_urlsafe(32)
        if all(re.search(group, pw) for group in ("[A-Z]", "[a-z]", "[0-9]", "[-_]")):
            break
    original = termios.tcgetattr(0)
    hidden = original.copy()
    hidden[3] = (hidden[3] | termios.ICANON) & ~(termios.ECHO | termios.ECHONL)

    def interrupt(*_):
        raise KeyboardInterrupt()

    previous = {}
    try:
        for sig in (signal.SIGHUP, signal.SIGTERM, signal.SIGQUIT, signal.SIGTSTP):
            previous[sig] = signal.signal(sig, interrupt)
        termios.tcsetattr(0, termios.TCSAFLUSH, hidden)
        if termios.tcgetattr(0)[3] & (termios.ECHO | termios.ECHONL):
            raise OSError()
        _display(
            "\x1b[?1049h\x1b[2J\x1b[HGestor · primeiro Superadmin\n\n"
            "Guarde a senha agora em um cofre privado. Ela aparece uma vez.\n"
            f"Usuário   {owner}\nSenha     {pw}\n\n"
            "No autenticador, adicione uma conta manual baseada em tempo.\n"
            "Selecione TOTP, SHA-1, 6 dígitos e 30 segundos.\n"
            f"Chave     {seed}\n\n"
            "Guarde a chave em local protegido separado da senha. Não compartilhe esta tela.\n"
        )
        for attempt in range(1, 4):
            _display(f"Código do aplicativo ({attempt}/3, entrada oculta) > ")
            line = os.read(0, 4096)
            if not line or not line.endswith(b"\n"):
                raise EOFError()
            _display("\n")
            db.execute("BEGIN IMMEDIATE")
            try:
                if db.execute("SELECT 1 FROM admins").fetchone():
                    raise ValueError()
                auth.add(
                    db,
                    key,
                    dict(
                        username=owner,
                        role="owner",
                        password=pw,
                        seed=seed,
                        otp=line[:-1].decode("ascii", errors="replace"),
                    ),
                )
                auth.audit(db, owner, "auth.enroll", "ok")
                db.commit()
                return
            except auth.Denied:
                db.rollback()
                _display(
                    "Código inválido. Confira a hora e use o código atual do aplicativo.\n"
                )
            except BaseException:
                db.rollback()
                raise
        raise ValueError()
    finally:
        try:
            _display("\x1b[2J\x1b[H\x1b[?1049l")
        finally:
            try:
                termios.tcsetattr(0, termios.TCSAFLUSH, original)
            finally:
                for sig, handler in previous.items():
                    signal.signal(sig, handler)


def main():
    p = argparse.ArgumentParser(description="Gestor • administração e portal")
    p.add_argument("action", choices=["init", "admin", "worker", "portal"])
    p.add_argument("--db", type=Path, required=True)
    p.add_argument(
        "--key",
        type=Path,
        required=True,
        help="Chave local de dados. No worker, chave pública de assinatura.",
    )
    p.add_argument(
        "--root", type=Path, help="Diretório gerido pelo worker ou dist do portal"
    )
    p.add_argument("--queue", "--socket", dest="socket", type=Path)
    p.add_argument("--origin")
    p.add_argument("--port", type=int, default=19371)
    p.add_argument("--owner")
    p.add_argument(
        "--generate-password",
        action="store_true",
        help="Primeiro cadastro em terminal privado. Exibe a senha uma vez.",
    )
    p.add_argument("--portal-origin")
    p.add_argument("--portal-port", type=int, default=19372)
    a = p.parse_args()
    if os.geteuid() == 0:
        p.error("Use conta sem privilégios.")
    if a.generate_password:
        if a.action != "init" or not a.owner or a.db.exists() or a.key.exists():
            p.error(
                "A geração exige init, proprietário e caminhos novos para banco e chave."
            )
        try:
            require_terminal()
        except (OSError, ValueError):
            p.error(
                "Use um único terminal privado interativo sem redirecionar a entrada ou a saída."
            )
    if a.action == "worker":
        if not a.root or not a.socket:
            p.error("Informe root e queue.")
        os.umask(0o027)
        if not a.origin:
            p.error("A verificação da origem administrativa é obrigatória.")
        web.origin_check(a.origin)
        if a.portal_origin:
            web.origin_check(a.portal_origin)
        return worker.serve(
            a.root,
            a.key,
            a.db,
            a.socket,
            a.origin,
            a.port,
            a.portal_origin,
            a.portal_port,
        )
    os.umask(0o077)
    if a.action == "init" and not a.key.exists():
        if a.db.exists():
            p.error("Banco existente sem chave de dados. Recupere a chave original.")
        with a.key.open("xb") as f:
            f.write(secrets.token_bytes(32))
    key = a.key.read_bytes()
    if len(key) != 32 or a.key.stat().st_mode & 0o007:
        p.error("Chave privada de dados inválida ou legível por terceiros.")
    if a.action == "init":
        from . import portal

        web.setup(a.db)
        with closing(auth.dbopen(a.db)) as db:
            portal.init(db)
            if db.execute("SELECT 1 FROM admins").fetchone():
                if a.generate_password:
                    p.error("Já há uma conta cadastrada.")
                return
            if not a.owner:
                p.error("Informe --owner no primeiro cadastro.")
            if a.generate_password:
                try:
                    enroll(db, key, a.owner)
                except (Exception, KeyboardInterrupt):
                    p.exit(
                        1,
                        "Cadastro interrompido ou não confirmado. Confira o estado da instalação.\n",
                    )
                print(
                    "Conta criada. Use a senha guardada e o próximo código do aplicativo."
                )
                return
            seed = base64.b32encode(secrets.token_bytes(20)).decode()
            print(
                "Registre em seu autenticador local TOTP SHA1, 6 dígitos, 30 segundos. Guarde a chave em cofre privado."
            )
            print(seed)
            pw = getpass.getpass("Senha administrativa: ")
            if pw != getpass.getpass("Repita a senha: "):
                p.error("Senhas diferentes.")
            auth.add(
                db,
                key,
                dict(
                    username=a.owner,
                    role="owner",
                    password=pw,
                    seed=seed,
                    otp=getpass.getpass("Código atual: "),
                ),
            )
            print("Conta criada. Use o próximo código para entrar.")
        return
    if not a.db.is_file() or not a.origin or not a.root:
        p.error("Informe banco inicializado, origin e root.")
    if a.action == "admin":
        if not a.socket:
            p.error("Informe queue.")
        app = web.app_for(a.db, key, a.origin, a.root, a.socket)
    else:
        from . import portal

        app = portal.app_for(a.db, key, a.origin, a.root)
    from .runtime import Host, KEY_ENV

    if os.environ.get(KEY_ENV):
        if a.action == "admin":
            app = Host(
                app,
                a.root,
                os.environ[KEY_ENV],
                "web",
                (a.db, key, a.origin, a.root, a.socket),
            )
        else:
            if a.root.name != "portal" or a.root.parent.name != "current":
                p.error("O portal gerido exige a pasta current/portal da central.")
            app = Host(
                app,
                a.root.parent.parent,
                os.environ[KEY_ENV],
                "portal",
                (a.db, key, a.origin, a.root),
            )
    uvicorn.run(
        app,
        host="127.0.0.1",
        port=a.port,
        access_log=False,
        proxy_headers=False,
        server_header=False,
    )


if __name__ == "__main__":
    main()
