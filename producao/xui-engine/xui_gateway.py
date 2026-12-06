"""Bounded XUI connection gateway core."""

import json

from xui_protocols import parse_endpoint
from xui_transport import TransportError
from xui_auto_destination import (
    resolve_public_destination
)
from xui_preflight import preflight
from xui_packages import read_catalogue

MAX_REQUEST = 8192
MAX_RESPONSE = 8192
MAX_PREFLIGHT_RESPONSE = 2097152

SAFE_ERRORS = frozenset({
    "INVALID_REQUEST",
    "INVALID_ACCOUNT_RESPONSE",
    "INVALID_TRIAL_CONFIGURATION",
    "INVALID_CLIENT",
    "INVALID_ENDPOINT",
    "INVALID_ENDPOINT_PATH",
    "INVALID_PROTOCOL",
    "INVALID_HOST",
    "INVALID_API_KEY",
    "INVALID_DESTINATION_IP",
    "INVALID_DESTINATION_POLICY",
    "DESTINATION_NOT_AUTHORIZED",
    "DESTINATION_IP_MISMATCH",
    "LOCAL_DESTINATION_BLOCKED",
    "LOCAL_NETWORK_CHECK_FAILED",
    "DNS_RESOLUTION_FAILED",
    "DNS_RESPONSE_REJECTED",
    "HTTP_CONSENT_REQUIRED",
    "ACCESS_CODE_REQUIRED",
    "ACCESS_DENIED",
    "GROUPS_NOT_CONFIRMED",
    "GROUP_LIMIT_EXCEEDED",
    "TLS_CERTIFICATE_INVALID",
    "CONNECTION_TIMEOUT",
    "CONNECTION_FAILED",
    "EXECUTION_TIMEOUT",
    "INVALID_JSON_RESPONSE",
    "UPSTREAM_HTTP_ERROR",
    "REDIRECT_BLOCKED",
    "RATE_LIMITED",
    "API_REJECTED",
    "RESPONSE_TOO_LARGE",
    "OPERATION_NOT_ALLOWED",
    "INVALID_REMOTE_ID",
    "INVALID_REMOTE_NAME",
    "INVALID_REMOTE_NUMBER",
    "INVALID_REMOTE_BOOLEAN",
    "INVALID_DURATION_UNIT",
    "INVALID_BOUQUET_FORMAT",
    "BOUQUET_LIMIT_EXCEEDED",
    "CATALOGUE_LIMIT_EXCEEDED",
    "INVALID_CATALOGUE_FORMAT",
    "REMOTE_ID_MISMATCH",
    "DUPLICATE_REMOTE_ID",
    "INVALID_PARAMETERS"
})


def failure(code):

    return {
        "success": False,
        "connectionVerified": False,
        "code": code
    }



def validated_groups(result, count):

    groups = result.get("groups")

    if not isinstance(groups, list) or len(groups) != count:
        raise ValueError("INVALID_GROUPS")

    clean = []
    seen = set()

    for row in groups:

        if not isinstance(row, dict):
            raise ValueError("INVALID_GROUPS")

        identifier = row.get("id")
        name = row.get("name")

        if (
            not isinstance(identifier, str)
            or not identifier.isascii()
            or not identifier.isdigit()
            or not 1 <= len(identifier) <= 19
            or identifier.startswith("0")
            or identifier in seen
            or not isinstance(name, str)
            or not name.strip()
            or len(name) > 255
            or any(ord(c) < 32 for c in name)
        ):
            raise ValueError("INVALID_GROUPS")

        seen.add(identifier)

        clean.append({
            "id": identifier,
            "name": name.strip()
        })

    return clean


