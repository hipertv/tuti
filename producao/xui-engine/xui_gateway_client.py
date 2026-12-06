"""Private client for the XUI Unix socket gateway."""

import json
import signal
import socket
import sys

SOCKET_PATH = "/run/gestor-xui-gateway.sock"

MAX_REQUEST = 8192
MAX_RESPONSE = 8192
MAX_PREFLIGHT_RESPONSE = 2097152
TIMEOUT = 30


def failure(code):

    return {
        "success": False,
        "connectionVerified": False,
        "code": code
    }


def deadline(signum, frame):

    raise TimeoutError()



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


def exchange_preflight(request):

    if (
        not isinstance(request, dict)
        or set(request) != {
            "operation",
            "endpoint",
            "apiKey",
            "allowHttp"
        }
        or request["operation"] != "preflight"
        or type(request["allowHttp"]) is not bool
        or not isinstance(request["endpoint"], str)
        or not isinstance(request["apiKey"], str)
        or not 1 <= len(request["endpoint"]) <= 500
        or not 1 <= len(request["apiKey"]) <= 512
    ):

        return failure("INVALID_REQUEST")

    raw = json.dumps(
        request,
        separators=(",", ":")
    ).encode()

    if len(raw) > MAX_REQUEST:

        return failure("INVALID_REQUEST")

    with socket.socket(
        socket.AF_UNIX,
        socket.SOCK_STREAM
    ) as client:

        client.settimeout(TIMEOUT)

        client.connect(SOCKET_PATH)

        client.sendall(raw)

        client.shutdown(socket.SHUT_WR)

        response = bytearray()

        while True:

            chunk = client.recv(4096)

            if not chunk:
                break

            response.extend(chunk)

            if len(response) > MAX_PREFLIGHT_RESPONSE:

                return failure(
                    "INVALID_GATEWAY_RESPONSE"
                )

    result = json.loads(response)

    if (
        not isinstance(result, dict)
        or type(result.get("success")) is not bool
        or type(
            result.get("connectionVerified")
        ) is not bool
        or not isinstance(result.get("code"), str)
    ):

        return failure(
            "INVALID_GATEWAY_RESPONSE"
        )

    if result["success"]:

        count = result.get("groupsCount")
        protocol = result.get("protocol")

        if (
            result["code"] != "XUI_HANDSHAKE_OK"
            or result["connectionVerified"] is not True
            or protocol not in ("http", "https")
            or type(count) is not int
            or not 1 <= count <= 500
        ):

            return failure(
                "INVALID_GATEWAY_RESPONSE"
            )

        return {
            "success": True,
            "connectionVerified": True,
            "code": "XUI_HANDSHAKE_OK",
            "protocol": protocol,
            "encryptedTransport": protocol == "https",
            "groupsCount": count,
            "groups": validated_groups(result, count)
        }

    code = result["code"]

    if (
        len(code) > 80
        or not code.isascii()
        or not all(
            c in "ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789_"
            for c in code
        )
    ):

        return failure("INVALID_GATEWAY_RESPONSE")

    return failure(code)


def exchange_catalogue(request):

    operation = request.get("operation")

    if operation not in (
        "packages",
        "bouquets",
        "package",
        "package_trial"
    ):

        return failure("OPERATION_NOT_ALLOWED")

    expected = {
        "operation",
        "endpoint",
        "apiKey",
        "allowHttp"
    }

    if operation in ("package", "package_trial"):

        expected.add("packageId")

    if (
        set(request) != expected
        or type(request["allowHttp"]) is not bool
        or not isinstance(request["endpoint"], str)
        or not 1 <= len(request["endpoint"]) <= 500
        or not isinstance(request["apiKey"], str)
        or not 1 <= len(request["apiKey"]) <= 512
    ):

        return failure("INVALID_REQUEST")

    if "packageId" in request:

        from xui_packages import identifier

        identifier(request["packageId"])

    raw = json.dumps(
        request,
        separators=(",", ":")
    ).encode("utf-8")

    if len(raw) > MAX_REQUEST:

        return failure("INVALID_REQUEST")

    with socket.socket(
        socket.AF_UNIX,
        socket.SOCK_STREAM
    ) as connection:

        connection.settimeout(TIMEOUT)

        connection.connect(SOCKET_PATH)

        connection.sendall(raw)

        connection.shutdown(socket.SHUT_WR)

        response = bytearray()

        while True:

            chunk = connection.recv(4096)

            if not chunk:
                break

            response.extend(chunk)

            if len(response) > MAX_RESPONSE:

                return failure(
                    "INVALID_GATEWAY_RESPONSE"
                )

    result = json.loads(response)

    if (
        not isinstance(result, dict)
        or type(result.get("success")) is not bool
        or type(result.get("connectionVerified")) is not bool
        or not isinstance(result.get("code"), str)
    ):

        return failure(
            "INVALID_GATEWAY_RESPONSE"
        )

    if not result["success"]:

        code = result["code"]

        if (
            not 1 <= len(code) <= 80
            or not code.isascii()
            or not all(
                c in "ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789_"
                for c in code
            )
        ):

            return failure(
                "INVALID_GATEWAY_RESPONSE"
            )

        return failure(code)

    records = result.get("records")
    count = result.get("count")

    if (
        result["code"] != "XUI_CATALOGUE_OK"
        or result["connectionVerified"] is not True
        or result.get("operation") != operation
        or not isinstance(records, list)
        or type(count) is not int
        or count != len(records)
        or count > 2000
    ):

        return failure(
            "INVALID_GATEWAY_RESPONSE"
        )

    from xui_packages import (
        identifier,
        safe_name,
        optional_number,
        optional_bool,
        optional_unit,
        bouquet_ids
    )

    clean = []
    seen = set()

    for row in records:

        if not isinstance(row, dict):

            return failure(
                "INVALID_GATEWAY_RESPONSE"
            )

        remote_id = identifier(row.get("id"))

        if remote_id in seen:

            return failure(
                "INVALID_GATEWAY_RESPONSE"
            )

        seen.add(remote_id)

        item = {
            "id": remote_id,
            "name": safe_name(row.get("name"))
        }

        if operation == "bouquets":

            item["adultContent"] = None

        else:

            item.update({

                "isTrial": optional_bool(
                    row.get("isTrial")
                ),

                "officialCredits": optional_number(
                    row.get("officialCredits")
                ),

                "officialDuration": optional_number(
                    row.get("officialDuration"),
                    integer=True
                ),

                "officialDurationUnit": optional_unit(
                    row.get("officialDurationUnit")
                ),

                "trialCredits": optional_number(
                    row.get("trialCredits")
                ),

                "trialDuration": optional_number(
                    row.get("trialDuration"),
                    integer=True
                ),

                "trialDurationUnit": optional_unit(
                    row.get("trialDurationUnit")
                ),

                "maxConnections": optional_number(
                    row.get("maxConnections"),
                    integer=True
                ),

                "bouquetIds": bouquet_ids(
                    row.get("bouquetIds")
                )

            })

        clean.append(item)

    if operation in ("package", "package_trial"):

        if (
            len(clean) != 1
            or clean[0]["id"] != identifier(
                request["packageId"]
            )
        ):

            return failure(
                "REMOTE_ID_MISMATCH"
            )

    return {
        "success": True,
        "connectionVerified": True,
        "code": "XUI_CATALOGUE_OK",
        "operation": operation,
        "count": len(clean),
        "records": clean
    }



