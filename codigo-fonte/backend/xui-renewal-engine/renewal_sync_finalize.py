"""Finalize only an already confirmed and locally applied renewal."""

import sqlite3

from pathlib import Path
from contextlib import closing

from renewal_sync_proof import (
    read_proof,
    JOBS,
    DISPATCH
)

from xui_renewal_jobs import transition

ROOT = Path(__file__).resolve().parent
DATABASE = ROOT.parent / "data/data.db"


def require(condition, code):

    if not condition:
        raise ValueError(code)


def finalize(
    payload,
    database=DATABASE,
    jobs=JOBS,
    dispatch=DISPATCH
):

    require(
        isinstance(payload, dict)
        and set(payload) == {
            "operation",
            "ownerId",
            "clientId",
            "requestId"
        },
        "INVALID_FINALIZATION_FIELDS"
    )

    require(
        payload["operation"] == "finalize_sync",
        "INVALID_FINALIZATION_OPERATION"
    )

    require(
        payload["ownerId"] == "!SEM_AUTORIZACAO_DE_ORIGEM!",
        "ACCESS_DENIED"
    )

    proof = read_proof(
        payload["ownerId"],
        payload["clientId"],
        payload["requestId"],
        jobs,
        dispatch
    )

    with closing(
        sqlite3.connect(
            Path(database).resolve().as_uri()
            + "?mode=ro",
            uri=True,
            timeout=5
        )
    ) as db:

        db.row_factory = sqlite3.Row

        db.execute("PRAGMA query_only=ON")

        client = db.execute("""
            SELECT
                owner,
                panel,
                plan,
                remote_line_id,
                expires_epoch,
                is_trial,
                enabled,
                admin_enabled,
                sync_status
            FROM xui_clients
            WHERE id = ?
        """, (
            proof["clientId"],
        )).fetchone()

        require(
            client is not None,
            "CLIENT_NOT_AVAILABLE"
        )

        require(
            client["owner"] == proof["ownerId"]
            and client["panel"] == proof["panelId"]
            and client["plan"] == proof["planId"]
            and client["remote_line_id"]
                == proof["remoteLineId"]
            and client["expires_epoch"]
                == proof["expiresAt"]
            and client["is_trial"] == 0
            and client["enabled"] == 1
            and client["admin_enabled"] == 1
            and client["sync_status"] == "verified",
            "LOCAL_SYNC_NOT_VERIFIED"
        )

    if not proof["alreadySynchronized"]:

        try:

            transition(
                jobs,
                proof["requestId"],
                "confirmed",
                "synchronized"
            )

        except Exception:

            current = read_proof(
                payload["ownerId"],
                payload["clientId"],
                payload["requestId"],
                jobs,
                dispatch
            )

            require(
                current["alreadySynchronized"] is True,
                "FINALIZATION_NOT_CONFIRMED"
            )

    final = read_proof(
        payload["ownerId"],
        payload["clientId"],
        payload["requestId"],
        jobs,
        dispatch
    )

    require(
        final["alreadySynchronized"] is True,
        "FINALIZATION_NOT_CONFIRMED"
    )

    return {
        "success": True,
        "code": "RENEWAL_FINALIZED",
        "requestId": proof["requestId"],
        "clientId": proof["clientId"],
        "planId": proof["planId"],
        "expiresAt": proof["expiresAt"],
        "synchronized": True,
        "writeEnabled": False,
        "retryAllowed": False
    }


def safe_finalize(payload):

    try:

        return finalize(payload)

    except Exception:

        return {
            "success": False,
            "code": "RENEWAL_FINALIZATION_PENDING",
            "writeEnabled": False,
            "retryAllowed": False
        }
