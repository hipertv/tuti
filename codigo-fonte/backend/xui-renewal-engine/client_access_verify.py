"""Read-only verification of existing client access."""

import sys
import re
import sqlite3

from pathlib import Path
from contextlib import closing

ROOT = Path(
    "/srv/gestor-isolado/domain-v1"
)

sys.path.insert(
    0, str(ROOT / "xui-renewal-engine")
)

sys.path.insert(
    0, str(ROOT / "xui-engine")
)

DATABASE = ROOT / "data/data.db"

ADMIN = "!SEM_AUTORIZACAO_DE_ORIGEM!"

from renewal_client_factory import create_client
from xui_renewal_verify import read_current


def require(condition, code):

    if not condition:
        raise ValueError(code)


def failure(code):

    return {
        "success": False,
        "code": code,
        "remoteVerified": False,
        "writeEnabled": False
    }


def validate_payload(payload):

    require(
        isinstance(payload, dict),
        "INVALID_ACCESS_REQUEST"
    )

    require(
        set(payload) == {
            "operation",
            "ownerId",
            "clientId",
            "endpoint",
            "apiKey",
            "allowHttp",
            "username",
            "password",
            "timezone"
        },
        "INVALID_ACCESS_FIELDS"
    )

    require(
        payload["operation"] == "client_access_verify",
        "INVALID_ACCESS_OPERATION"
    )

    require(
        payload["ownerId"] == ADMIN,
        "ACCESS_DENIED"
    )

    require(
        isinstance(payload["clientId"], str)
        and re.fullmatch(
            r"[a-z0-9]{15}",
            payload["clientId"]
        ),
        "INVALID_CLIENT_ID"
    )

    for field, maximum in (
        ("endpoint", 500),
        ("apiKey", 512),
        ("username", 128),
        ("password", 128),
        ("timezone", 100)
    ):

        value = payload[field]

        require(
            isinstance(value, str)
            and 1 <= len(value) <= maximum,
            "INVALID_ACCESS_PARAMETERS"
        )

    require(
        type(payload["allowHttp"]) is bool,
        "INVALID_TRANSPORT_POLICY"
    )


def load_client(payload, database):

    with closing(sqlite3.connect(
        Path(database).resolve().as_uri() + "?mode=ro",
        uri=True,
        timeout=5
    )) as db:

        db.execute("PRAGMA query_only=ON")

        db.row_factory = sqlite3.Row

        row = db.execute("""
            SELECT
                c.id,
                c.owner,
                c.panel,
                c.remote_line_id,
                c.remote_owner_id,
                c.remote_package_id,
                c.username,
                c.expires_epoch,
                c.connections,
                c.is_trial,
                c.enabled,
                c.admin_enabled,
                c.sync_status,
                c.source,
                cfg.timezone
            FROM xui_clients c
            JOIN xui_panel_configuration cfg
              ON cfg.panel = c.panel
            WHERE c.id = ?
              AND c.owner = ?
        """, (
            payload["clientId"],
            payload["ownerId"]
        )).fetchone()

    require(
        row is not None,
        "CLIENT_NOT_AVAILABLE"
    )

    row = dict(row)

    require(
        row["source"] == "quick_test"
        and row["sync_status"] in (
            "pending", "verified"
        )
        and row["username"] == payload["username"]
        and row["timezone"] == payload["timezone"],
        "ACCESS_BINDING_MISMATCH"
    )

    return row


class ReadOnlyLine:

    def __init__(self, client, remote_id):

        self._client = client
        self._remote_id = int(remote_id)

    def request(self, action, params=None):

        require(
            action == "get_line"
            and params == {
                "id": self._remote_id
            },
            "REMOTE_OPERATION_BLOCKED"
        )

        return self._client.request(
            action, params
        )


def compare_state(local, remote):

    checks = (
        str(remote["remoteLineId"]) ==
            str(local["remote_line_id"]),

        str(remote["ownerId"]) ==
            str(local["remote_owner_id"]),

        str(remote["packageId"]) ==
            str(local["remote_package_id"]),

        remote["username"] ==
            local["username"],

        remote["expiresAt"] ==
            local["expires_epoch"],

        remote["connections"] ==
            local["connections"],

        remote["isTrial"] ==
            bool(local["is_trial"]),

        remote["enabled"] ==
            bool(local["enabled"]),

        remote["adminEnabled"] ==
            bool(local["admin_enabled"])
    )

    require(
        all(checks),
        "CLIENT_DATA_CHANGED"
    )


def execute(
    payload,
    database=DATABASE,
    factory=create_client
):

    validate_payload(payload)

    local = load_client(
        payload, database
    )

    connection = factory(
        payload["endpoint"],
        payload["apiKey"],
        payload["allowHttp"]
    )

    client = ReadOnlyLine(
        connection,
        local["remote_line_id"]
    )

    remote = read_current(
        client,
        local["remote_line_id"],
        payload["username"],
        payload["password"],
        local["remote_owner_id"],
        local["timezone"]
    )

    compare_state(local, remote)

    fresh = load_client(
        payload, database
    )

    require(
        fresh == local,
        "CLIENT_DATA_CHANGED"
    )

    return {
        "success": True,
        "code": "CLIENT_ACCESS_VERIFIED",
        "clientId": local["id"],
        "remoteLineId": str(
            local["remote_line_id"]
        ),
        "expiresAt": remote["expiresAt"],
        "connections": remote["connections"],
        "isTrial": remote["isTrial"],
        "enabled": remote["enabled"],
        "adminEnabled": remote["adminEnabled"],
        "remoteVerified": True,
        "writeEnabled": False
    }


def safe_execute(payload):

    try:

        return execute(payload)

    except Exception as error:

        code = str(error)

        allowed = {
            "ACCESS_DENIED",
            "CLIENT_NOT_AVAILABLE",
            "CLIENT_DATA_CHANGED",
            "ACCESS_BINDING_MISMATCH",
            "REMOTE_CREDENTIAL_MISMATCH",
            "REMOTE_OWNER_MISMATCH",
            "REMOTE_LINE_ID_MISMATCH"
        }

        return failure(
            code if code in allowed
            else "ACCESS_VERIFICATION_UNAVAILABLE"
        )