def execute_preflight(request):

    if (
        not isinstance(request, dict)
        or set(request) != {
            "operation",
            "endpoint",
            "apiKey",
            "allowHttp"
        }
    ):

        raise TransportError(
            "INVALID_REQUEST"
        )

    if request["operation"] != "preflight":

        raise TransportError(
            "OPERATION_NOT_ALLOWED"
        )

    if type(request["allowHttp"]) is not bool:

        raise TransportError(
            "INVALID_REQUEST"
        )

    api_key = request["apiKey"]

    if (
        not isinstance(api_key, str)
        or not api_key.strip()
        or len(api_key) > 512
    ):

        raise TransportError(
            "INVALID_API_KEY"
        )

    parsed = parse_endpoint(
        request["endpoint"]
    )

    policy = resolve_public_destination(
        parsed["endpoint"],
        allow_http=request["allowHttp"]
    )

    result = preflight(
        parsed["endpoint"],
        api_key,
        policy,
        consent=request["allowHttp"]
    )

    if (
        not isinstance(result, dict)
        or result.get("success") is not True
        or result.get("connectionVerified") is not True
        or result.get("code") != "XUI_HANDSHAKE_OK"
    ):

        raise TransportError(
            "GROUPS_NOT_CONFIRMED"
        )

    count = result.get("groupsCount")

    if (
        type(count) is not int
        or not 1 <= count <= 500
    ):

        raise TransportError(
            "GROUPS_NOT_CONFIRMED"
        )

    return {
        "success": True,
        "code": "XUI_HANDSHAKE_OK",
        "connectionVerified": True,
        "protocol": parsed["scheme"],
        "encryptedTransport": parsed["encrypted"],
        "groupsCount": count,
        "groups": validated_groups(result, count)
    }



def execute_trial_capabilities(request):

    expected = {
        "operation",
        "endpoint",
        "apiKey",
        "allowHttp",
        "packageId",
        "durationSeconds",
        "connections"
    }

    if set(request) != expected:
        raise TransportError("INVALID_REQUEST")

    if (
        request["operation"] != "trial_capabilities"
        or type(request["allowHttp"]) is not bool
        or not isinstance(request["endpoint"], str)
        or not 1 <= len(request["endpoint"]) <= 500
        or not isinstance(request["apiKey"], str)
        or not 1 <= len(request["apiKey"]) <= 512
        or type(request["durationSeconds"]) is not int
        or not 60 <= request["durationSeconds"] <= 604800
        or type(request["connections"]) is not int
        or not 1 <= request["connections"] <= 1000
    ):
        raise TransportError("INVALID_REQUEST")

    from xui_packages import identifier
    from xui_compat import XuiClient
    from xui_authorization import authorize_from_policy
    from xui_trial_capabilities import discover

    package_id = identifier(request["packageId"])

    parsed = parse_endpoint(request["endpoint"])

    if parsed["path"] == "/":
        raise TransportError("ACCESS_CODE_REQUIRED")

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

    result = discover(
        client,
        package_id,
        request["durationSeconds"],
        request["connections"]
    )

    result["connectionVerified"] = True

    return result



def execute_trial_create(request):

    return {
        "success": False,
        "connectionVerified": False,
        "code": "LEGACY_TRIAL_DISABLED",
        "dispatchState": "not_sent"
    }




def validate_trial_confirmation(request):

    import time

    from xui_packages import identifier

    from xui_trial_transport import (
        validate_credentials
    )

    expected = {
        "operation",
        "endpoint",
        "apiKey",
        "allowHttp",
        "remoteLineId",
        "username",
        "password",
        "durationSeconds",
        "connections",
        "startedAt"
    }

    if (
        not isinstance(request, dict)
        or set(request) != expected
        or request["operation"] != "trial_confirm"
        or type(request["allowHttp"]) is not bool
        or not isinstance(request["endpoint"], str)
        or not 1 <= len(request["endpoint"]) <= 500
        or not isinstance(request["apiKey"], str)
        or not 1 <= len(request["apiKey"]) <= 512
        or type(request["durationSeconds"]) is not int
        or not 60 <= request["durationSeconds"] <= 604800
        or type(request["connections"]) is not int
        or not 1 <= request["connections"] <= 1000
        or type(request["startedAt"]) is not int
        or request["startedAt"] <= 0
        or request["startedAt"] > int(time.time()) + 120
    ):

        raise ValueError("INVALID_REQUEST")

    identifier(request["remoteLineId"])

    validate_credentials(
        request["username"],
        request["password"]
    )



