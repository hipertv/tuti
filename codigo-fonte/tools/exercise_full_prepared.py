"""Dois ciclos descartáveis com transição assinada e serviços reais em loopback."""

import argparse
import contextlib
import json
import os
import pty
import resource
import secrets
import socket
import sqlite3
import sys
import tempfile
import uuid
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
OWNER = "superadminwebstream"
STEP = "entrada"


def check(condition):
    if not condition:
        raise RuntimeError("Conferência local incompleta.")


class EnableFailure(Exception):
    """Falha determinística depois de iniciar e verificar o serviço."""


@contextlib.contextmanager
def terminal():
    # O instalador exige as três interfaces no mesmo terminal. O diálogo do MFA
    # acontece no segundo PTY privado de verify_local.initialize, sem registro.
    master, slave = pty.openpty()
    try:
        with (
            os.fdopen(os.dup(slave), "r") as reader,
            os.fdopen(os.dup(slave), "w") as writer,
            patch.multiple(sys, stdin=reader, stdout=writer, stderr=writer),
        ):
            yield
    finally:
        os.close(slave)
        os.close(master)


class Service:
    """Adapta só o controle de processo, a identidade do SO e as portas locais."""

    def __init__(self, inst, verify, lab, fail):
        self.t = inst
        self.v = verify
        self.lab = lab
        self.fail = fail
        self.enabled = False
        self.child = None
        self.running = contextlib.ExitStack()
        self.ports = verify.ports()
        self.health = inst.backup._health
        self.python = inst.BASE / "python/bin/python"
        self.credentials = None
        self.probes = 0
        self.started = 0

    def local_health(self, port):
        check(port in (19201, self.lab.port))
        return self.health(self.lab.port)

    def account(self):
        return SimpleNamespace(pw_uid=os.getuid(), pw_gid=os.getgid())

    def absent(self):
        check(not self.t.SERVICE.exists() and self.child is None)

    def free(self):
        with contextlib.ExitStack() as stack:
            for port in self.ports:
                sock = stack.enter_context(socket.socket())
                sock.bind(("127.0.0.1", int(port)))

    def user_command(self, *cmd, cwd=None, show=False, timeout=150):
        global STEP
        if cmd[:4] == (self.python, "-B", "-m", "control.installed"):
            if cmd[4] == "prepare":
                STEP = "primeiro administrador"
                check(show and cmd[5:] == ("--owner", OWNER, "--generate-password"))
                self.credentials = self.v.initialize(
                    self.t, self.t.BASE, self.python, OWNER
                )
                return None
            if cmd[4] == "probe":
                STEP = "sonda real de saúde"
                cmd = (
                    self.python,
                    "-B",
                    "-c",
                    self.v.RUN,
                    "probe",
                    self.t.BASE,
                    *self.ports,
                )
            else:
                check(cmd[4:] == ("verify",))
                STEP = "verificação da carga assinada"
        check(not show)
        result = self.t.command(
            *cmd, cwd=cwd or self.t.BASE / "backend", timeout=timeout
        )
        if "probe" in cmd:
            check(json.loads(result)["ok"])
            self.probes += 1
        return result

    def start(self):
        global STEP
        STEP = "início do serviço local"
        check(self.child is None and self.t.SERVICE.read_bytes() == self.t.unit_text())
        self.child = self.running.enter_context(
            self.v.process(
                [
                    self.python,
                    "-B",
                    "-c",
                    self.v.RUN,
                    "serve",
                    self.t.BASE,
                    *self.ports,
                ],
                self.t,
                self.t.BASE,
            )
        )
        self.started += 1

    def stop(self):
        child = self.child
        self.running.close()
        self.child = None
        if child is not None:
            check(child.returncode == 0)

    def system(self, *args):
        t = self.t
        if args == ("daemon-reload",):
            return ""
        if args[:3] == ("show", t.UNIT, "-p") and args[4:] == ("--value",):
            return {
                "FragmentPath": str(t.SERVICE),
                "DropInPaths": "",
                "ActiveState": "inactive" if self.child is None else "active",
            }[args[3]]
        if args == ("start", t.UNIT):
            self.start()
        elif args == ("is-active", t.UNIT):
            return "active" if self.child and self.child.poll() is None else "inactive"
        elif args == ("enable", t.UNIT):
            check(self.probes >= 1 and self.child.poll() is None)
            if self.fail:
                raise EnableFailure()
            self.enabled = True
        elif args == ("is-enabled", t.UNIT):
            return "enabled" if self.enabled else "disabled"
        elif args == ("disable", "--now", t.UNIT):
            self.stop()
            self.enabled = False
        else:
            raise RuntimeError("Operação de unidade inesperada.")
        return ""

    @contextlib.contextmanager
    def adapted(self):
        # Uma única identidade sem privilégios em árvore efêmera. As verificações
        # de separação entre duas identidades do SO continuam fora deste ensaio.
        with (
            patch.multiple(
                self.t,
                account=self.account,
                permissions=lambda: None,
                no_prepared_service=lambda uid: check(uid == os.getuid()),
                service_absent=self.absent,
                system=self.system,
                as_service=self.user_command,
                ports_free=self.free,
            ),
            patch.multiple(
                self.t.backup, _System=lambda: self.lab, _health=self.local_health
            ),
        ):
            try:
                yield
            finally:
                self.stop()
                self.credentials = None


