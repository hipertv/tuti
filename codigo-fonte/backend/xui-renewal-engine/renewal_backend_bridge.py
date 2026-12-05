"""Backend-only bridge for the private renewal socket."""

import sys
import json
import signal
import re

from pathlib import Path

from renewal_client import exchange

from xui_renewal_panel_binding import load_binding


DATABASE = Path(
    "/srv/gestor-isolado/"
    "domain-v1/data/data.db"
)

ADMINISTRATOR_ID = "!SEM_AUTORIZACAO_DE_ORIGEM!"

MAX_INPUT = 8192


def require(condition, code):

    if not condition:
        raise ValueError(code)


def failure(code):

    return {
        "success": False,
        "code": code,
        "writeEnabled": False,
        "dispatchState": "not_sent"
    }


def validate_id(value):

    require(
        isinstance(value, str)
        and re.fullmatch(
            r"[a-z0-9]{15}",
            value
        ) is not None,
        "INVALID_RECORD_ID"
    )


def execute(request):

    require(
        isinstance(request, dict),
        "INVALID_REQUEST"
    )

    if request == {"operation": "health"}:

        result = exchange(request)

        require(
            result.get("success") is True
            and result.get("authenticated") is True
            and result.get("writeEnabled") is False
            and type(result.get("policyEnabled"))
                is bool,
            "INVALID_TRANSPORT_RESPONSE"
        )

        return {
            "success": True,
            "code": "RENEWAL_BACKEND_CONNECTED",
            "authenticatedTransport": True,
            "writeEnabled": False,
            "policyEnabled":
                result["policyEnabled"]
        }


    if request.get("operation") == "confirm_intent":

        from renewal_confirmation import confirm_request

        payload = {

            key: value

            for key, value in request.items()

            if key != "operation"

        }

        return forward_confirmation(payload)

    require(
        set(request) == {
            "operation",
            "ownerId",
            "clientId",
            "planId",
            "requestId"
        },
        "INVALID_REQUEST_FIELDS"
    )

    require(
        request["operation"] == "validate_binding",
        "OPERATION_NOT_ALLOWED"
    )

    require(
        request["ownerId"] == ADMINISTRATOR_ID,
        "ACCESS_DENIED"
    )

    for key in (
        "ownerId",
        "clientId",
        "planId"
    ):

        validate_id(request[key])

    binding = load_binding(
        DATABASE,
        request["ownerId"],
        request["clientId"],
        request["planId"],
        request["requestId"]
    )

    scope = binding["scope"]

    return {
        "success": True,
        "code": "RENEWAL_BINDING_VALIDATED",
        "clientId": request["clientId"],
        "planId": request["planId"],
        "remoteLineId": scope["remoteLineId"],
        "previousExpiry": scope["previousExpiry"],
        "connections": scope["connections"],
        "durationValue": binding["durationValue"],
        "durationUnit": binding["durationUnit"],
        "price": binding["price"],
        "configuredCredits":
            binding["configuredCredits"],
        "writeEnabled": False,
        "dispatchState": "not_sent"
    }


def timeout(*args):

    raise TimeoutError()


def main():

    signal.signal(
        signal.SIGALRM,
        timeout
    )

    signal.alarm(80)

    try:

        raw = sys.stdin.buffer.read(
            MAX_INPUT + 1
        )

        require(
            bool(raw)
            and len(raw) <= MAX_INPUT,
            "INVALID_REQUEST_SIZE"
        )

        result = execute(
            json.loads(raw)
        )

    except ValueError as error:

        code = str(error)

        if not re.fullmatch(
            r"[A-Z0-9_]{3,80}",
            code
        ):

            code = "RENEWAL_VALIDATION_FAILED"

        result = failure(code)

    except Exception:

        result = failure(
            "RENEWAL_BACKEND_UNAVAILABLE"
        )

    finally:

        signal.alarm(0)

    print(
        json.dumps(
            result,
            separators=(",", ":"),
            allow_nan=False
        )
    )



def forward_confirmation(payload):

    from renewal_live_reader import hold_read_connection
    from renewal_client import exchange
    from pathlib import Path

    if not isinstance(payload, dict):

        raise ValueError("INVALID_CONFIRMATION_FIELDS")

    if set(payload) != {
        "ownerId",
        "clientId",
        "planId",
        "requestId",
        "confirmation"
    }:

        raise ValueError("INVALID_CONFIRMATION_FIELDS")

    database = (
        Path(__file__).resolve().parent.parent
        / "data/data.db"
    )

    with hold_read_connection(database):

        result = exchange({
            **payload,
            "operation": "confirm_intent"
        })

    if not isinstance(result, dict):

        raise ValueError("INVALID_CONFIRMATION_RESPONSE")

    if result.get("writeEnabled") is not False:

        raise ValueError("INVALID_CONFIRMATION_RESPONSE")

    return result


if __name__ == "__main__":

    main()

