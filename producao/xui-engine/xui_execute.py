"""Gestor XUI - independent read-only executor."""

import json
import re
import signal
import sys

sys.dont_write_bytecode = True

import xui_transport as transport
import xui_destinations as destinations
import xui_compat as compat

MAX_INPUT = 16384

READ_OPERATIONS = frozenset({
    "account",
    "clients",
    "client",
    "resellers",
    "reseller",
    "packages",
    "bouquets",
    "servers"
})

SAFE_ERRORS = frozenset({
    "INVALID_ORIGIN",
    "HTTPS_REQUIRED",
    "INVALID_HOST",
    "INVALID_PORT",
    "INVALID_IP",
    "NON_PUBLIC_DESTINATION",
    "DESTINATION_NOT_AUTHORIZED",
    "INVALID_DESTINATION_IP",
    "SCOPED_IP_BLOCKED",
    "SPECIAL_NETWORK_BLOCKED",
    "PANEL_NOT_AUTHORIZED",
    "PANEL_ORIGIN_MISMATCH",
    "INVALID_API_KEY",
    "INVALID_ACCESS_CODE",
    "INVALID_PARAMETERS",
    "INVALID_OFFSET",
    "INVALID_LIMIT",
    "INVALID_ID",
    "REDIRECT_BLOCKED",
    "ACCESS_DENIED",
    "RATE_LIMITED",
    "UPSTREAM_HTTP_ERROR",
    "RESPONSE_TOO_LARGE",
    "INVALID_JSON_RESPONSE",
    "INVALID_RESPONSE",
    "INVALID_CONTENT_TYPE",
    "UNSUPPORTED_ENCODING",
    "TLS_CERTIFICATE_INVALID",
    "CONNECTION_TIMEOUT",
    "CONNECTION_FAILED",
    "OPERATION_NOT_ALLOWED",
    "INVALID_ENDPOINT",
    "INVALID_ENDPOINT_PATH",
    "ACTION_NOT_ALLOWED",
    "API_REJECTED",
    "GROUPS_NOT_CONFIRMED",
    "DEADLINE_UNAVAILABLE"
})


class ExecutionError(Exception):
    pass


class DeadlineExceeded(Exception):
    pass


def deadline(signum, frame):

    raise DeadlineExceeded()


def emit(payload):

    sys.stdout.write(
        json.dumps(
            payload,
            ensure_ascii=True,
            separators=(",", ":")
        ) + "\n"
    )

    sys.stdout.flush()


def validate_request(data):

    if not isinstance(data, dict):

        raise ExecutionError(
            "INVALID_REQUEST"
        )

    required = {
        "panelId",
        "origin",
        "operation",
        "apiKey",
        "accessCode",
        "params"
    }

    if set(data) != required:

        raise ExecutionError(
            "INVALID_REQUEST_FIELDS"
        )

    panel_id = data["panelId"]

    if (
        not isinstance(panel_id, str)
        or not re.fullmatch(
            r"[A-Za-z0-9_-]{1,64}",
            panel_id
        )
    ):

        raise ExecutionError(
            "INVALID_PANEL_ID"
        )

    operation = data["operation"]

    if (
        not isinstance(operation, str)
        or operation not in READ_OPERATIONS
    ):

        raise ExecutionError(
            "OPERATION_NOT_ALLOWED"
        )

    transport.validate_origin(
        data["origin"]
    )

    transport.build_payload(
        operation,
        data["apiKey"],
        data["accessCode"],
        data["params"]
    )

    return data


def execute(data):

    request = validate_request(data)

    approved = destinations.authorize_panel(
        request["panelId"],
        request["origin"]
    )

    if request["operation"] == "account":

        endpoint = (
            request["origin"].rstrip("/")
            + "/"
            + request["accessCode"]
            + "/"
        )

        client = compat.XuiClient(
            endpoint,
            request["apiKey"],
            approved
        )

        handshake = client.test_connection()

        if (
            handshake.get("success") is not True
            or handshake.get("code") != "XUI_HANDSHAKE_OK"
            or type(handshake.get("groups_count")) is not int
            or handshake["groups_count"] < 1
        ):

            raise ExecutionError(
                "GROUPS_NOT_CONFIRMED"
            )

        return {
            "success": True,
            "code": "XUI_HANDSHAKE_OK",
            "operation": "account",
            "groups_count": handshake["groups_count"],
            "verified": False
        }

    response = transport.request_xui(
        origin=request["origin"],
        approved_host=approved["host"],
        approved_port=approved["port"],
        approved_ip=approved["ip"],
        operation=request["operation"],
        api_key=request["apiKey"],
        access_code=request["accessCode"],
        params=request["params"]
    )

    # Do not expose upstream data until
    # operation-specific normalization
    # has been implemented.

    if not isinstance(response, dict):

        raise ExecutionError(
            "INVALID_UPSTREAM_RESPONSE"
        )

    status = response.get("status")

    if status == "STATUS_NO_PERMISSIONS":

        return {
            "success": False,
            "code": "ACCESS_DENIED"
        }

    if status in (
        "STATUS_SUCCESS",
        "STATUS_SUCCESS_MULTI"
    ):

        return {
            "success": True,
            "code": "XUI_RESPONSE_RECEIVED",
            "operation": request["operation"],
            "verified": False
        }

    if (
        isinstance(response.get("data"), list)
        and type(
            response.get("recordsTotal")
        ) is int
        and response["recordsTotal"] >= 0
    ):

        return {
            "success": True,
            "code": "XUI_LIST_RESPONSE_RECEIVED",
            "operation": request["operation"],
            "verified": False
        }

    return {
        "success": False,
        "code": "UNRECOGNIZED_XUI_RESPONSE"
    }


def main():

    signal.signal(
        signal.SIGALRM,
        deadline
    )

    signal.alarm(15)

    try:

        if len(sys.argv) != 1:

            raise ExecutionError(
                "ARGUMENTS_NOT_ALLOWED"
            )

        raw = sys.stdin.buffer.read(
            MAX_INPUT + 1
        )

        if not raw or len(raw) > MAX_INPUT:

            raise ExecutionError(
                "INVALID_INPUT_SIZE"
            )

        try:

            data = json.loads(
                raw.decode("utf-8")
            )

        except (
            UnicodeError,
            ValueError,
            RecursionError
        ):

            raise ExecutionError(
                "INVALID_JSON"
            ) from None

        emit(execute(data))

    except DeadlineExceeded:

        emit({
            "success": False,
            "code": "EXECUTION_TIMEOUT"
        })

    except ExecutionError as error:

        emit({
            "success": False,
            "code": str(error)
        })

    except (
        transport.TransportError,
        destinations.DestinationError
    ) as error:

        code = str(error)

        if code not in SAFE_ERRORS:

            code = "XUI_REQUEST_REJECTED"

        emit({
            "success": False,
            "code": code
        })

    except Exception:

        emit({
            "success": False,
            "code": "INTERNAL_EXECUTION_ERROR"
        })

    finally:

        signal.alarm(0)


if __name__ == "__main__":

    main()
