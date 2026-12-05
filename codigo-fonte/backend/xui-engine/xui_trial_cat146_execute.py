"""Integrated CAT146 execution using the pinned XUI transport."""

import time

from xui_transport import TransportError

from xui_compat import XuiClient

from xui_protocols import open_connection

from xui_trial_capabilities import assess_account

from xui_trial_cat146 import (
    read_context,
    prepare_payload,
    confirm_created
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


def prepare_execution(
    client,
    package_id,
    username,
    password,
    duration_seconds,
    connections,
    timezone_name,
    started_at
):

    if not isinstance(client, XuiClient):

        raise TransportError(
            "INVALID_TRIAL_CLIENT"
        )

    account = assess_account(
        client.request("user_info")
    )

    if (
        account.get("accountReadVerified") is not True
        or account.get("trialPermissionHint") is False
        or account.get("linePermissionHint") is False
        or account.get("customDurationHint") is False
    ):

        raise TransportError(
            "TRIAL_PERMISSION_DENIED"
        )

    context = read_context(
        client,
        package_id
    )

    return prepare_payload(

        context,

        username,

        password,

        duration_seconds,

        connections,

        timezone_name,

        started_at

    )


def execute_cat146(
    client,
    package_id,
    username,
    password,
    duration_seconds,
    connections,
    timezone_name,
    started_at,
    authorization_verified=False
):

    # Custom creation must be enabled only after
    # per-server compatibility has been established.

    if authorization_verified is not True:

        return rejected(
            "CAT146_AUTHORIZATION_REQUIRED"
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

    except Exception:

        return rejected(
            "CAT146_PRECONDITION_FAILED"
        )

    if abs(int(time.time()) - started_at) > 120:

        return rejected(
            "CAT146_REQUEST_EXPIRED"
        )

    def connection_factory():

        return open_connection(

            client.endpoint,

            client.approved_origin,

            client.ip,

            allow_http=client.allow_http

        )

    try:

        result = send_once(

            connection_factory,

            client.path,

            client.api_key,

            prepared

        )

    except Cat146NotSent:

        return rejected(
            "CAT146_TRANSPORT_NOT_PREPARED"
        )

    except Cat146OutcomeUnknown:

        return uncertain()

    except Exception:

        return uncertain()

    remote_id = result.get(
        "remoteLineId",
        ""
    )

    if not remote_id:

        return uncertain()

    # Do not expose credentials or report success
    # until the transaction controller has saved
    # the remote identity and completed verification.

    return {
        **uncertain(remote_id),

        "expectedExpiry":
            prepared["expectedExpiry"],

        "expectedOwner":
            prepared["fields"]["member_id"],

        "expectedPackage":
            prepared["fields"]["package_id"],

        "expectedBouquets":
            prepared["expectedBouquets"],

        "expectedOutputs":
            prepared["expectedOutputs"]
    }


def verify_cat146(
    client,
    remote_id,
    prepared
):

    try:

        result = confirm_created(

            client,

            remote_id,

            prepared

        )

        if (
            result.get("success") is not True
            or result.get("ownerVerified") is not True
            or result.get("packageVerified") is not True
            or result.get("bouquetsVerified") is not True
            or result.get("outputsVerified") is not True
        ):

            return uncertain(remote_id)

        return result

    except Exception:

        return uncertain(remote_id)