def validate_retired(path):
    with contextlib.closing(
        sqlite3.connect((path / "state/control.sqlite").as_uri() + "?mode=ro", uri=True)
    ) as db:
        check(db.execute("PRAGMA integrity_check").fetchall() == [("ok",)])
        check(
            db.execute("SELECT name,role,active FROM admins").fetchall()
            == [(OWNER, "owner", 1)]
        )


def cycle(args, modules, entries, tmp, fail):
    global STEP
    prep, t, verify, assist, Lab = modules
    STEP = "preparação descartável"
    lab = Lab(tmp, args.pocketbase)
    t.ROOT = lab.root
    t.SERVICE = tmp / t.UNIT
    t.profile("prepared")
    base = t.BASE
    base.mkdir()
    source = prep.prepare_files(args.archive, base)
    prep.environment(tmp, base, args.transition)
    for directory in (lab.root, base):
        os.setxattr(directory, prep.ACL, prep.access_acl())
    identity = t.identity(base)
    rows, databases, digest = t.inventory(base)
    check(databases == ["state/control.sqlite"])
    prep.sqlite_copy(tmp, base)
    operator = Service(t, verify, lab, fail)
    target = tmp / "backup"
    options = SimpleNamespace(
        action="check",
        profile="prepared",
        package=None,
        operator_key=None,
        key_sha256=None,
        confirm_window=True,
        precopy=True,
        preserve_prepared=True,
        backup=target,
        owner=OWNER,
        notify_host=[],
        manifest_sha256=args.manifest_sha256,
    )
    original_public = (lab.root / "public/index.html").read_bytes()
    original_hook = (lab.root / "hooks/README").read_bytes()
    logins = 0
    injected = False
    try:
        lab.start()
        lab.calls.clear()
        with operator.adapted():
            STEP = "conferência do preparo"
            details, pending = t.precheck(options)
            check(
                details["operator_package"] == "pending"
                and pending is None
                and not lab.calls
            )
            STEP = "aprovação Ed25519 local"
            pub, approved = assist.sign(
                args.transition, tmp / "assinatura", secrets.token_hex(24).encode()
            )
            options.operator_key = pub
            options.package = approved
            options.key_sha256 = t.sha(pub.read_bytes())
            confirmed, pair = t.precheck(options)
            check(
                confirmed == {**details, "operator_package": "verified"}
                and not lab.calls
            )
            public, package = pair
            package_digest = t.sha(package)
            options.action = "apply"
            counts = details["preparation_counts"]
            check(
                details["admins"] == 0
                and details["locked_dependencies"] == 20
                and details["legacy_key_reserved"]
                and details["legacy_environment"]
                and details["prepared_digest"] == digest
                and counts["official"] == 307
                and counts["dependency_files"] == counts["keys"] == 1
                and counts["database_files"] == 3
                and counts["environment"] > 0
            )
            check(t.backup.preflight(lab.root)["service_active"] and not lab.calls)
            STEP = "apply com pré-cópia, reserva, estágio e provisionamento"
            try:
                with terminal():
                    result = t.apply(options, entries, public, package)
            except EnableFailure:
                check(fail)
                injected = True
            check(injected == fail and operator.credentials is not None)
            if not fail:
                check(
                    result["ok"]
                    and result["version"] == "0.3.2"
                    and result["sha256"] == package_digest
                    and result["local_routes"]
                    and operator.enabled
                    and result["account"] == "gestorcontrol"
                )
                check(t.inventory(t.preserved(identity))[2] == digest)
                check(
                    (base / "state/data.key").read_bytes()
                    != (t.preserved(identity) / "state/data.key").read_bytes()
                )
                password, seed, step = operator.credentials
                marker = uuid.uuid4().hex
                STEP = "primeiro login MFA e gravação"
                step = verify.access(
                    operator.ports[-1], OWNER, password, seed, step, marker, True
                )
                logins += 1
                STEP = "reinício de todos os processos do controle"
                operator.stop()
                operator.start()
                status = t.wait_ready()
                check(
                    status["ok"]
                    and status["local_routes"]
                    and status["sha256"] == package_digest
                )
                STEP = "novo login MFA e leitura persistida"
                verify.access(
                    operator.ports[-1], OWNER, password, seed, step, marker, False
                )
                logins += 1
                STEP = "retirada planejada"
                restored = t.retire(True)
                check(restored["preparation_restored"] and restored["original_health"])
            STEP = "integridade após retorno"
            check(
                not t.SERVICE.exists()
                and operator.child is None
                and not operator.enabled
            )
            (retired,) = lab.root.glob("saas-control-retirado-*")
            record = json.loads((retired / "transition.json").read_text())
            check(
                record["previous"] == identity
                and record["manifest"] == args.manifest_sha256
            )
            check(record["preparation"]["prepared_digest"] == digest)
            verify_digest = record["backup"]
            validate_retired(retired)
            check(
                t.identity(base) == identity
                and t.inventory(base)[2] == digest
                and not t.reserve().exists()
            )
            check(
                os.getxattr(base, prep.ACL)
                == os.getxattr(lab.root, prep.ACL)
                == prep.access_acl()
            )
            check((lab.root / "public/index.html").read_bytes() == original_public)
            check((lab.root / "hooks/README").read_bytes() == original_hook)
            check(lab.calls == ["stop", "start"] and operator.health(lab.port))
            prep.sqlite_copy(tmp, base)
            STEP = "conferência e restauração externa do backup"
            t.matching_backup(target, {"manifest_sha256": verify_digest}, details)
            restored = tmp / "restaurada"
            stats = t.backup.restore_copy(target, restored, verify_digest)
            check(stats["backup_verified"] and stats["isolated_restore_verified"])
            copy = restored / "payload/saas-control"
            for name, row in rows.items():
                if row["type"] == "file":
                    f = copy / name
                    check(not f.is_symlink() and t.sha(f.read_bytes()) == row["sha256"])
            prep.sqlite_copy(tmp, copy)
    finally:
        lab.stop()
    return {
        "ok": True,
        "scenario": "failure_on_enable_after_health"
        if fail
        else "restart_and_planned_return",
        "official_materials": source["selected"],
        "prior_rule_unmatched": len(source["prior_rule_unmatched"]),
        "counts": counts,
        "locked_dependencies": details["locked_dependencies"],
        "initial_admins": 0,
        "prechecks_before_stop": ["pending", "verified"],
        "encrypted_operator_approval": True,
        "offline_provision": True,
        "generated_owner": OWNER,
        "hidden_otp_input": True,
        "mfa_logins": logins,
        "service_starts": operator.started,
        "successful_runtime_probes": operator.probes,
        "persisted_after_restart": True if not fail else None,
        "automatic_return_after_injected_failure": injected,
        "planned_return": not fail,
        "new_administrative_database_retained": True,
        "original_directory_identity_tree_and_acl_preserved": True,
        "original_hook_and_public_bytes_preserved": True,
        "original_admin_database_with_wal_shm_verified": True,
        "original_key_preserved": True,
        "backup_restored_and_all_preparation_files_verified": True,
        "pocketbase_databases_verified_in_copy": stats["sqlite_verified"],
        "pocketbase_healthy_after_return": True,
    }


