"""Persistent single-use dispatch registry."""

import hashlib
import json
import re
import sqlite3
import time


class DispatchGuardError(Exception):
    pass


def validate_request_id(value):

    if (
        not isinstance(value, str)
        or not re.fullmatch(
            r"[A-Za-z0-9_-]{15,64}",
            value
        )
    ):

        raise DispatchGuardError(
            "INVALID_REQUEST_ID"
        )

    return value


def fingerprint(contract):

    if not isinstance(contract, dict):

        raise DispatchGuardError(
            "INVALID_DISPATCH_CONTRACT"
        )

    raw = json.dumps(
        contract,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=True,
        allow_nan=False
    ).encode("utf-8")

    if not 1 <= len(raw) <= 16384:

        raise DispatchGuardError(
            "INVALID_DISPATCH_CONTRACT"
        )

    return hashlib.sha256(raw).hexdigest()


def initialize(path):

    with sqlite3.connect(
        path,
        timeout=5
    ) as conn:

        conn.execute("""
            CREATE TABLE IF NOT EXISTS consumed_dispatches (
                request_id TEXT PRIMARY KEY NOT NULL,
                contract_hash TEXT NOT NULL,
                consumed_at INTEGER NOT NULL
            )
        """)


def consume(
    path,
    request_id,
    contract
):

    request_id = validate_request_id(
        request_id
    )

    digest = fingerprint(contract)

    conn = sqlite3.connect(
        path,
        timeout=5,
        isolation_level=None
    )

    try:

        conn.execute("PRAGMA synchronous=FULL")

        conn.execute("BEGIN IMMEDIATE")

        existing = conn.execute("""
            SELECT contract_hash
            FROM consumed_dispatches
            WHERE request_id = ?
        """, (request_id,)).fetchone()

        if existing:

            if existing[0] != digest:

                raise DispatchGuardError(
                    "DISPATCH_CONTRACT_CONFLICT"
                )

            raise DispatchGuardError(
                "DISPATCH_ALREADY_CONSUMED"
            )

        conn.execute("""
            INSERT INTO consumed_dispatches (
                request_id,
                contract_hash,
                consumed_at
            )
            VALUES (?, ?, ?)
        """, (
            request_id,
            digest,
            int(time.time())
        ))

        conn.execute("COMMIT")

        return True

    except BaseException:

        if conn.in_transaction:

            conn.execute("ROLLBACK")

        raise

    finally:

        conn.close()
