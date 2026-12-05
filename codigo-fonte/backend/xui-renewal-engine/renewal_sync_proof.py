"""Read confirmed renewal evidence from both persistent journals."""

import sqlite3
import re
import hmac

from pathlib import Path
from contextlib import closing

JOBS = Path(
    "/srv/gestor-isolado/state/gestor-xui-renewal/"
    "renewal-jobs.sqlite3"
)

DISPATCH = Path(
    "/srv/gestor-isolado/state/gestor-xui-dispatch/"
    "renewal.sqlite3"
)


def require(condition, code):

    if not condition:
        raise ValueError(code)


def read_record(path, query, parameters):

    uri = Path(path).resolve().as_uri()

    with closing(
        sqlite3.connect(
            uri + "?mode=ro",
            uri=True,
            timeout=5
        )
    ) as db:

        db.row_factory = sqlite3.Row

        db.execute("PRAGMA query_only=ON")

        record = db.execute(
            query,
            parameters
        ).fetchone()

        return (
            dict(record)
            if record is not None
            else None
        )


def read_proof(
    owner_id,
    client_id,
    request_id,
    jobs=JOBS,
    dispatch=DISPATCH
):

    for value in (owner_id, client_id):

        require(
            isinstance(value, str)
            and re.fullmatch(
                r"[a-z0-9]{15}",
                value
            ) is not None,
            "INVALID_LOCAL_ID"
        )

    require(
        isinstance(request_id, str)
        and re.fullmatch(
            r"[A-Za-z0-9_-]{16,64}",
            request_id
        ) is not None,
        "INVALID_REQUEST_ID"
    )

    job = read_record(

        jobs,

        """
        SELECT *
        FROM renewal_jobs
        WHERE request_id = ?
          AND owner_id = ?
          AND client_id = ?
        """,

        (
            request_id,
            owner_id,
            client_id
        )

    )

    require(
        job is not None,
        "RENEWAL_JOB_NOT_AVAILABLE"
    )

    require(
        job["status"] in (
            "confirmed",
            "synchronized"
        ),
        "RENEWAL_NOT_CONFIRMED"
    )

    remote = read_record(

        dispatch,

        """
        SELECT *
        FROM renewal_dispatches
        WHERE request_id = ?
          AND panel_id = ?
          AND remote_line_id = ?
        """,

        (
            request_id,
            job["panel_id"],
            job["remote_line_id"]
        )

    )

    require(
        remote is not None,
        "REMOTE_PROOF_NOT_AVAILABLE"
    )

    require(
        remote["status"] == "confirmed",
        "REMOTE_RENEWAL_NOT_CONFIRMED"
    )

    require(
        isinstance(
            job["contract_hash"],
            str
        )
        and re.fullmatch(
            r"[a-f0-9]{64}",
            job["contract_hash"]
        ) is not None
        and isinstance(
            remote["contract_hash"],
            str
        )
        and hmac.compare_digest(
            job["contract_hash"],
            remote["contract_hash"]
        ),
        "CONTRACT_PROOF_MISMATCH"
    )

    require(
        type(job["expected_expiry"]) is int
        and type(job["previous_expiry"]) is int
        and job["expected_expiry"]
            > job["previous_expiry"]
        and remote["expected_expiry"]
            == job["expected_expiry"],
        "EXPIRY_PROOF_MISMATCH"
    )

    require(
        type(remote["confirmed_at"]) is int
        and remote["confirmed_at"] > 0,
        "INVALID_CONFIRMATION_TIME"
    )

    return {

        "success": True,

        "code": "RENEWAL_SYNC_PROOF_OK",

        "requestId": request_id,

        "ownerId": owner_id,

        "clientId": client_id,

        "panelId": job["panel_id"],

        "planId": job["plan_id"],

        "remoteLineId":
            job["remote_line_id"],

        "previousExpiry":
            job["previous_expiry"],

        "expiresAt":
            job["expected_expiry"],

        "confirmedAt":
            remote["confirmed_at"],

        "alreadySynchronized":
            job["status"] == "synchronized"

    }

