"""Read-only discovery of native trial capabilities."""

from decimal import Decimal, InvalidOperation

from xui_compat import XuiClient, api_status
from xui_packages import (
    normalized_catalogue,
    identifier,
    optional_bool
)

from xui_transport import TransportError


def unwrap_account(payload):

    api_status(payload)

    if not isinstance(payload, dict):

        raise TransportError(
            "INVALID_ACCOUNT_RESPONSE"
        )

    row = payload

    for _ in range(4):

        nested = None

        for field in (
            "data",
            "user_info",
            "user",
            "account"
        ):

            value = row.get(field)

            if isinstance(value, dict):

                nested = value
                break

        if nested is None:
            break

        row = nested

    return row


def read_boolean(row, fields):

    values = []

    for field in fields:

        if field not in row:
            continue

        try:

            value = optional_bool(
                row[field]
            )

        except TransportError:

            return None

        if value is not None:

            values.append(value)

    if not values:

        return None

    if len(set(values)) != 1:

        return None

    return values[0]


def read_credits(row):

    raw = row.get("credits")

    if type(raw) not in (
        int, float, str
    ):

        return None

    raw = str(raw)

    if len(raw) > 40:

        return None

    try:

        value = Decimal(raw)

    except InvalidOperation:

        return None

    if (
        not value.is_finite()
        or value < 0
        or value > 1000000000
        or abs(value.as_tuple().exponent) > 8
    ):

        return None

    return format(value, "f")


def assess_account(payload):

    row = unwrap_account(payload)

    return {

        "accountReadVerified": True,

        "credits": read_credits(row),

        "trialPermissionHint": read_boolean(
            row,
            (
                "can_create_trial",
                "can_create_trials",
                "allow_trials"
            )
        ),

        "linePermissionHint": read_boolean(
            row,
            (
                "can_create_line",
                "can_create_lines"
            )
        ),

        "customDurationHint": read_boolean(
            row,
            (
                "allow_custom_duration",
                "can_set_expiry"
            )
        ),

        "customDurationVerified": False,

        "creationVerified": False

    }


def assess_package(
    package,
    duration_seconds,
    connections
):

    if (
        type(duration_seconds) is not int
        or duration_seconds < 60
        or duration_seconds > 604800
        or type(connections) is not int
        or not 1 <= connections <= 1000
    ):

        raise TransportError(
            "INVALID_TRIAL_CONFIGURATION"
        )

    remote_id = identifier(
        package.get("id")
    )

    units = {

        "minutes": 60,

        "hours": 3600,

        "days": 86400

    }

    duration = package.get(
        "trialDuration"
    )

    unit = package.get(
        "trialDurationUnit"
    )

    remote_seconds = None

    if (
        type(duration) is int
        and duration > 0
        and unit in units
    ):

        remote_seconds = (
            duration * units[unit]
        )

    reasons = []

    if package.get("isTrial") is not True:

        reasons.append(
            "PACKAGE_TRIAL_NOT_CONFIRMED"
        )

    if remote_seconds != duration_seconds:

        reasons.append(
            "PACKAGE_DURATION_MISMATCH"
        )

    if package.get("maxConnections") != connections:

        reasons.append(
            "PACKAGE_CONNECTIONS_MISMATCH"
        )

    raw = package.get("trialCredits")

    free = False

    if (
        type(raw) in (str, int, float)
        and len(str(raw)) <= 40
    ):

        try:

            value = Decimal(str(raw))

            free = (
                value.is_finite()
                and value == 0
            )

        except InvalidOperation:

            pass

    if not free:

        reasons.append(
            "PACKAGE_COST_NOT_CONFIRMED"
        )

    return {

        "packageId": remote_id,

        "packageReadVerified": True,

        "requestedDurationSeconds":
            duration_seconds,

        "remoteTrialDurationSeconds":
            remote_seconds,

        "requestedConnections":
            connections,

        "remoteConnections":
            package.get("maxConnections"),

        "packageTrial":
            package.get("isTrial"),

        "freeTrialConfirmed":
            free,

        "standardTrialCandidate":
            len(reasons) == 0,

        "customDurationVerified":
            False,

        "creationVerified":
            False,

        "blockingReasons":
            reasons

    }


def discover(
    client,
    package_id,
    duration_seconds,
    connections
):

    if not isinstance(client, XuiClient):

        raise TransportError(
            "INVALID_CLIENT"
        )

    remote_id = identifier(package_id)

    account = assess_account(
        client.request("user_info")
    )

    records = normalized_catalogue(

        client.request(
            "get_package",
            {"id": int(remote_id)}
        ),

        "packages"

    )

    if (
        len(records) != 1
        or records[0]["id"] != remote_id
    ):

        raise TransportError(
            "REMOTE_ID_MISMATCH"
        )

    compatibility = assess_package(
        records[0],
        duration_seconds,
        connections
    )

    return {

        "success": True,

        "code": "TRIAL_CAPABILITIES_READ",

        "account": account,

        "package": compatibility,

        "creationVerified": False

    }
