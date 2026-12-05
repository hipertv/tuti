"""Internal authorization and persistent dispatch protection."""

import time

from pathlib import Path

from xui_trial_dispatch_policy import (
    load_policy,
    authorize_dispatch,
    endpoint_fingerprint,
    credential_fingerprint
)

from xui_trial_dispatch_guard import (
    consume,
    validate_request_id,
    fingerprint
)

from xui_trial_cat146_dispatch import (
    dispatch
)

from xui_trial_cat146_reconcile import (
    validate_snapshot
)

from xui_trial_transport import (
    validate_credentials
)


STATE_DB = Path(
    "/srv/gestor-isolado/state/gestor-xui-dispatch/dispatch.sqlite3"
)


def rejected(code):

    return {
        "success": False,
        "code": code,
        "dispatchState": "not_sent"
    }


def uncertain():

    return {
        "success": False,
        "code": "TRIAL_RECONCILIATION_REQUIRED",
        "dispatchState": "uncertain"
    }


def execute_authorized(
    client,
    request_id,
    package_id,
    username,
    password,
    duration_seconds,
    connections,
    timezone_name,
    started_at,
    persisted_snapshot,
    verify_reservation,
    state_db=STATE_DB
):

    # verify_reservation must be a trusted internal
    # verifier. Never accept this from socket input.

    if not callable(verify_reservation):

        return rejected(
            "CAT146_RESERVATION_REQUIRED"
        )

    try:

        request_id = validate_request_id(
            request_id
        )

        validate_credentials(
            username,
            password
        )

        snapshot = validate_snapshot(
            persisted_snapshot
        )

        if (
            type(started_at) is not int
            or abs(int(time.time()) - started_at) > 120
            or type(duration_seconds) is not int
            or not 60 <= duration_seconds <= 604800
            or type(connections) is not int
            or snapshot["packageId"] != package_id
            or snapshot["connections"] != connections
            or snapshot["timezone"] != timezone_name
            or snapshot["expectedExpiry"] !=
                started_at + duration_seconds
        ):

            return rejected(
                "CAT146_SNAPSHOT_MISMATCH"
            )

        policy = load_policy()

        authorize_dispatch(
            policy,
            client.endpoint,
            client.api_key,
            package_id,
            duration_seconds,
            connections
        )

        contract = {
            "version": 1,
            "profile": "cat146",
            "requestId": request_id,
            "endpointHash":
                endpoint_fingerprint(client.endpoint),
            "credentialHash":
                credential_fingerprint(client.api_key),
            "username": username,
            "passwordHash":
                credential_fingerprint(password),
            "durationSeconds": duration_seconds,
            "startedAt": started_at,
            "snapshot": snapshot
        }

        digest = fingerprint(contract)

        if verify_reservation(
            request_id,
            digest
        ) is not True:

            return rejected(
                "CAT146_RESERVATION_NOT_AUTHORIZED"
            )

        if not state_db.is_file():

            return rejected(
                "CAT146_DISPATCH_STATE_UNAVAILABLE"
            )

    except Exception:

        return rejected(
            "CAT146_AUTHORIZATION_REQUIRED"
        )

    try:

        consume(
            state_db,
            request_id,
            contract
        )

    except Exception:

        # Another process may have consumed this ID.
        # Never authorize a second remote POST.

        return uncertain()

    try:

        return dispatch(
            client,
            package_id,
            username,
            password,
            duration_seconds,
            connections,
            timezone_name,
            started_at,
            snapshot,
            authorization_verified=True
        )

    except Exception:

        return uncertain()