def exchange_trial_capabilities(request):

    expected = {
        "operation",
        "endpoint",
        "apiKey",
        "allowHttp",
        "packageId",
        "durationSeconds",
        "connections"
    }

    if (
        not isinstance(request, dict)
        or set(request) != expected
        or request["operation"] != "trial_capabilities"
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

        return failure("INVALID_REQUEST")

    from xui_packages import identifier

    try:

        package_id = identifier(
            request["packageId"]
        )

    except Exception:

        return failure("INVALID_REMOTE_ID")

    raw = json.dumps(
        request,
        separators=(",", ":")
    ).encode("utf-8")

    if len(raw) > MAX_REQUEST:

        return failure("INVALID_REQUEST")

    with socket.socket(
        socket.AF_UNIX,
        socket.SOCK_STREAM
    ) as connection:

        connection.settimeout(TIMEOUT)

        connection.connect(SOCKET_PATH)

        connection.sendall(raw)

        connection.shutdown(socket.SHUT_WR)

        response = bytearray()

        while True:

            chunk = connection.recv(4096)

            if not chunk:
                break

            response.extend(chunk)

            if len(response) > MAX_RESPONSE:

                return failure(
                    "INVALID_GATEWAY_RESPONSE"
                )

    try:

        result = json.loads(response)

    except Exception:

        return failure(
            "INVALID_GATEWAY_RESPONSE"
        )

    if (
        not isinstance(result, dict)
        or type(result.get("success")) is not bool
        or type(result.get("connectionVerified")) is not bool
        or not isinstance(result.get("code"), str)
    ):

        return failure(
            "INVALID_GATEWAY_RESPONSE"
        )

    if result["success"] is not True:

        code = result["code"]

        if (
            not 1 <= len(code) <= 80
            or not code.isascii()
            or not all(
                c in "ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789_"
                for c in code
            )
        ):

            return failure(
                "INVALID_GATEWAY_RESPONSE"
            )

        return failure(code)

    if (
        result["code"] != "TRIAL_CAPABILITIES_READ"
        or result["connectionVerified"] is not True
        or result.get("creationVerified") is not False
    ):

        return failure(
            "INVALID_GATEWAY_RESPONSE"
        )

    account = result.get("account")

    package = result.get("package")

    if (
        not isinstance(account, dict)
        or not isinstance(package, dict)
        or account.get("accountReadVerified") is not True
        or account.get("creationVerified") is not False
        or account.get("customDurationVerified") is not False
        or package.get("packageReadVerified") is not True
        or package.get("creationVerified") is not False
        or package.get("customDurationVerified") is not False
        or package.get("packageId") != package_id
        or package.get("requestedDurationSeconds")
            != request["durationSeconds"]
        or package.get("requestedConnections")
            != request["connections"]
    ):

        return failure(
            "INVALID_GATEWAY_RESPONSE"
        )

    for key in (
        "trialPermissionHint",
        "linePermissionHint",
        "customDurationHint"
    ):

        if account.get(key) is not None and type(
            account.get(key)
        ) is not bool:

            return failure(
                "INVALID_GATEWAY_RESPONSE"
            )

    credits = account.get("credits")

    if credits is not None:

        from decimal import Decimal, InvalidOperation

        if (
            not isinstance(credits, str)
            or not 1 <= len(credits) <= 40
        ):

            return failure(
                "INVALID_GATEWAY_RESPONSE"
            )

        try:

            number = Decimal(credits)

            if (
                not number.is_finite()
                or number < 0
                or number > 1000000000
                or abs(number.as_tuple().exponent) > 8
            ):

                return failure(
                    "INVALID_GATEWAY_RESPONSE"
                )

        except InvalidOperation:

            return failure(
                "INVALID_GATEWAY_RESPONSE"
            )

    for key in (
        "standardTrialCandidate",
        "freeTrialConfirmed"
    ):

        if type(package.get(key)) is not bool:

            return failure(
                "INVALID_GATEWAY_RESPONSE"
            )

    if package.get("packageTrial") is not None and type(
        package.get("packageTrial")
    ) is not bool:

        return failure(
            "INVALID_GATEWAY_RESPONSE"
        )

    for key in (
        "remoteTrialDurationSeconds",
        "remoteConnections"
    ):

        value = package.get(key)

        if value is not None and (
            type(value) is not int
            or value < 0
        ):

            return failure(
                "INVALID_GATEWAY_RESPONSE"
            )

    reasons = package.get("blockingReasons")

    allowed_reasons = {
        "PACKAGE_TRIAL_NOT_CONFIRMED",
        "PACKAGE_DURATION_MISMATCH",
        "PACKAGE_CONNECTIONS_MISMATCH",
        "PACKAGE_COST_NOT_CONFIRMED"
    }

    if (
        not isinstance(reasons, list)
        or len(reasons) > 4
        or any(
            not isinstance(item, str)
            or item not in allowed_reasons
            for item in reasons
        )
    ):

        return failure(
            "INVALID_GATEWAY_RESPONSE"
        )

    return {
        "success": True,
        "connectionVerified": True,
        "code": "TRIAL_CAPABILITIES_READ",
        "creationVerified": False,
        "account": {
            key: account.get(key)
            for key in (
                "accountReadVerified",
                "credits",
                "trialPermissionHint",
                "linePermissionHint",
                "customDurationHint",
                "customDurationVerified",
                "creationVerified"
            )
        },
        "package": {
            key: package.get(key)
            for key in (
                "packageId",
                "packageReadVerified",
                "requestedDurationSeconds",
                "remoteTrialDurationSeconds",
                "requestedConnections",
                "remoteConnections",
                "packageTrial",
                "freeTrialConfirmed",
                "standardTrialCandidate",
                "customDurationVerified",
                "creationVerified",
                "blockingReasons"
            )
        }
    }



def exchange_trial_create(request):

    import re

    expected = {
        "operation",
        "endpoint",
        "apiKey",
        "allowHttp",
        "packageId",
        "durationSeconds",
        "connections",
        "username",
        "password"
    }

    if (
        not isinstance(request, dict)
        or set(request) != expected
        or request.get("operation") != "trial_create"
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

        return failure("INVALID_REQUEST")

    from xui_packages import identifier

    from xui_trial_transport import (
        validate_credentials
    )

    try:

        identifier(request["packageId"])

        validate_credentials(
            request["username"],
            request["password"]
        )

    except Exception:

        return failure("INVALID_REQUEST")

    raw = json.dumps(
        request,
        separators=(",", ":")
    ).encode("utf-8")

    if len(raw) > MAX_REQUEST:

        return failure("INVALID_REQUEST")

    unknown = {
        "success": False,
        "connectionVerified": False,
        "code": "TRIAL_OUTCOME_UNKNOWN",
        "dispatchState": "uncertain"
    }

    try:

        with socket.socket(
            socket.AF_UNIX,
            socket.SOCK_STREAM
        ) as connection:

            connection.settimeout(TIMEOUT)

            connection.connect(SOCKET_PATH)

            connection.sendall(raw)

            connection.shutdown(socket.SHUT_WR)

            response = bytearray()

            while True:

                chunk = connection.recv(4096)

                if not chunk:
                    break

                response.extend(chunk)

                if len(response) > MAX_RESPONSE:

                    return unknown

        result = json.loads(response)

        if (
            not isinstance(result, dict)
            or result.get("success") is not False
            or result.get("connectionVerified") is not True
        ):

            return unknown

        code = result.get("code")

        state = result.get("dispatchState")

        if state == "not_sent":

            if code not in (
                "TRIAL_PACKAGE_INCOMPATIBLE",
                "TRIAL_PERMISSION_DENIED",
                "TRIAL_CREDIT_COST_NOT_VERIFIED"
            ):

                return unknown

            clean = {
                "success": False,
                "connectionVerified": True,
                "code": code,
                "dispatchState": state
            }

            reasons = result.get(
                "blockingReasons", []
            )

            allowed = {
                "PACKAGE_TRIAL_NOT_CONFIRMED",
                "PACKAGE_DURATION_MISMATCH",
                "PACKAGE_CONNECTIONS_MISMATCH",
                "PACKAGE_COST_NOT_CONFIRMED"
            }

            if (
                not isinstance(reasons, list)
                or len(reasons) > 4
                or any(
                    not isinstance(item, str)
                    or item not in allowed
                    for item in reasons
                )
            ):

                return unknown

            clean["blockingReasons"] = reasons

            return clean

        if state != "uncertain":

            return unknown

        if code == "TRIAL_OUTCOME_UNKNOWN":

            return unknown

        if code != "TRIAL_RECONCILIATION_REQUIRED":

            return unknown

        remote_id = result.get("remoteLineId")

        if (
            not isinstance(remote_id, str)
            or not re.fullmatch(
                r"[1-9][0-9]{0,9}",
                remote_id
            )
        ):

            return unknown

        return {
            "success": False,
            "connectionVerified": True,
            "code": code,
            "dispatchState": "uncertain",
            "remoteLineId": remote_id
        }

    except Exception:

        return unknown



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



def exchange_trial_confirm(request):

    import time

    from xui_packages import identifier

    try:

        validate_trial_confirmation(request)

    except Exception:

        return failure("INVALID_REQUEST")

    raw = json.dumps(
        request,
        separators=(",", ":")
    ).encode("utf-8")

    if len(raw) > MAX_REQUEST:

        return failure("INVALID_REQUEST")

    try:

        with socket.socket(
            socket.AF_UNIX,
            socket.SOCK_STREAM
        ) as connection:

            connection.settimeout(TIMEOUT)

            connection.connect(SOCKET_PATH)

            connection.sendall(raw)

            connection.shutdown(socket.SHUT_WR)

            response = bytearray()

            while True:

                chunk = connection.recv(4096)

                if not chunk:
                    break

                response.extend(chunk)

                if len(response) > MAX_RESPONSE:

                    return failure(
                        "TRIAL_RECONCILIATION_REQUIRED"
                    )

        result = json.loads(response)

        if (
            not isinstance(result, dict)
            or result.get("success") is not True
            or result.get("connectionVerified")
                is not True
            or result.get("code")
                != "TRIAL_LINE_CONFIRMED"
            or result.get("remoteLineId")
                != identifier(
                    request["remoteLineId"]
                )
            or type(result.get("connections"))
                is not int
            or result["connections"]
                != request["connections"]
            or type(result.get("expiresAt"))
                is not int
            or result["expiresAt"]
                <= int(time.time())
            or abs(
                result["expiresAt"]
                - request["startedAt"]
                - request["durationSeconds"]
            ) > 120
        ):

            return failure(
                "TRIAL_RECONCILIATION_REQUIRED"
            )

        return {
            "success": True,
            "connectionVerified": True,
            "code": "TRIAL_LINE_CONFIRMED",
            "remoteLineId": result["remoteLineId"],
            "expiresAt": result["expiresAt"],
            "connections": result["connections"]
        }

    except Exception:

        return failure(
            "TRIAL_RECONCILIATION_REQUIRED"
        )


def exchange_trial_cat146_preflight(request):

    from xui_packages import identifier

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

    if (
        not isinstance(request, dict)
        or set(request) != expected
        or request.get("operation")
            != "trial_cat146_preflight"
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

        return failure("INVALID_REQUEST")

    try:

        package_id = identifier(
            request["packageId"]
        )

        raw = json.dumps(
            request,
            separators=(",", ":")
        ).encode("utf-8")

        if len(raw) > MAX_REQUEST:

            return failure("INVALID_REQUEST")

        with socket.socket(
            socket.AF_UNIX,
            socket.SOCK_STREAM
        ) as connection:

            connection.settimeout(TIMEOUT)

            connection.connect(SOCKET_PATH)

            connection.sendall(raw)

            connection.shutdown(socket.SHUT_WR)

            response = bytearray()

            while True:

                chunk = connection.recv(4096)

                if not chunk:
                    break

                response.extend(chunk)

                if len(response) > MAX_RESPONSE:

                    return failure(
                        "INVALID_GATEWAY_RESPONSE"
                    )

        result = json.loads(response)

        if not isinstance(result, dict):

            return failure(
                "INVALID_GATEWAY_RESPONSE"
            )

        if result.get("success") is not True:

            code = result.get("code", "")

            if (
                isinstance(code, str)
                and 1 <= len(code) <= 80
                and code.isascii()
                and all(
                    c in "ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789_"
                    for c in code
                )
            ):

                return failure(code)

            return failure(
                "CAT146_PREFLIGHT_FAILED"
            )

        if (
            result.get("code")
                != "TRIAL_CAT146_PREFLIGHT_READ"
            or result.get("connectionVerified") is not True
            or result.get("packageId") != package_id
            or result.get("ownerReadVerified") is not True
            or result.get("packageReadVerified") is not True
            or result.get("creationVerified") is not False
            or result.get("customAuthorizationVerified") is not False
            or result.get("writeEnabled") is not False
            or result.get("outputs") != [1, 2, 3]
            or type(result.get("bouquetCount")) is not int
            or not 1 <= result["bouquetCount"] <= 256
            or type(result.get("requestedDurationSeconds")) is not int
            or result["requestedDurationSeconds"]
                != request["durationSeconds"]
            or type(result.get("requestedConnections")) is not int
            or result["requestedConnections"]
                != request["connections"]
        ):

            return failure(
                "INVALID_GATEWAY_RESPONSE"
            )

        for key in (
            "timezoneValid",
            "zeroTrialCreditsReported",
            "preconditionsSatisfied"
        ):

            if type(result.get(key)) is not bool:

                return failure(
                    "INVALID_GATEWAY_RESPONSE"
                )

        allowed = {
            "ACCOUNT_NOT_VERIFIED",
            "TRIAL_PERMISSION_DENIED",
            "TRIAL_COST_NOT_VERIFIED",
            "PACKAGE_CONNECTIONS_MISMATCH",
            "SERVER_TIMEZONE_REQUIRED",
            "PACKAGE_BOUQUETS_REQUIRED",
            "PACKAGE_OUTPUTS_NOT_AUTHORIZED"
        }

        reasons = result.get(
            "blockingReasons"
        )

        if (
            not isinstance(reasons, list)
            or len(reasons) > len(allowed)
            or any(
                not isinstance(item, str)
                or item not in allowed
                for item in reasons
            )
            or result["preconditionsSatisfied"]
                != (len(reasons) == 0)
        ):

            return failure(
                "INVALID_GATEWAY_RESPONSE"
            )

        if (
            not result["timezoneValid"]
            and "SERVER_TIMEZONE_REQUIRED" not in reasons
        ):

            return failure(
                "INVALID_GATEWAY_RESPONSE"
            )

        if (
            not result["zeroTrialCreditsReported"]
            and "TRIAL_COST_NOT_VERIFIED" not in reasons
        ):

            return failure(
                "INVALID_GATEWAY_RESPONSE"
            )

        fields = (
            "success",
            "connectionVerified",
            "code",
            "packageId",
            "ownerReadVerified",
            "packageReadVerified",
            "bouquetCount",
            "outputs",
            "timezoneValid",
            "zeroTrialCreditsReported",
            "requestedDurationSeconds",
            "requestedConnections",
            "preconditionsSatisfied",
            "creationVerified",
            "customAuthorizationVerified",
            "writeEnabled",
            "blockingReasons"
        )

        return {
            key: result[key]
            for key in fields
        }

    except Exception:

        return failure(
            "CAT146_PREFLIGHT_FAILED"
        )



def exchange_trial_cat146_prepare(request):

    import time
    from zoneinfo import ZoneInfo
    from xui_packages import identifier
    from xui_trial_transport import validate_credentials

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
        or request.get("operation") != "trial_cat146_prepare"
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
        return failure("INVALID_REQUEST")

    try:

        package_id = identifier(
            request["packageId"]
        )

        validate_credentials(
            request["username"],
            request["password"]
        )

        ZoneInfo(request["timezone"])

        raw = json.dumps(
            request,
            separators=(",", ":")
        ).encode("utf-8")

        if len(raw) > MAX_REQUEST:
            return failure("INVALID_REQUEST")

        with socket.socket(
            socket.AF_UNIX,
            socket.SOCK_STREAM
        ) as connection:

            connection.settimeout(TIMEOUT)
            connection.connect(SOCKET_PATH)
            connection.sendall(raw)
            connection.shutdown(socket.SHUT_WR)

            response = bytearray()

            while True:

                chunk = connection.recv(4096)

                if not chunk:
                    break

                response.extend(chunk)

                if len(response) > MAX_RESPONSE:
                    return failure(
                        "INVALID_GATEWAY_RESPONSE"
                    )

        result = json.loads(response)

        if not isinstance(result, dict):
            return failure(
                "INVALID_GATEWAY_RESPONSE"
            )

        if result.get("success") is not True:

            code = result.get("code", "")

            if (
                isinstance(code, str)
                and 1 <= len(code) <= 80
                and code.isascii()
                and all(
                    c in "ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789_"
                    for c in code
                )
            ):
                return failure(code)

            return failure(
                "CAT146_PREPARATION_FAILED"
            )

        if (
            result.get("code") != "CAT146_CONTRACT_PREPARED"
            or result.get("connectionVerified") is not True
            or result.get("writeEnabled") is not False
            or result.get("creationVerified") is not False
        ):
            return failure(
                "INVALID_GATEWAY_RESPONSE"
            )

        snapshot = result.get("snapshot")

        fields = {
            "ownerId",
            "packageId",
            "bouquets",
            "outputs",
            "connections",
            "expectedExpiry",
            "timezone"
        }

        if (
            not isinstance(snapshot, dict)
            or set(snapshot) != fields
        ):
            return failure(
                "INVALID_CAT146_SNAPSHOT"
            )

        owner_id = identifier(
            snapshot["ownerId"]
        )

        if (
            snapshot["packageId"] != package_id
            or type(snapshot["connections"]) is not int
            or snapshot["connections"] != request["connections"]
            or type(snapshot["expectedExpiry"]) is not int
            or snapshot["expectedExpiry"] !=
                request["startedAt"] + request["durationSeconds"]
            or snapshot["timezone"] != request["timezone"]
            or snapshot["outputs"] != [1, 2, 3]
            or any(
                type(value) is not int
                for value in snapshot["outputs"]
            )
        ):
            return failure(
                "CAT146_SNAPSHOT_MISMATCH"
            )

        bouquets = snapshot["bouquets"]

        if (
            not isinstance(bouquets, list)
            or not 1 <= len(bouquets) <= 256
            or any(
                type(value) is not int
                or not 1 <= value <= 2147483647
                for value in bouquets
            )
            or bouquets != sorted(set(bouquets))
        ):
            return failure(
                "INVALID_CAT146_BOUQUETS"
            )

        return {
            "success": True,
            "code": "CAT146_CONTRACT_PREPARED",
            "connectionVerified": True,
            "writeEnabled": False,
            "creationVerified": False,
            "snapshot": {
                "ownerId": owner_id,
                "packageId": package_id,
                "bouquets": bouquets,
                "outputs": [1, 2, 3],
                "connections": snapshot["connections"],
                "expectedExpiry": snapshot["expectedExpiry"],
                "timezone": snapshot["timezone"]
            }
        }

    except Exception:

        return failure(
            "CAT146_PREPARATION_FAILED"
        )



def exchange_trial_cat146_confirm(request):

    import time

    from xui_packages import identifier

    from xui_trial_transport import (
        validate_credentials
    )

    from xui_trial_cat146_reconcile import (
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
        or request.get("operation") !=
            "trial_cat146_confirm"
        or type(request["allowHttp"]) is not bool
        or not isinstance(request["endpoint"], str)
        or not 1 <= len(request["endpoint"]) <= 500
        or not isinstance(request["apiKey"], str)
        or not 1 <= len(request["apiKey"]) <= 512
    ):
        return failure("INVALID_REQUEST")

    try:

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

        raw = json.dumps(
            request,
            separators=(",", ":")
        ).encode("utf-8")

        if len(raw) > MAX_REQUEST:
            return failure("INVALID_REQUEST")

        with socket.socket(
            socket.AF_UNIX,
            socket.SOCK_STREAM
        ) as connection:

            connection.settimeout(TIMEOUT)

            connection.connect(SOCKET_PATH)

            connection.sendall(raw)

            connection.shutdown(socket.SHUT_WR)

            response = bytearray()

            while True:

                chunk = connection.recv(4096)

                if not chunk:
                    break

                response.extend(chunk)

                if len(response) > MAX_RESPONSE:
                    return failure(
                        "INVALID_GATEWAY_RESPONSE"
                    )

        result = json.loads(response)

        if (
            not isinstance(result, dict)
            or result.get("success") is not True
            or result.get("code") !=
                "TRIAL_CAT146_CONFIRMED"
            or result.get("connectionVerified")
                is not True
            or result.get("remoteLineId") != remote_id
            or type(result.get("connections")) is not int
            or result["connections"] !=
                snapshot["connections"]
            or type(result.get("expiresAt")) is not int
            or result["expiresAt"] <= int(time.time())
            or abs(
                result["expiresAt"] -
                snapshot["expectedExpiry"]
            ) > 120
        ):

            return failure(
                "TRIAL_RECONCILIATION_REQUIRED"
            )

        for key in (
            "ownerVerified",
            "packageVerified",
            "bouquetsVerified",
            "outputsVerified"
        ):

            if result.get(key) is not True:

                return failure(
                    "TRIAL_RECONCILIATION_REQUIRED"
                )

        return {
            "success": True,
            "code": "TRIAL_CAT146_CONFIRMED",
            "connectionVerified": True,
            "remoteLineId": remote_id,
            "expiresAt": result["expiresAt"],
            "connections": result["connections"],
            "ownerVerified": True,
            "packageVerified": True,
            "bouquetsVerified": True,
            "outputsVerified": True
        }

    except Exception:

        return failure(
            "TRIAL_RECONCILIATION_REQUIRED"
        )



def exchange_trial_cat146_dispatch(request):

    import time

    from xui_packages import identifier

    from xui_trial_transport import (
        validate_credentials
    )

    from xui_trial_cat146_reconcile import (
        validate_snapshot
    )

    from xui_trial_dispatch_guard import (
        validate_request_id
    )

    from xui_trial_reservation_auth import (
        valid_digest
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

        return rejected("INVALID_REQUEST")

    try:

        request_id = validate_request_id(
            request["requestId"]
        )

        package_id = identifier(
            request["packageId"]
        )

        validate_credentials(
            request["username"],
            request["password"]
        )

        snapshot = validate_snapshot(
            request["snapshot"]
        )

        if (
            snapshot["packageId"] != package_id
            or snapshot["connections"] !=
                request["connections"]
            or snapshot["timezone"] !=
                request["timezone"]
            or snapshot["expectedExpiry"] !=
                request["startedAt"] +
                request["durationSeconds"]
        ):

            return rejected(
                "CAT146_SNAPSHOT_MISMATCH"
            )

        auth = request["authorization"]

        if (
            not isinstance(auth, dict)
            or set(auth) != {
                "version",
                "requestId",
                "contractDigest",
                "issuedAt",
                "expiresAt",
                "signature"
            }
            or type(auth["version"]) is not int
            or auth["version"] != 1
            or auth["requestId"] != request_id
            or not valid_digest(auth["signature"])
            or not valid_digest(auth["contractDigest"])
            or type(auth["issuedAt"]) is not int
            or type(auth["expiresAt"]) is not int
            or not 1 <=
                auth["expiresAt"] -
                auth["issuedAt"] <= 120
            or auth["expiresAt"] <= int(time.time())
            or auth["issuedAt"] > int(time.time()) + 5
        ):

            return rejected(
                "CAT146_RESERVATION_NOT_AUTHORIZED"
            )

        raw = json.dumps(
            request,
            separators=(",", ":"),
            allow_nan=False
        ).encode("utf-8")

        if len(raw) > MAX_REQUEST:

            return rejected("INVALID_REQUEST")

    except Exception:

        return rejected("INVALID_REQUEST")

    # From this point onward, any transport failure
    # is treated conservatively as uncertain.

    try:

        with socket.socket(
            socket.AF_UNIX,
            socket.SOCK_STREAM
        ) as connection:

            connection.settimeout(TIMEOUT)

            connection.connect(SOCKET_PATH)

            connection.sendall(raw)

            connection.shutdown(socket.SHUT_WR)

            response = bytearray()

            while True:

                chunk = connection.recv(4096)

                if not chunk:
                    break

                response.extend(chunk)

                if len(response) > MAX_RESPONSE:

                    return uncertain()

        result = json.loads(response)

        if (
            not isinstance(result, dict)
            or result.get("success") is not False
        ):

            return uncertain()

        state = result.get("dispatchState")

        if state == "not_sent":

            allowed = {
                "INVALID_REQUEST",
                "CAT146_AUTHORIZATION_REQUIRED",
                "CAT146_RESERVATION_REQUIRED",
                "CAT146_RESERVATION_NOT_AUTHORIZED",
                "CAT146_SNAPSHOT_MISMATCH",
                "CAT146_SNAPSHOT_REQUIRED",
                "CAT146_PRECONDITION_FAILED",
                "CAT146_CONTRACT_EXPIRED",
                "CAT146_CONNECTION_FAILED",
                "CAT146_DISPATCH_STATE_UNAVAILABLE"
            }

            code = result.get("code")

            if (
                isinstance(code, str)
                and code in allowed
                and not result.get("remoteLineId")
            ):

                return rejected(code)

            return uncertain()

        if state != "uncertain":

            return uncertain()

        safe = uncertain()

        remote_id = result.get("remoteLineId")

        if isinstance(remote_id, str) and remote_id:

            try:

                if identifier(remote_id) == remote_id:

                    safe["remoteLineId"] = remote_id

            except Exception:

                pass

        return safe

    except Exception:

        return uncertain()



def exchange_cat146_reserved_dispatch(request):

    from xui_trial_reservation_issuer import (
        issue_for_reservation
    )

    def rejected():

        return {
            "success": False,
            "code": "CAT146_RESERVATION_NOT_AUTHORIZED",
            "dispatchState": "not_sent"
        }

    def uncertain():

        return {
            "success": False,
            "code": "TRIAL_RECONCILIATION_REQUIRED",
            "dispatchState": "uncertain"
        }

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

    if (
        not isinstance(request, dict)
        or set(request) != expected
        or request.get("operation") !=
            "trial_cat146_dispatch"
    ):

        return rejected()

    try:

        issued = issue_for_reservation(
            request
        )

        if (
            not isinstance(issued, dict)
            or issued.get("success") is not True
            or issued.get("code") !=
                "CAT146_AUTHORIZATION_ISSUED"
            or not isinstance(
                issued.get("authorization"),
                dict
            )
        ):

            return rejected()

        signed_request = {
            **request,
            "authorization":
                issued["authorization"]
        }

    except Exception:

        return rejected()

    try:

        return exchange_trial_cat146_dispatch(
            signed_request
        )

    except Exception:

        return uncertain()




def exchange_renewal_read(request):

    import re

    from zoneinfo import ZoneInfo

    from xui_renewal_contract import (
        positive_id,
        normalized_ids
    )

    from xui_trial_transport import (
        validate_credentials
    )

    required = {
        "operation",
        "endpoint",
        "apiKey",
        "allowHttp",
        "remoteLineId",
        "ownerId",
        "username",
        "password",
        "timezone"
    }

    try:

        if (
            not isinstance(request, dict)
            or set(request) != required
            or request["operation"] != "renewal_read"
            or type(request["allowHttp"]) is not bool
            or not isinstance(request["endpoint"], str)
            or not 1 <= len(request["endpoint"]) <= 500
            or not isinstance(request["apiKey"], str)
            or not 1 <= len(request["apiKey"]) <= 512
            or not isinstance(request["timezone"], str)
            or not 1 <= len(request["timezone"]) <= 100
        ):

            return failure("INVALID_REQUEST")

        remote_id = positive_id(
            request["remoteLineId"]
        )

        owner_id = positive_id(
            request["ownerId"]
        )

        ZoneInfo(request["timezone"])

        validate_credentials(
            request["username"],
            request["password"]
        )

        raw = json.dumps(
            request,
            separators=(",", ":")
        ).encode("utf-8")

        if len(raw) > MAX_REQUEST:

            return failure("INVALID_REQUEST")

        with socket.socket(
            socket.AF_UNIX,
            socket.SOCK_STREAM
        ) as connection:

            connection.settimeout(TIMEOUT)

            connection.connect(SOCKET_PATH)

            connection.sendall(raw)

            connection.shutdown(socket.SHUT_WR)

            response = bytearray()

            while True:

                chunk = connection.recv(4096)

                if not chunk:
                    break

                response.extend(chunk)

                if len(response) > MAX_RESPONSE:

                    return failure(
                        "INVALID_GATEWAY_RESPONSE"
                    )

        result = json.loads(response)

        if not isinstance(result, dict):

            return failure(
                "INVALID_GATEWAY_RESPONSE"
            )

        if result.get("success") is not True:

            code = result.get("code")

            if (
                isinstance(code, str)
                and re.fullmatch(
                    r"[A-Z0-9_]{1,80}",
                    code
                )
            ):

                return failure(code)

            return failure("XUI_RENEWAL_READ_FAILED")

        if (
            result.get("code") != "XUI_RENEWAL_READ_OK"
            or result.get("connectionVerified") is not True
            or result.get("credentialsVerified") is not True
            or result.get("writeEnabled") is not False
            or result.get("remoteLineId") != remote_id
            or result.get("ownerId") != owner_id
            or type(result.get("expiresAt")) is not int
            or not 1 <= result["expiresAt"] <= 4102444800
            or type(result.get("connections")) is not int
            or not 1 <= result["connections"] <= 1000
        ):

            return failure(
                "INVALID_GATEWAY_RESPONSE"
            )

        for field in (
            "isTrial",
            "enabled",
            "adminEnabled"
        ):

            if type(result.get(field)) is not bool:

                return failure(
                    "INVALID_GATEWAY_RESPONSE"
                )

        return {
            "success": True,
            "code": "XUI_RENEWAL_READ_OK",
            "connectionVerified": True,
            "credentialsVerified": True,
            "writeEnabled": False,
            "remoteLineId": remote_id,
            "ownerId": owner_id,
            "packageId": positive_id(
                result["packageId"]
            ),
            "expiresAt": result["expiresAt"],
            "connections": result["connections"],
            "isTrial": result["isTrial"],
            "enabled": result["enabled"],
            "adminEnabled": result["adminEnabled"],
            "bouquets": normalized_ids(
                result["bouquets"]
            ),
            "outputs": normalized_ids(
                result["outputs"]
            )
        }

    except Exception:

        return failure(
            "XUI_RENEWAL_READ_FAILED"
        )



def exchange_renewal_preview(request):

    import re

    from xui_renewal_gateway import validate_request

    try:

        operation = validate_request(request)

        if operation != "renewal_preview":

            return failure(
                "RENEWAL_DISPATCH_NOT_RELEASED"
            )

        raw = json.dumps(
            request,
            separators=(",", ":")
        ).encode("utf-8")

        if len(raw) > MAX_REQUEST:

            return failure("INVALID_REQUEST")

        with socket.socket(
            socket.AF_UNIX,
            socket.SOCK_STREAM
        ) as connection:

            connection.settimeout(TIMEOUT)

            connection.connect(SOCKET_PATH)

            connection.sendall(raw)

            connection.shutdown(socket.SHUT_WR)

            response = bytearray()

            while True:

                chunk = connection.recv(4096)

                if not chunk:
                    break

                response.extend(chunk)

                if len(response) > MAX_RESPONSE:

                    return failure(
                        "INVALID_GATEWAY_RESPONSE"
                    )

        result = json.loads(response)

        if not isinstance(result, dict):

            return failure(
                "INVALID_GATEWAY_RESPONSE"
            )

        if result.get("success") is not True:

            return failure(
                "RENEWAL_PREVIEW_FAILED"
            )

        binding = request["binding"]

        if (
            result.get("code") !=
                "RENEWAL_PREVIEW_READY"
            or result.get("connectionVerified") is not True
            or result.get("writeEnabled") is not False
            or result.get("renewalVerified") is not False
            or result.get("remoteLineId") !=
                binding["remoteLineId"]
            or result.get("packageId") !=
                binding["packageId"]
            or result.get("previousExpiry") !=
                binding["previousExpiry"]
            or result.get("connections") !=
                binding["connections"]
            or result.get("baseEpoch") !=
                request["baseEpoch"]
            or result.get("expiryFormat") !=
                binding["expiryFormat"]
            or type(result.get("expectedExpiry")) is not int
            or result["expectedExpiry"] <=
                binding["previousExpiry"]
            or not isinstance(
                result.get("contractHash"), str
            )
            or not re.fullmatch(
                r"[a-f0-9]{64}",
                result["contractHash"]
            )
        ):

            return failure(
                "INVALID_GATEWAY_RESPONSE"
            )

        fields = (
            "success",
            "code",
            "connectionVerified",
            "remoteLineId",
            "packageId",
            "previousExpiry",
            "expectedExpiry",
            "previousLocalDate",
            "newLocalDate",
            "connections",
            "bouquets",
            "outputs",
            "baseEpoch",
            "contractHash",
            "expiryFormat",
            "writeEnabled",
            "renewalVerified"
        )

        return {
            field: result[field]
            for field in fields
        }

    except Exception:

        return failure(
            "RENEWAL_PREVIEW_FAILED"
        )


def exchange(request):

    if not isinstance(request, dict):

        return failure("INVALID_REQUEST")

    if request.get("operation") == "renewal_preview":

        return exchange_renewal_preview(request)

    if request.get("operation") == "renewal_dispatch":

        return failure("RENEWAL_DISPATCH_NOT_RELEASED")


    if request.get("operation") == "renewal_read":

        return exchange_renewal_read(request)


    if request.get("operation") == "trial_cat146_dispatch":

        return exchange_cat146_reserved_dispatch(request)


    if request.get("operation") == "trial_cat146_confirm":

        return exchange_trial_cat146_confirm(request)


    if request.get("operation") == "trial_cat146_prepare":

        return exchange_trial_cat146_prepare(request)


    if request.get("operation") == "trial_cat146_preflight":

        return exchange_trial_cat146_preflight(request)


    if request.get("operation") == "trial_confirm":

        return exchange_trial_confirm(request)

    if request.get("operation") == "trial_create":

        return exchange_trial_create(request)

    if request.get("operation") == "trial_capabilities":

        return exchange_trial_capabilities(request)


    if request.get("operation") == "preflight":

        return exchange_preflight(request)

    return exchange_catalogue(request)


def main():

    signal.signal(
        signal.SIGALRM,
        deadline
    )

    signal.alarm(TIMEOUT)

    try:

        if len(sys.argv) != 1:

            result = failure("INVALID_REQUEST")

        else:

            raw = sys.stdin.buffer.read(
                MAX_REQUEST + 1
            )

            if not raw or len(raw) > MAX_REQUEST:

                result = failure("INVALID_REQUEST")

            else:

                result = exchange(
                    json.loads(raw)
                )

    except TimeoutError:

        result = failure("EXECUTION_TIMEOUT")

    except (
        ValueError,
        TypeError,
        RecursionError
    ):

        result = failure("INVALID_REQUEST")

    except OSError:

        result = failure("GATEWAY_UNAVAILABLE")

    except Exception:

        result = failure("CONNECTION_FAILED")

    finally:

        signal.alarm(0)

    print(json.dumps(
        result,
        separators=(",", ":")
    ))


if __name__ == "__main__":

    main()
