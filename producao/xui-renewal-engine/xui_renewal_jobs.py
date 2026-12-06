"""Persistent renewal operation state machine."""

import sqlite3
import time
import re

from contextlib import contextmanager


def require(condition, code):

    if not condition:
        raise ValueError(code)


@contextmanager
def transaction(path):

    db = sqlite3.connect(
        path,
        timeout=5,
        isolation_level=None
    )

    try:

        db.execute("PRAGMA synchronous=FULL")
        db.execute("BEGIN IMMEDIATE")

        yield db

        db.commit()

    except BaseException:

        db.rollback()
        raise

    finally:

        db.close()


def initialize(path):

    with transaction(path) as db:

        db.execute("""
            CREATE TABLE IF NOT EXISTS renewal_jobs (

                request_id TEXT PRIMARY KEY,

                owner_id TEXT NOT NULL,

                client_id TEXT NOT NULL,

                panel_id TEXT NOT NULL,

                plan_id TEXT NOT NULL,

                remote_line_id TEXT NOT NULL,

                previous_expiry INTEGER NOT NULL,

                expected_expiry INTEGER,

                contract_hash TEXT,

                status TEXT NOT NULL CHECK (
                    status IN (
                        'pending',
                        'preparing',
                        'prepared',
                        'dispatching',
                        'confirmed',
                        'rejected',
                        'uncertain',
                        'synchronized'
                    )
                ),

                created_at INTEGER NOT NULL,

                updated_at INTEGER NOT NULL,

                error_code TEXT

            )
        """)

        db.execute("""
            CREATE UNIQUE INDEX IF NOT EXISTS
                renewal_jobs_active_client

            ON renewal_jobs (
                panel_id,
                remote_line_id
            )

            WHERE status IN (
                'pending',
                'preparing',
                'prepared',
                'dispatching',
                'confirmed',
                'uncertain'
            )
        """)


def create_job(path, data):

    expected = {
        "requestId",
        "ownerId",
        "clientId",
        "panelId",
        "planId",
        "remoteLineId",
        "previousExpiry"
    }

    require(
        isinstance(data, dict)
        and set(data) == expected,
        "INVALID_JOB_DATA"
    )

    for key in (
        "ownerId",
        "clientId",
        "panelId",
        "planId"
    ):

        require(
            isinstance(data[key], str)
            and re.fullmatch(
                r"[a-z0-9]{15}",
                data[key]
            ) is not None,
            "INVALID_LOCAL_ID"
        )

    require(
        isinstance(data["requestId"], str)
        and re.fullmatch(
            r"[A-Za-z0-9_-]{16,64}",
            data["requestId"]
        ) is not None,
        "INVALID_REQUEST_ID"
    )

    require(
        isinstance(data["remoteLineId"], str)
        and re.fullmatch(
            r"[1-9][0-9]{0,9}",
            data["remoteLineId"]
        ) is not None,
        "INVALID_REMOTE_ID"
    )

    require(
        type(data["previousExpiry"]) is int
        and 0 < data["previousExpiry"] <= 4102444800,
        "INVALID_EXPIRY"
    )

    now = int(time.time())

    values = (
        data["requestId"],
        data["ownerId"],
        data["clientId"],
        data["panelId"],
        data["planId"],
        data["remoteLineId"],
        data["previousExpiry"]
    )

    with transaction(path) as db:

        existing = db.execute("""
            SELECT
                request_id,
                owner_id,
                client_id,
                panel_id,
                plan_id,
                remote_line_id,
                previous_expiry

            FROM renewal_jobs
            WHERE request_id = ?

        """, (data["requestId"],)).fetchone()

        if existing is not None:

            require(
                existing == values,
                "REQUEST_BINDING_MISMATCH"
            )

            return False

        db.execute("""
            INSERT INTO renewal_jobs (

                request_id,
                owner_id,
                client_id,
                panel_id,
                plan_id,
                remote_line_id,
                previous_expiry,
                status,
                created_at,
                updated_at

            ) VALUES (
                ?, ?, ?, ?, ?, ?, ?,
                'pending', ?, ?
            )

        """, values + (now, now))

    return True


def transition(
    path,
    request_id,
    previous,
    following,
    expected_expiry=None,
    contract_hash=None,
    error_code=None
):

    allowed = {

        "pending": {
            "preparing",
            "rejected"
        },

        "preparing": {
            "prepared",
            "rejected"
        },

        "prepared": {
            "dispatching",
            "rejected"
        },

        "dispatching": {
            "confirmed",
            "uncertain"
        },

        "confirmed": {
            "synchronized"
        },

        "uncertain": set(),

        "rejected": set(),

        "synchronized": set()

    }

    require(
        following in allowed.get(previous, set()),
        "INVALID_STATE_TRANSITION"
    )

    if following == "prepared":

        require(
            type(expected_expiry) is int
            and 0 < expected_expiry <= 4102444800,
            "INVALID_EXPECTED_EXPIRY"
        )

        require(
            isinstance(contract_hash, str)
            and re.fullmatch(
                r"[a-f0-9]{64}",
                contract_hash
            ) is not None,
            "INVALID_CONTRACT_HASH"
        )

    else:

        require(
            expected_expiry is None
            and contract_hash is None,
            "UNEXPECTED_CONTRACT_UPDATE"
        )

    if error_code is not None:

        require(
            isinstance(error_code, str)
            and re.fullmatch(
                r"[A-Z0-9_]{3,100}",
                error_code
            ) is not None,
            "INVALID_ERROR_CODE"
        )

    with transaction(path) as db:

        row = db.execute("""
            SELECT
                status,
                previous_expiry,
                expected_expiry,
                contract_hash

            FROM renewal_jobs
            WHERE request_id = ?

        """, (request_id,)).fetchone()

        require(
            row is not None
            and row[0] == previous,
            "JOB_STATE_CHANGED"
        )

        if following == "prepared":

            require(
                expected_expiry > row[1],
                "EXPIRY_NOT_EXTENDED"
            )

        if following == "dispatching":

            require(
                row[2] is not None
                and row[3] is not None,
                "CONTRACT_NOT_PREPARED"
            )

        result = db.execute("""
            UPDATE renewal_jobs

            SET status = ?,

                expected_expiry = COALESCE(
                    ?, expected_expiry
                ),

                contract_hash = COALESCE(
                    ?, contract_hash
                ),

                error_code = ?,

                updated_at = ?

            WHERE request_id = ?
              AND status = ?

        """, (
            following,
            expected_expiry,
            contract_hash,
            error_code,
            int(time.time()),
            request_id,
            previous
        ))

        require(
            result.rowcount == 1,
            "JOB_UPDATE_FAILED"
        )


def get_owned_job(path, request_id, owner_id):

    with sqlite3.connect(
        path,
        timeout=5
    ) as db:

        db.row_factory = sqlite3.Row

        row = db.execute("""
            SELECT
                request_id,
                client_id,
                panel_id,
                plan_id,
                remote_line_id,
                previous_expiry,
                expected_expiry,
                status,
                created_at,
                updated_at,
                error_code

            FROM renewal_jobs

            WHERE request_id = ?
              AND owner_id = ?

        """, (
            request_id,
            owner_id
        )).fetchone()

        return dict(row) if row else None

