"""Conferência de leitura do perfil ativo. A saída contém somente campos permitidos."""

import datetime
import json
import re
import subprocess
import sys
from pathlib import Path

if __package__:
    from . import transition_backup as backup
else:
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import transition_backup as backup


class ReadUnit(backup._System):
    def __init__(self):
        self.returned = None

    def _run(self, action, *args):
        expected = ("--property=" + ",".join(backup.FIELDS), "--all")
        if action != "show" or args != expected:
            raise backup.TransitionError("Somente leitura.")
        raw = super()._run(action, *args)
        keys = {line.partition("=")[0] for line in raw.splitlines() if "=" in line}
        self.returned = [field for field in backup.FIELDS if field in keys]
        return raw


def _version(command, pattern):
    try:
        proc = subprocess.run(
            command,
            check=True,
            timeout=8,
            stdin=subprocess.DEVNULL,
            capture_output=True,
            env={"LANG": "C", "PATH": "/usr/bin:/bin", "SYSTEMD_COLORS": "0"},
            cwd="/",
        )
        first = proc.stdout.decode("ascii").splitlines()[0]
        match = re.fullmatch(pattern, first)
        return match[1] if match and not proc.stderr else None
    except (IndexError, OSError, ValueError, subprocess.SubprocessError):
        return None


def _versions():
    versions = {"python": ".".join(map(str, sys.version_info[:3]))}
    # Restringir os formatos evita copiar texto do ambiente para a evidência.
    release = (
        r"([0-9]{3}(?:\.[0-9]{1,4})?(?:-[0-9]+(?:ubuntu[0-9.]+|~deb[0-9]+u[0-9]+)?)?)"
    )
    for client in ("systemctl", "busctl"):
        versions[client] = _version(
            ["/usr/bin/" + client, "--version"],
            r"systemd [0-9]{3} \(" + release + r"\)",
        )
    versions["manager"] = _version(
        [
            "/usr/bin/busctl",
            "--system",
            "--no-pager",
            "--auto-start=no",
            "--allow-interactive-authorization=no",
            "--timeout=5",
            "get-property",
            backup.SYSTEMD,
            "/org/freedesktop/systemd1",
            backup.SYSTEMD + ".Manager",
            "Version",
        ],
        's "' + release + '"',
    )
    return versions


def _refusal(exc):
    # Mensagens e valores do sistema não são serializados, mesmo em falha.
    if not isinstance(exc, backup.TransitionError):
        return {"fields": [], "reason": "consulta_indisponivel"}
    text = str(exc)
    fields = [key for key in backup.FIELDS if re.search(r"\b" + key + r"\b", text)]
    reasons = (
        ("uma ou mais ações", "acao_configurada"),
        ("lista tipada", "lista_nao_confirmada"),
        ("sem confirmação por D-Bus", "consulta_dbus_falhou"),
        ("no D-Bus", "identidade_dbus_divergente"),
        ("ausente em systemctl", "campo_ausente"),
        ("não está vazio", "acao_ou_dependencia_configurada"),
        ("repetido ou sem separador", "formato_ambiguo"),
        ("GET local", "saude_local_nao_confirmada"),
        ("divergem da execução", "processo_divergente_ou_sem_permissao"),
        ("binário PocketBase", "binario_nao_confirmado"),
        ("caminhos incompatíveis", "argumentos_ou_caminhos_incompativeis"),
    )
    fallback = "campo_incompativel" if fields else "consulta_ou_perfil_incompativel"
    return {
        "fields": fields,
        "reason": next((v for k, v in reasons if k in text), fallback),
    }


def inspect():
    service = ReadUnit()
    versions = _versions()
    report = {
        "scope": "perfil_ativo_somente_leitura",
        "utc": datetime.datetime.now(datetime.UTC).isoformat(timespec="seconds"),
        "unit": backup.UNIT,
        "versions": versions,
        "unknown_versions": [k for k, v in versions.items() if not v],
        "active_profile_ok": False,
        "installation_authorized": False,
        "blocking": None,
        "blockers": [],
    }
    try:
        backup._active(service.root, service)
        report["active_profile_ok"] = True
    except Exception as exc:  # noqa: BLE001 — jamais serializar a exceção original.
        causes = [exc]
        if isinstance(exc, backup.TransitionError):
            causes = [
                backup.TransitionError(line) for line in str(exc).splitlines()
            ] or causes
        report["blockers"] = [_refusal(cause) for cause in causes]
        report["blocking"] = report["blockers"][0]
    report["returned_fields"] = service.returned
    report["systemctl_fields"] = (
        None if service.returned is None else len(service.returned)
    )
    report["empty_confirmed_by_dbus"] = list(service.confirmed)
    return report


def main():
    if len(sys.argv) != 1:
        raise SystemExit("Execute sem argumentos. A saída JSON vai para o terminal.")
    result = inspect()
    print(json.dumps(result, ensure_ascii=True, indent=2))
    if not result["active_profile_ok"]:
        return 2
    return 3 if result["unknown_versions"] else 0


if __name__ == "__main__":
    sys.exit(main())
