"""Restricted gateway adapter for renewal homologation."""

import re
import time

from xui_protocols import parse_endpoint
from xui_auto_destination import resolve_public_destination
from xui_authorization import authorize_from_policy
from xui_compat import XuiClient

from xui_trial_transport import validate_credentials

from xui_renewal_policy import load_policy

from xui_renewal_execute import (
    prepare_preview
)


OPERATIONS = {
    "renewal_preview",
    "renewal_dispatch"
}


def failure(code):

    return {
        "success": False,
        "code": code,
        "dispatchState": "not_sent",
        "retryAllowed": False
    }


def validate_request(request):

    if not isinstance(request, dict):

        raise ValueError("INVALID_REQUEST")

    operation = request.get("operation")

    if operation not in OPERATIONS:

        raise ValueError("INVALID_OPERATION")

    fields = {
        "operation",
        "endpoint",
        "apiKey",
        "allowHttp",
        "binding",
        "username",
        "password",
        "baseEpoch"
    }

    if operation == "renewal_dispatch":

        fields.update({
            "contractHash",
            "requestId"
        })

    if set(request) != fields:

        raise ValueError("INVALID_REQUEST")

    if (
        type(request["allowHttp"]) is not bool
        or not isinstance(request["endpoint"], str)
        or not 1 <= len(request["endpoint"]) <= 500
        or not isinstance(request["apiKey"], str)
        or not 1 <= len(request["apiKey"]) <= 512
        or not isinstance(request["binding"], dict)
        or type(request["baseEpoch"]) is not int
        or abs(
            int(time.time()) -
            request["baseEpoch"]
        ) > 300
    ):

        raise ValueError("INVALID_REQUEST")

    validate_credentials(
        request["username"],
        request["password"]
    )

    binding = request["binding"]

    expected = {
        "panelId": "!SEM_AUTORIZACAO_DE_ORIGEM!",
        "planId": "!SEM_AUTORIZACAO_DE_ORIGEM!",
        "trialId": "!SEM_AUTORIZACAO_DE_ORIGEM!",
        "remoteLineId": "!INATIVO!",
        "ownerId": "1",
        "packageId": "1",
        "previousExpiry": 0,
        "durationValue": 1,
        "durationUnit": "months",
        "connections": 1,
        "timezone": "America/Sao_Paulo"
    }

    if set(binding) != (
        set(expected) | {"expiryFormat"}
    ):

        raise ValueError(
            "INVALID_HOMOLOGATION_BINDING"
        )

    for key, value in expected.items():

        if (
            type(binding[key]) is not type(value)
            or binding[key] != value
        ):

            raise ValueError(
                "HOMOLOGATION_SCOPE_MISMATCH"
            )

    if binding["expiryFormat"] not in (
        "epoch",
        "local_datetime"
    ):

        raise ValueError("INVALID_EXPIRY_FORMAT")

    if operation == "renewal_dispatch":

        if (
            not isinstance(request["contractHash"], str)
            or not re.fullmatch(
                r"[a-f0-9]{64}",
                request["contractHash"]
            )
            or not isinstance(request["requestId"], str)
            or not re.fullmatch(
                r"[A-Za-z0-9_-]{15,64}",
                request["requestId"]
            )
        ):

            raise ValueError(
                "INVALID_DISPATCH_BINDING"
            )

    return operation


def execute_gateway(request):

    try:

        operation = validate_request(request)

    except Exception:

        return failure("INVALID_REQUEST")

    # Production writes remain intentionally disabled.
    # Authorization must be completed separately.

    if operation == "renewal_dispatch":

        return failure(
            "RENEWAL_DISPATCH_NOT_RELEASED"
        )

    try:

        parsed = parse_endpoint(
            request["endpoint"]
        )

        if parsed["path"] == "/":

            return failure(
                "ACCESS_CODE_REQUIRED"
            )

        policy = resolve_public_destination(
            parsed["endpoint"],
            allow_http=request["allowHttp"]
        )

        destination = authorize_from_policy(
            parsed["endpoint"],
            policy,
            consent=request["allowHttp"]
        )

        client = XuiClient(
            parsed["endpoint"],
            request["apiKey"],
            destination,
            allow_http=request["allowHttp"]
        )

        result = prepare_preview(
            client,
            request["binding"],
            request["username"],
            request["password"],
            request["baseEpoch"]
        )

        if (
            result.get("success") is not True
            or result.get("code") !=
                "RENEWAL_PREVIEW_READY"
            or result.get("writeEnabled") is not False
            or result.get("renewalVerified") is not False
        ):

            return failure(
                "RENEWAL_PREVIEW_FAILED"
            )

        return {
            **result,
            "connectionVerified": True
        }

    except Exception:

        return failure(
            "RENEWAL_PREVIEW_FAILED"
        )
