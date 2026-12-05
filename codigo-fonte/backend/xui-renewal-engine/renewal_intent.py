"""Persistent, single-use renewal confirmation records."""

import sqlite3
import hashlib
import json
import time
import re

from contextlib import closing
from pathlib import Path


def require(condition, code):

    if not condition:
        raise ValueError(code)


def digest(data):

    return hashlib.sha256(

        json.dumps(
            data,
            sort_keys=True,
            separators=(",", ":"),
            ensure_ascii=True,
            allow_nan=False
        ).encode("utf-8")

    ).hexdigest()


def initialize(path):

    with closing(
        sqlite3.connect(path, timeout=5)
    ) as db:

        with db:

            db.execute("PRAGMA synchronous=FULL")

            db.execute("""
                CREATE TABLE IF NOT EXISTS renewal_intents (

                    request_id TEXT PRIMARY KEY,

                    owner_id TEXT NOT NULL,

                    client_id TEXT NOT NULL,

                    plan_id TEXT NOT NULL,

                    binding_hash TEXT NOT NULL,

                    created_at INTEGER NOT NULL,

                    expires_at INTEGER NOT NULL,

                    consumed_at INTEGER,

                    status TEXT NOT NULL CHECK (
                        status IN (
                            'confirmed',
                            'consumed',
                            'expired'
                        )
                    )

                )
            """)

            db.execute("""
                CREATE UNIQUE INDEX IF NOT EXISTS
                    renewal_intents_active_client

                ON renewal_intents (
                    client_id
                )

                WHERE status = 'confirmed'
            """)


def validate_binding(binding):

    require(
        isinstance(binding, dict)
        and set(binding) == {
            "scope",
            "job",
            "durationValue",
            "durationUnit",
            "price",
            "configuredCredits",
            "originalTrialPlanId"
        },
        "INVALID_BINDING"
    )

    job = binding["job"]
    scope = binding["scope"]

    require(
        isinstance(job, dict)
        and isinstance(scope, dict),
        "INVALID_SCOPE"
    )

    for key in (
        "requestId",
        "panelId",
        "planId",
        "remoteLineId",
        "previousExpiry"
    ):

        require(
            key in job
            and key in scope
            and job[key] == scope[key],
            "BINDING_MISMATCH"
        )

    for key in (
        "ownerId",
        "clientId",
        "planId",
        "panelId"
    ):

        require(
            isinstance(job.get(key), str)
            and re.fullmatch(
                r"[a-z0-9]{15}",
                job[key]
            ) is not None,
            "INVALID_RECORD_ID"
        )

    require(
        isinstance(job.get("requestId"), str)
        and re.fullmatch(
            r"[A-Za-z0-9_-]{16,64}",
            job["requestId"]
        ) is not None,
        "INVALID_REQUEST_ID"
    )

    require(
        type(binding["durationValue"]) is int
        and binding["durationValue"] == 1
        and binding["durationUnit"] == "months",
        "DURATION_NOT_AUTHORIZED"
    )

    return job


def create_intent(path, binding):

    job = validate_binding(binding)

    now = int(time.time())

    with closing(
        sqlite3.connect(path, timeout=5)
    ) as db:

        db.execute("PRAGMA synchronous=FULL")

        with db:

            db.execute("BEGIN IMMEDIATE")

            db.execute("""
                UPDATE renewal_intents

                SET status = 'expired'

                WHERE status = 'confirmed'
                  AND expires_at <= ?
            """, (now,))

            db.execute("""
                INSERT INTO renewal_intents (

                    request_id,
                    owner_id,
                    client_id,
                    plan_id,
                    binding_hash,
                    created_at,
                    expires_at,
                    status

                ) VALUES (
                    ?, ?, ?, ?, ?, ?, ?, 'confirmed'
                )
            """, (

                job["requestId"],
                job["ownerId"],
                job["clientId"],
                job["planId"],
                digest(binding),
                now,
                now + 120

            ))

    return job["requestId"]


def consume_intent(path, binding):

    job = validate_binding(binding)

    now = int(time.time())

    with closing(
        sqlite3.connect(path, timeout=5)
    ) as db:

        db.execute("PRAGMA synchronous=FULL")

        with db:

            db.execute("BEGIN IMMEDIATE")

            result = db.execute("""
                UPDATE renewal_intents

                SET status = 'consumed',

                    consumed_at = ?

                WHERE request_id = ?
                  AND owner_id = ?
                  AND client_id = ?
                  AND plan_id = ?
                  AND binding_hash = ?
                  AND status = 'confirmed'
                  AND expires_at > ?
                  AND created_at <= ?
            """, (

                now,
                job["requestId"],
                job["ownerId"],
                job["clientId"],
                job["planId"],
                digest(binding),
                now,
                now + 5

            ))

            require(
                result.rowcount == 1,
                "RENEWAL_INTENT_NOT_AUTHORIZED"
            )

    return True

