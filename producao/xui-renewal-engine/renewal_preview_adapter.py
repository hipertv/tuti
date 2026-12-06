"""Read-only renewal preview adapter."""

import sys
import re
import json

from pathlib import Path


ROOT = Path(__file__).resolve().parent

ENGINE = ROOT.parent / "xui-engine"

sys.path.append(str(ENGINE))

from xui_renewal_panel_readonly import (
    prepare_readonly
)

from xui_renewal_panel_dispatch import (
    validate_scope
)


def require(condition, code):

    if not condition:

        raise ValueError(code)


def execute_preview(request):

    require(
        isinstance(request, dict)
        and set(request) == {
            "operation",
            "endpoint",
            "apiKey",
            "allowHttp",
            "scope",
            "username",
            "password",
            "durationValue",
            "durationUnit"
        },
        "INVALID_PREVIEW_REQUEST"
    )

    require(
        request["operation"] ==
            "renewal_panel_preview",
        "OPERATION_NOT_ALLOWED"
    )

    scope = request["scope"]

    validate_scope(scope)

    require(
        isinstance(request["endpoint"], str)
        and 1 <= len(request["endpoint"]) <= 500
        and isinstance(request["apiKey"], str)
        and 1 <= len(request["apiKey"]) <= 512
        and type(request["allowHttp"]) is bool,
        "INVALID_ENDPOINT"
    )

    require(
        isinstance(request["username"], str)
        and re.fullmatch(
            r"[A-Za-z0-9]{8,32}",
            request["username"]
        ) is not None
        and isinstance(request["password"], str)
        and re.fullmatch(
            r"[A-Za-z0-9]{12,64}",
            request["password"]
        ) is not None,
        "INVALID_CREDENTIALS"
    )

    require(
        type(request["durationValue"]) is int
        and request["durationValue"] == 1
        and request["durationUnit"] == "months",
        "DURATION_NOT_HOMOLOGATED"
    )

    result = prepare_readonly(

        request["endpoint"],

        request["apiKey"],

        request["allowHttp"],

        scope,

        request["username"],

        request["password"],

        request["durationValue"],

        request["durationUnit"]

    )

    require(
        isinstance(result, dict)
        and result.get("success") is True
        and result.get("code") ==
            "XUI_RENEWAL_PANEL_PREVIEW_OK"
        and result.get("connectionVerified") is True
        and result.get("credentialsValidated") is True
        and result.get("writeEnabled") is False
        and result.get("remoteWriteEnabled") is False
        and result.get("dispatchState") == "not_sent"
        and result.get("remoteLineId") ==
            scope["remoteLineId"]
        and result.get("planId") ==
            scope["planId"]
        and result.get("previousExpiry") ==
            scope["previousExpiry"]
        and type(result.get("expectedExpiry")) is int
        and result["expectedExpiry"] >
            result["previousExpiry"]
        and result.get("connections") ==
            scope["connections"],
        "INVALID_PREVIEW_RESPONSE"
    )

    fields = (

        "success",
        "code",
        "connectionVerified",
        "credentialsValidated",
        "remoteLineId",
        "planId",
        "previousExpiry",
        "expectedExpiry",
        "connections",
        "dispatchState",
        "writeEnabled",
        "remoteWriteEnabled"

    )

    return {

        field: result[field]

        for field in fields

    }


def safe_execute_preview(request):

    try:

        return execute_preview(request)

    except Exception:

        return {

            "success": False,

            "code": "RENEWAL_PREVIEW_REJECTED",

            "connectionVerified": False,

            "writeEnabled": False,

            "dispatchState": "not_sent"

        }

