"""CAT146 dispatch with immutable execution expectations."""

import time

from xui_protocols import open_connection

from xui_trial_cat146_execute import (
    prepare_execution
)

from xui_trial_cat146_contract import (
    verify_contract
)

from xui_trial_cat146_post import (
    send_once,
    Cat146NotSent,
    Cat146OutcomeUnknown
)


def rejected(code):

    return {
        "success": False,
        "code": code,
        "dispatchState": "not_sent"
    }


def uncertain(remote_id=""):

    result = {
        "success": False,
        "code": "TRIAL_RECONCILIATION_REQUIRED",
        "dispatchState": "uncertain"
    }

    if remote_id:
        result["remoteLineId"] = remote_id

    return result


def dispatch(
    client,
    package_id,
    username,
    password,
    duration_seconds,
    connections,
    timezone_name,
    started_at,
    persisted_snapshot,
    authorization_verified=False
):

    # Internal prerequisite only.
    # The caller must enforce authorization and durable
    # single-dispatch ownership before invoking this function.

    if authorization_verified is not True:

        return rejected(
            "CAT146_AUTHORIZATION_REQUIRED"
        )

    if (
        not isinstance(persisted_snapshot, dict)
        or persisted_snapshot.get("profile") != "cat146"
        or type(persisted_snapshot.get("version")) is not int
        or persisted_snapshot["version"] != 1
    ):

        return rejected(
            "CAT146_SNAPSHOT_REQUIRED"
        )

    try:

        prepared = prepare_execution(
            client,
            package_id,
            username,
            password,
            duration_seconds,
            connections,
            timezone_name,
            started_at
        )

        verify_contract(
            prepared,
            persisted_snapshot
        )

        if abs(int(time.time()) - started_at) > 120:

            return rejected(
                "CAT146_CONTRACT_EXPIRED"
            )

    except Exception:

        return rejected(
            "CAT146_PRECONDITION_FAILED"
        )

    def connection_factory():

        return open_connection(
            client.endpoint,
            client.approved_origin,
            client.ip,
            allow_http=client.allow_http
        )

    try:

        response = send_once(
            connection_factory,
            client.path,
            client.api_key,
            prepared
        )

    except Cat146NotSent:

        return rejected(
            "CAT146_CONNECTION_FAILED"
        )

    except Cat146OutcomeUnknown:

        return uncertain()

    except Exception:

        return uncertain()

    if not isinstance(response, dict):

        return uncertain()

    remote_id = response.get("remoteLineId")

    if (
        not isinstance(remote_id, str)
        or not remote_id.isascii()
        or not remote_id.isdigit()
        or not 1 <= len(remote_id) <= 10
        or not 1 <= int(remote_id) <= 2147483647
        or str(int(remote_id)) != remote_id
    ):

        return uncertain()

    # Do not claim success before remote verification.

    return uncertain(remote_id)