def execute_trial_confirm(request):

    from xui_packages import identifier

    from xui_compat import XuiClient

    from xui_authorization import (
        authorize_from_policy
    )

    from xui_trial_transport import (
        confirm_trial
    )

    validate_trial_confirmation(request)

    remote_id = identifier(
        request["remoteLineId"]
    )

    parsed = parse_endpoint(
        request["endpoint"]
    )

    if parsed["path"] == "/":

        raise TransportError(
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

    try:

        confirmed = confirm_trial(
            client,
            remote_id,
            request["username"],
            request["password"],
            request["connections"],
            request["startedAt"],
            request["durationSeconds"]
        )

        if (
            confirmed.get("success") is not True
            or confirmed.get("code")
                != "TRIAL_LINE_CONFIRMED"
            or confirmed.get("remoteLineId")
                != remote_id
            or confirmed.get("username")
                != request["username"]
            or confirmed.get("password")
                != request["password"]
            or confirmed.get("connections")
                != request["connections"]
            or type(confirmed.get("expiresAt"))
                is not int
        ):

            raise ValueError(
                "INVALID_CONFIRMATION"
            )

        # Never forward credentials in gateway responses.

        return {
            "success": True,
            "connectionVerified": True,
            "code": "TRIAL_LINE_CONFIRMED",
            "remoteLineId": remote_id,
            "expiresAt": confirmed["expiresAt"],
            "connections": confirmed["connections"]
        }

    except Exception:

        return {
            "success": False,
            "connectionVerified": True,
            "code": "TRIAL_RECONCILIATION_REQUIRED"
        }


def execute_trial_cat146_preflight(request):

    from xui_packages import identifier
    from xui_compat import XuiClient
    from xui_authorization import authorize_from_policy
    from xui_trial_cat146 import read_context
    from xui_trial_capabilities import assess_account
    from zoneinfo import ZoneInfo

    expected = {
        "operation",
        "endpoint",
        "apiKey",
        "allowHttp",
        "packageId",
        "durationSeconds",
        "connections",
        "timezone"
    }

    if not isinstance(request, dict) or set(request) != expected:
        raise TransportError("INVALID_REQUEST")

    if (
        request["operation"] != "trial_cat146_preflight"
        or type(request["allowHttp"]) is not bool
        or not isinstance(request["endpoint"], str)
        or not 1 <= len(request["endpoint"]) <= 500
        or not isinstance(request["apiKey"], str)
        or not 1 <= len(request["apiKey"]) <= 512
        or type(request["durationSeconds"]) is not int
        or not 60 <= request["durationSeconds"] <= 604800
        or type(request["connections"]) is not int
        or not 1 <= request["connections"] <= 1000
        or not isinstance(request["timezone"], str)
        or len(request["timezone"]) > 100
    ):
        raise TransportError("INVALID_REQUEST")

    package_id = identifier(request["packageId"])

    parsed = parse_endpoint(request["endpoint"])

    if parsed["path"] == "/":
        raise TransportError("ACCESS_CODE_REQUIRED")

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

    account = assess_account(
        client.request("user_info")
    )

    context = read_context(
        client,
        package_id
    )

    reasons = []

    if account.get("accountReadVerified") is not True:
        reasons.append("ACCOUNT_NOT_VERIFIED")

    if any(
        account.get(key) is False
        for key in (
            "trialPermissionHint",
            "linePermissionHint",
            "customDurationHint"
        )
    ):
        reasons.append("TRIAL_PERMISSION_DENIED")

    if context.get("trialCredits") != "0":
        reasons.append("TRIAL_COST_NOT_VERIFIED")

    maximum = context.get("maxConnections")

    if (
        type(maximum) is not int
        or request["connections"] > maximum
    ):
        reasons.append("PACKAGE_CONNECTIONS_MISMATCH")

    timezone_valid = False

    if request["timezone"]:

        try:
            ZoneInfo(request["timezone"])
            timezone_valid = True
        except Exception:
            pass

    if not timezone_valid:
        reasons.append("SERVER_TIMEZONE_REQUIRED")

    if not context.get("bouquets"):
        reasons.append("PACKAGE_BOUQUETS_REQUIRED")

    if context.get("outputs") != [1, 2, 3]:
        reasons.append("PACKAGE_OUTPUTS_NOT_AUTHORIZED")

    return {
        "success": True,
        "connectionVerified": True,
        "code": "TRIAL_CAT146_PREFLIGHT_READ",
        "packageId": package_id,
        "ownerReadVerified": True,
        "packageReadVerified": True,
        "bouquetCount": len(context["bouquets"]),
        "outputs": context["outputs"],
        "timezoneValid": timezone_valid,
        "zeroTrialCreditsReported":
            context.get("trialCredits") == "0",
        "requestedDurationSeconds":
            request["durationSeconds"],
        "requestedConnections":
            request["connections"],
        "preconditionsSatisfied": not reasons,
        "creationVerified": False,
        "customAuthorizationVerified": False,
        "writeEnabled": False,
        "blockingReasons": reasons
    }



def execute_trial_cat146_prepare(request):

    import time

    from zoneinfo import ZoneInfo
    from xui_packages import identifier
    from xui_compat import XuiClient
    from xui_authorization import authorize_from_policy
    from xui_trial_transport import validate_credentials
    from xui_trial_cat146_contract import prepare_contract

    expected = {
        "operation",
        "endpoint",
        "apiKey",
        "allowHttp",
        "packageId",
        "username",
        "password",
        "durationSeconds",
        "connections",
        "timezone",
        "startedAt"
    }

    if (
        not isinstance(request, dict)
        or set(request) != expected
        or request["operation"] != "trial_cat146_prepare"
        or type(request["allowHttp"]) is not bool
        or not isinstance(request["endpoint"], str)
        or not 1 <= len(request["endpoint"]) <= 500
        or not isinstance(request["apiKey"], str)
        or not 1 <= len(request["apiKey"]) <= 512
        or type(request["durationSeconds"]) is not int
        or not 60 <= request["durationSeconds"] <= 604800
        or type(request["connections"]) is not int
        or not 1 <= request["connections"] <= 1000
        or type(request["startedAt"]) is not int
        or abs(int(time.time()) - request["startedAt"]) > 120
        or not isinstance(request["timezone"], str)
        or not 1 <= len(request["timezone"]) <= 100
    ):
        raise TransportError("INVALID_REQUEST")

    package_id = identifier(request["packageId"])

    validate_credentials(
        request["username"],
        request["password"]
    )

    try:
        ZoneInfo(request["timezone"])
    except Exception:
        raise TransportError("INVALID_SERVER_TIMEZONE")

    parsed = parse_endpoint(
        request["endpoint"]
    )

    if parsed["path"] == "/":
        raise TransportError("ACCESS_CODE_REQUIRED")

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

    result = prepare_contract(
        client,
        package_id,
        request["username"],
        request["password"],
        request["durationSeconds"],
        request["connections"],
        request["timezone"],
        request["startedAt"]
    )

    if (
        result.get("success") is not True
        or result.get("code") != "CAT146_CONTRACT_PREPARED"
        or result.get("writeEnabled") is not False
        or result.get("creationVerified") is not False
    ):
        raise TransportError("CAT146_PREPARATION_FAILED")

    snapshot = result.get("snapshot")

    if not isinstance(snapshot, dict):
        raise TransportError("INVALID_CAT146_SNAPSHOT")

    if (
        snapshot.get("packageId") != package_id
        or snapshot.get("connections") != request["connections"]
        or snapshot.get("timezone") != request["timezone"]
        or snapshot.get("expectedExpiry") !=
            request["startedAt"] + request["durationSeconds"]
    ):
        raise TransportError("CAT146_SNAPSHOT_MISMATCH")

    return {
        "success": True,
        "code": "CAT146_CONTRACT_PREPARED",
        "connectionVerified": True,
        "snapshot": {
            key: snapshot[key]
            for key in (
                "ownerId",
                "packageId",
                "bouquets",
                "outputs",
                "connections",
                "expectedExpiry",
                "timezone"
            )
        },
        "writeEnabled": False,
        "creationVerified": False
    }



def execute_trial_cat146_confirm(request):

    from xui_packages import identifier
    from xui_compat import XuiClient
    from xui_authorization import authorize_from_policy

    from xui_trial_transport import (
        validate_credentials
    )

    from xui_trial_cat146_reconcile import (
        reconcile,
        validate_snapshot
    )

    expected = {
        "operation",
        "endpoint",
        "apiKey",
        "allowHttp",
        "remoteLineId",
        "username",
        "password",
        "snapshot"
    }

    if (
        not isinstance(request, dict)
        or set(request) != expected
        or request["operation"] !=
            "trial_cat146_confirm"
        or type(request["allowHttp"]) is not bool
        or not isinstance(request["endpoint"], str)
        or not 1 <= len(request["endpoint"]) <= 500
        or not isinstance(request["apiKey"], str)
        or not 1 <= len(request["apiKey"]) <= 512
    ):
        raise TransportError("INVALID_REQUEST")

    remote_id = identifier(
        request["remoteLineId"]
    )

    validate_credentials(
        request["username"],
        request["password"]
    )

    snapshot = validate_snapshot(
        request["snapshot"]
    )

    parsed = parse_endpoint(
        request["endpoint"]
    )

    if parsed["path"] == "/":
        raise TransportError(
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

    result = reconcile(
        client,
        remote_id,
        request["username"],
        request["password"],
        snapshot
    )

    if result.get("success") is not True:

        return {
            "success": False,
            "code": "TRIAL_RECONCILIATION_REQUIRED"
        }

    return {
        "success": True,
        "code": "TRIAL_CAT146_CONFIRMED",
        "connectionVerified": True,
        "remoteLineId": result["remoteLineId"],
        "expiresAt": result["expiresAt"],
        "connections": result["connections"],
        "ownerVerified": result["ownerVerified"],
        "packageVerified": result["packageVerified"],
        "bouquetsVerified": result["bouquetsVerified"],
        "outputsVerified": result["outputsVerified"]
    }



def execute_trial_cat146_dispatch(request):

    import os
    import stat
    import time

    from xui_packages import identifier
    from xui_compat import XuiClient
    from xui_authorization import authorize_from_policy

    from xui_trial_transport import (
        validate_credentials
    )

    from xui_trial_cat146_reconcile import (
        validate_snapshot
    )

    from xui_trial_dispatch_guard import (
        validate_request_id
    )

    from xui_trial_dispatch_policy import (
        load_policy,
        authorize_dispatch
    )

    from xui_trial_reservation_auth import (
        build_verifier
    )

    from xui_trial_authorized_dispatch import (
        execute_authorized
    )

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
        "snapshot",
        "authorization"
    }

    if (
        not isinstance(request, dict)
        or set(request) != expected
        or request["operation"] !=
            "trial_cat146_dispatch"
        or type(request["allowHttp"]) is not bool
        or not isinstance(request["endpoint"], str)
        or not 1 <= len(request["endpoint"]) <= 500
        or not isinstance(request["apiKey"], str)
        or not 1 <= len(request["apiKey"]) <= 512
        or type(request["durationSeconds"]) is not int
        or not 60 <= request["durationSeconds"] <= 604800
        or type(request["connections"]) is not int
        or not 1 <= request["connections"] <= 1000
        or type(request["startedAt"]) is not int
        or abs(int(time.time()) - request["startedAt"]) > 120
    ):

        return {
            "success": False,
            "code": "INVALID_REQUEST",
            "dispatchState": "not_sent"
        }

    try:

        package_id = identifier(
            request["packageId"]
        )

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

        # Reject unauthorized destinations before
        # DNS resolution or any remote connection.

        authorize_dispatch(
            load_policy(),
            request["endpoint"],
            request["apiKey"],
            package_id,
            request["durationSeconds"],
            request["connections"]
        )

        key_path = (
            "/opt/gestor-saas-multiagente/"
            "domain-v1/xui-dispatch-auth/reservation.key"
        )

        fd = os.open(
            key_path,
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
                raise ValueError(
                    "INVALID_AUTHORIZATION_KEY"
                )

            key = stream.read(33)

            if len(key) != 32:
                raise ValueError(
                    "INVALID_AUTHORIZATION_KEY"
                )

        verifier = build_verifier(
            key,
            request["authorization"]
        )

        parsed = parse_endpoint(
            request["endpoint"]
        )

        if (
            parsed["path"] == "/"
            or parsed["endpoint"] != request["endpoint"]
        ):
            raise ValueError(
                "INVALID_ENDPOINT"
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

    except Exception:

        return {
            "success": False,
            "code": "CAT146_AUTHORIZATION_REQUIRED",
            "dispatchState": "not_sent"
        }

    try:

        return execute_authorized(
            client,
            request_id,
            package_id,
            request["username"],
            request["password"],
            request["durationSeconds"],
            request["connections"],
            request["timezone"],
            request["startedAt"],
            snapshot,
            verifier
        )

    except Exception:

        return {
            "success": False,
            "code": "TRIAL_RECONCILIATION_REQUIRED",
            "dispatchState": "uncertain"
        }



def execute(request):

    if not isinstance(request, dict):

        raise TransportError("INVALID_REQUEST")

    operation = request.get("operation")

    if operation in (
        "renewal_preview",
        "renewal_dispatch"
    ):

        from xui_renewal_gateway import execute_gateway

        return execute_gateway(request)



    if operation == "renewal_read":

        from xui_renewal_read import (
            execute_renewal_read
        )

        return execute_renewal_read(request)



    if operation == "trial_cat146_dispatch":

        return execute_trial_cat146_dispatch(request)


    if operation == "trial_cat146_confirm":

        return execute_trial_cat146_confirm(request)


    if operation == "trial_cat146_prepare":

        return execute_trial_cat146_prepare(request)


    if operation == "trial_cat146_preflight":

        return execute_trial_cat146_preflight(request)


    if operation == "trial_confirm":

        return execute_trial_confirm(request)



    if operation == "trial_create":

        return execute_trial_create(request)



    if operation == "trial_capabilities":

        return execute_trial_capabilities(request)


    if operation == "preflight":

        return execute_preflight(request)

    if operation not in (
        "packages",
        "bouquets",
        "package",
        "package_trial"
    ):

        raise TransportError(
            "OPERATION_NOT_ALLOWED"
        )

    expected = {
        "operation",
        "endpoint",
        "apiKey",
        "allowHttp"
    }

    if operation in ("package", "package_trial"):

        expected.add("packageId")

    if set(request) != expected:

        raise TransportError(
            "INVALID_REQUEST"
        )

    if type(request["allowHttp"]) is not bool:

        raise TransportError(
            "INVALID_REQUEST"
        )

    if (
        not isinstance(request["endpoint"], str)
        or not 1 <= len(request["endpoint"]) <= 500
        or not isinstance(request["apiKey"], str)
        or not 1 <= len(request["apiKey"]) <= 512
    ):

        raise TransportError(
            "INVALID_REQUEST"
        )

    result = read_catalogue(
        request["endpoint"],
        request["apiKey"],
        request["allowHttp"],
        operation,
        package_id=request.get("packageId")
    )

    result["connectionVerified"] = True

    return result


def process_request(raw):

    response_limit = MAX_RESPONSE

    try:

        if (
            not isinstance(raw, bytes)
            or not raw
            or len(raw) > MAX_REQUEST
        ):

            raise TransportError(
                "INVALID_REQUEST"
            )

        request = json.loads(raw)

        result = execute(request)
        if isinstance(request, dict) and request.get("operation") == "preflight":
            response_limit = MAX_PREFLIGHT_RESPONSE

    except TransportError as error:

        code = str(error)

        result = failure(
            code if code in SAFE_ERRORS
            else "CONNECTION_FAILED"
        )

    except (
        ValueError,
        TypeError,
        RecursionError
    ):

        result = failure(
            "INVALID_REQUEST"
        )

    except Exception:

        result = failure(
            "CONNECTION_FAILED"
        )

    response = json.dumps(
        result,
        separators=(",", ":")
    ).encode("utf-8")

    if len(response) > response_limit:

        response = json.dumps(
            failure("RESPONSE_TOO_LARGE")
        ).encode("utf-8")

    return response
