"""Reservation-bound CAT146 authorization issuer."""

import os
import stat
import time
import json
import sqlite3

from pathlib import Path
from datetime import datetime

from xui_trial_dispatch_guard import (
    fingerprint,
    validate_request_id
)

from xui_trial_dispatch_policy import (
    endpoint_fingerprint,
    credential_fingerprint,
    load_policy,
    authorize_dispatch
)

from xui_trial_reservation_auth import issue

from xui_trial_cat146_reconcile import (
    validate_snapshot
)

from xui_trial_transport import (
    validate_credentials
)


TARGET = Path(
    "/opt/gestor-saas-multiagente/domain-v1"
)

DATABASE = TARGET / "data/data.db"

KEY_PATH = (
    TARGET /
    "xui-dispatch-auth/reservation.key"
)


class IssuerError(Exception):
    pass


def fail():

    raise IssuerError(
        "CAT146_RESERVATION_NOT_AUTHORIZED"
    )


def load_key(path=KEY_PATH):

    fd = os.open(
        path,
        os.O_RDONLY |
        os.O_NOFOLLOW |
        os.O_CLOEXEC |
        os.O_NONBLOCK
    )

    with os.fdopen(fd, "rb") as stream:

        info = os.fstat(
            stream.fileno()
        )

        if (
            not stat.S_ISREG(info.st_mode)
            or info.st_uid != 0
            or info.st_mode & 0o022
            or info.st_size != 32
        ):
            fail()

        key = stream.read(33)

        if len(key) != 32:
            fail()

        return key


def validate_reservation(
    row,
    request,
    snapshot
):

    if not row:
        fail()

    if (
        row["id"] != request["requestId"]
        or row["status"] != "uncertain"
        or row["remote_line_id"]
        or row["generated_username"] !=
            request["username"]
        or row["remote_package_id"] !=
            request["packageId"]
        or row["duration_seconds"] !=
            request["durationSeconds"]
        or row["connections"] !=
            request["connections"]
        or row["expected_expiry"] !=
            snapshot["expectedExpiry"]
    ):
        fail()

    stored = json.loads(
        row["plan_snapshot"]
    )

    if (
        not isinstance(stored, dict)
        or stored.get("version") != 1
        or stored.get("cat146") != snapshot
    ):
        fail()

    dispatch = stored.get(
        "cat146Dispatch"
    )

    if (
        not isinstance(dispatch, dict)
        or dispatch.get("version") != 1
        or not isinstance(
            dispatch.get("consumedAt"),
            str
        )
    ):
        fail()

    consumed_at = datetime.fromisoformat(
        dispatch["consumedAt"].replace(
            "Z",
            "+00:00"
        )
    )

    if consumed_at.tzinfo is None:
        fail()

    age = (
        time.time() -
        consumed_at.timestamp()
    )

    if not -5 <= age <= 120:
        fail()

    started = datetime.fromisoformat(
        row["started_at"].replace(
            "Z",
            "+00:00"
        )
    )

    if started.tzinfo is None:
        fail()

    if (
        int(started.timestamp()) !=
            request["startedAt"]
    ):
        fail()

    return True


def validate_binding(
    row,
    request
):

    # The dispatcher must use a binding produced
    # by the trusted controller, not HTTP input.

    stored = json.loads(
        row["plan_snapshot"]
    )

    binding = stored.get(
        "cat146AuthorizationBinding"
    )

    expected = {
        "version": 1,
        "endpointHash":
            endpoint_fingerprint(
                request["endpoint"]
            ),
        "credentialHash":
            credential_fingerprint(
                request["apiKey"]
            ),
        "passwordHash":
            credential_fingerprint(
                request["password"]
            )
    }

    if binding != expected:
        fail()

    return True


def contract_digest(
    request,
    snapshot
):

    return fingerprint({
        "version": 1,
        "profile": "cat146",
        "requestId": request["requestId"],
        "endpointHash":
            endpoint_fingerprint(
                request["endpoint"]
            ),
        "credentialHash":
            credential_fingerprint(
                request["apiKey"]
            ),
        "username": request["username"],
        "passwordHash":
            credential_fingerprint(
                request["password"]
            ),
        "durationSeconds":
            request["durationSeconds"],
        "startedAt": request["startedAt"],
        "snapshot": snapshot
    })


def issue_for_reservation(request):

    expected = {
        "operation",
        "endpoint",
        "apiKey",
        "allowHttp",
        "requestId",
        "packageId",
        "username",
        "password",
        "durationSeconds",
        "connections",
        "timezone",
        "startedAt",
        "snapshot"
    }

    try:

        if (
            not isinstance(request, dict)
            or set(request) != expected
            or request["operation"] !=
                "trial_cat146_dispatch"
            or type(request["allowHttp"]) is not bool
            or type(request["startedAt"]) is not int
            or abs(
                int(time.time()) -
                request["startedAt"]
            ) > 120
        ):
            fail()

        request_id = validate_request_id(
            request["requestId"]
        )

        validate_credentials(
            request["username"],
            request["password"]
        )

        snapshot = validate_snapshot(
            request["snapshot"]
        )

        if (
            snapshot["packageId"] !=
                request["packageId"]
            or snapshot["connections"] !=
                request["connections"]
            or snapshot["timezone"] !=
                request["timezone"]
            or snapshot["expectedExpiry"] !=
                request["startedAt"] +
                request["durationSeconds"]
        ):
            fail()

        authorize_dispatch(
            load_policy(),
            request["endpoint"],
            request["apiKey"],
            request["packageId"],
            request["durationSeconds"],
            request["connections"]
        )

        with sqlite3.connect(
            DATABASE.as_uri() + "?mode=ro",
            uri=True,
            timeout=3
        ) as conn:

            conn.row_factory = sqlite3.Row

            conn.execute(
                "PRAGMA query_only=ON"
            )

            row = conn.execute("""
                SELECT
                    id,
                    status,
                    generated_username,
                    remote_package_id,
                    remote_line_id,
                    duration_seconds,
                    connections,
                    expected_expiry,
                    started_at,
                    plan_snapshot
                FROM xui_trial_requests
                WHERE id = ?
            """, (
                request_id,
            )).fetchone()

        validate_reservation(
            row,
            request,
            snapshot
        )

        validate_binding(
            row,
            request
        )

        digest = contract_digest(
            request,
            snapshot
        )

        authorization = issue(
            load_key(),
            request_id,
            digest,
            ttl=60
        )

        return {
            "success": True,
            "code": "CAT146_AUTHORIZATION_ISSUED",
            "authorization": authorization
        }

    except Exception:

        return {
            "success": False,
            "code": "CAT146_RESERVATION_NOT_AUTHORIZED"
        }
