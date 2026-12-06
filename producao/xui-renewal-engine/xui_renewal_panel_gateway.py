"""Private renewal gateway adapter.

Write operations remain disabled pending authenticated
backend integration and independent authorization.
"""

import time
import hashlib

from xui_protocols import parse_endpoint

from xui_auto_destination import (
    resolve_public_destination
)

from xui_authorization import (
    authorize_from_policy
)

from xui_compat import XuiClient

from xui_trial_transport import (
    validate_credentials
)

from xui_renewal_panel_dispatch import (
    validate_scope
)

from xui_renewal_panel_prepare import (
    prepare_panel_renewal
)


def require(condition, code):

    if not condition:
        raise ValueError(code)


def fingerprint(value):

    require(
        isinstance(value, str)
        and bool(value),
        "INVALID_FINGERPRINT_INPUT"
    )

    return hashlib.sha256(
        value.encode("utf-8")
    ).hexdigest()


def validate_request(request):

    fields = {
        "operation",
        "endpoint",
        "apiKey",
        "allowHttp",
        "scope",
        "username",
        "password",
        "durationValue",
        "durationUnit"
    }

    require(
        isinstance(request, dict)
        and set(request) == fields,
        "INVALID_RENEWAL_REQUEST"
    )

    require(
        request["operation"] ==
            "renewal_panel_preview",
        "RENEWAL_WRITE_DISABLED"
    )

    require(
        type(request["allowHttp"]) is bool,
        "INVALID_HTTP_OPTION"
    )

    require(
        isinstance(request["endpoint"], str)
        and 1 <= len(request["endpoint"]) <= 500,
        "INVALID_ENDPOINT"
    )

    require(
        isinstance(request["apiKey"], str)
        and 1 <= len(request["apiKey"]) <= 512,
        "INVALID_API_KEY"
    )

    validate_scope(request["scope"])

    validate_credentials(
        request["username"],
        request["password"]
    )

    require(
        type(request["durationValue"]) is int
        and request["durationValue"] == 1
        and request["durationUnit"] == "months",
        "PLAN_DURATION_NOT_AUTHORIZED"
    )


def safe_preview(preview, scope):

    require(
        preview.get("success") is True
        and preview.get("dispatchState") == "not_sent"
        and preview.get("writeEnabled") is False,
        "INVALID_PREVIEW_RESULT"
    )

    for field in (
        "panelId",
        "planId",
        "trialId",
        "remoteLineId",
        "previousExpiry",
        "connections"
    ):

        require(
            preview.get(field) == scope[field],
            "PREVIEW_SCOPE_MISMATCH"
        )

    require(
        type(preview.get("expectedExpiry")) is int
        and preview["expectedExpiry"] >
            scope["previousExpiry"],
        "INVALID_EXPECTED_EXPIRY"
    )

    return {
        "success": True,
        "code": "XUI_RENEWAL_PANEL_PREVIEW_OK",
        "connectionVerified": True,
        "remoteLineId": scope["remoteLineId"],
        "planId": scope["planId"],
        "previousExpiry": scope["previousExpiry"],
        "expectedExpiry": preview["expectedExpiry"],
        "connections": scope["connections"],
        "dispatchState": "not_sent",
        "writeEnabled": False,
        "retryAllowed": False
    }


def execute_preview(
    request,
    trusted_context_verifier
):

    validate_request(request)

    require(
        callable(trusted_context_verifier),
        "AUTHORIZATION_REQUIRED"
    )

    scope = request["scope"]

    parsed = parse_endpoint(
        request["endpoint"]
    )

    require(
        parsed["endpoint"] == request["endpoint"]
        and parsed["path"] != "/",
        "INVALID_CANONICAL_ENDPOINT"
    )

    identity = {
        "endpointHash": fingerprint(
            parsed["endpoint"]
        ),
        "credentialHash": fingerprint(
            request["apiKey"]
        )
    }

    # Authorization must be verified independently
    # before DNS resolution or any remote request.

    require(
        trusted_context_verifier(
            dict(scope),
            identity,
            request["durationValue"],
            request["durationUnit"]
        ) is True,
        "RENEWAL_CONTEXT_DENIED"
    )

    destination_policy = resolve_public_destination(
        parsed["endpoint"],
        allow_http=request["allowHttp"]
    )

    destination = authorize_from_policy(
        parsed["endpoint"],
        destination_policy,
        consent=request["allowHttp"]
    )

    client = XuiClient(
        parsed["endpoint"],
        request["apiKey"],
        destination,
        allow_http=request["allowHttp"]
    )

    prepared = prepare_panel_renewal(
        client,
        scope,
        request["username"],
        request["password"],
        request["durationValue"],
        request["durationUnit"],
        int(time.time())
    )

    return safe_preview(
        prepared["preview"],
        scope
    )


def execute_gateway(request):

    # Fail closed until the production authentication
    # and trusted authorization boundary are installed.

    return {
        "success": False,
        "code": "RENEWAL_AUTHENTICATION_NOT_CONNECTED",
        "connectionVerified": False,
        "dispatchState": "not_sent",
        "writeEnabled": False,
        "retryAllowed": False
    }