def main():
    global STEP
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("archive", "pocketbase", "transition"):
        parser.add_argument("--" + name, required=True, type=Path)
    parser.add_argument("--manifest-sha256", required=True)
    parser.add_argument("--scratch", type=Path, default=Path.cwd())
    a = parser.parse_args()
    check(os.getuid() != 0 and os.geteuid() != 0 and sys.version_info[:2] == (3, 12))
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
    os.umask(0o077)
    sys.dont_write_bytecode = True
    a.transition = a.transition.resolve(strict=True)
    a.pocketbase = a.pocketbase.resolve(strict=True)
    sys.path.insert(0, str(ROOT / "tools"))
    import exercise_prepared_022 as prep

    STEP = "conferência da árvore assinada"
    prep.checked_source(a.transition, a.manifest_sha256)
    sys.path.insert(0, str(a.transition / "tools/transition"))
    import assist
    import install as t
    import verify_local
    from test_transition_backup import Lab

    check(t.SOURCE == a.transition and assist.inst is t)
    entries = t.verify_tree(a.transition, a.manifest_sha256)
    check(prep.sha(a.pocketbase.read_bytes()) == t.backup.PB_SHA256)
    runs = []
    for fail in (False, True):
        with tempfile.TemporaryDirectory(
            prefix="gestor-integral-", dir=a.scratch.resolve(strict=True)
        ) as d:
            runs.append(
                cycle(a, (prep, t, verify_local, assist, Lab), entries, Path(d), fail)
            )
    print(
        json.dumps(
            {
                "ok": True,
                "transition_manifest_sha256": a.manifest_sha256,
                "source_022_sha256": prep.ORIGINAL,
                "python": sys.version.split()[0],
                "pocketbase": "0.40.6",
                "scope": {
                    "reconstructed_preparation": True,
                    "original_steps_219_221_available": False,
                    "local_process_adapter": True,
                    "temporary_loopback_ports": True,
                    "single_unprivileged_uid": True,
                    "system_manager_tested": False,
                    "production_accessed": False,
                    "public_https_tested": False,
                },
                "runs": runs,
            },
            ensure_ascii=False,
            indent=2,
        )
    )


if __name__ == "__main__":
    try:
        main()
    except (Exception, KeyboardInterrupt) as err:  # noqa: BLE001
        # Nenhuma mensagem que possa conter argumentos privados, saída de comandos
        # ou diálogos do terminal é serializada em erros do ensaio.
        trace = err.__traceback__
        while trace.tb_next:
            trace = trace.tb_next
        print(
            json.dumps(
                {
                    "ok": False,
                    "stage": STEP,
                    "error_type": type(err).__name__,
                    "function": trace.tb_frame.f_code.co_name,
                    "line": trace.tb_lineno,
                }
            ),
            file=sys.stderr,
        )
        raise SystemExit(1) from None
