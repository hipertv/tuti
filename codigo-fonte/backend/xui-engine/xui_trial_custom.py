"""Custom trial preparation and strict confirmation."""

import json
import time

from datetime import datetime, timezone
from zoneinfo import ZoneInfo

from xui_transport import TransportError

from xui_packages import (
    identifier,
    bouquet_ids
)

from xui_trial_transport import (
    validate_credentials
)


def duration_seconds(value, unit):

    units = {
        "minutes": 60,
        "hours": 3600,
        "days": 86400
    }

    if (
        type(value) is not int
        or value < 1
        or unit not in units
    ):

        raise TransportError(
            "INVALID_TRIAL_DURATION"
        )

    seconds = value * units[unit]

    if not 60 <= seconds <= 604800:

        raise TransportError(
            "TRIAL_DURATION_OUT_OF_RANGE"
        )

    return seconds


def calculate_expiry(
    value,
    unit,
    timezone_name,
    started_at
):

    seconds = duration_seconds(
        value,
        unit
    )

    if type(started_at) is not int:

        raise TransportError(
            "INVALID_START_TIME"
        )

    if (
        not isinstance(timezone_name, str)
        or not timezone_name
        or len(timezone_name) > 100
    ):

        raise TransportError(
            "SERVER_TIMEZONE_NOT_VERIFIED"
        )

    try:

        zone = ZoneInfo(timezone_name)

    except Exception:

        raise TransportError(
            "INVALID_SERVER_TIMEZONE"
        ) from None

    expiry = started_at + seconds

    local = datetime.fromtimestamp(
        expiry,
        timezone.utc
    ).astimezone(zone)

    return {

        "timestamp": expiry,

        "formatted": local.strftime(
            "%Y-%m-%d %H:%M:%S"
        ),

        "seconds": seconds

    }


def prepare_custom_trial(
    package,
    package_id,
    username,
    password,
    duration_value,
    duration_unit,
    connections,
    timezone_name,
    output_formats,
    compatibility,
    started_at
):

    validate_credentials(
        username,
        password
    )

    remote_id = identifier(package_id)

    if identifier(package.get("id")) != remote_id:

        raise TransportError(
            "REMOTE_ID_MISMATCH"
        )

    if (
        not isinstance(compatibility, dict)
        or compatibility.get(
            "customCreationAuthorized"
        ) is not True
        or compatibility.get(
            "packageId"
        ) != remote_id
        or compatibility.get(
            "freeTrialAuthorized"
        ) is not True
    ):

        raise TransportError(
            "CUSTOM_CREATION_NOT_VERIFIED"
        )

    if (
        type(connections) is not int
        or not 1 <= connections <= 1000
    ):

        raise TransportError(
            "INVALID_CONNECTIONS"
        )

    maximum = package.get(
        "maxConnections"
    )

    if (
        type(maximum) is not int
        or connections > maximum
    ):

        raise TransportError(
            "PACKAGE_CONNECTIONS_MISMATCH"
        )

    bouquets = bouquet_ids(
        package.get("bouquetIds")
    )

    if not bouquets:

        raise TransportError(
            "PACKAGE_BOUQUETS_NOT_VERIFIED"
        )

    if (
        not isinstance(output_formats, list)
        or not output_formats
        or any(
            type(item) is not int
            or item not in (1, 2, 3)
            for item in output_formats
        )
    ):

        raise TransportError(
            "PACKAGE_OUTPUTS_NOT_VERIFIED"
        )

    outputs = sorted(set(output_formats))

    expiry = calculate_expiry(
        duration_value,
        duration_unit,
        timezone_name,
        started_at
    )

    expiry_format = compatibility.get(
        "expiryFormat"
    )

    if expiry_format == "unix":

        wire_expiry = str(
            expiry["timestamp"]
        )

    elif expiry_format == "datetime":

        wire_expiry = expiry["formatted"]

    else:

        raise TransportError(
            "EXPIRY_FORMAT_NOT_VERIFIED"
        )

    fields = {

        "username": username,

        "password": password,

        "package_id": remote_id,

        "trial": "true",

        "is_trial": "1",

        "max_connections": str(connections),

        "exp_date": wire_expiry,

        "bouquets_selected": json.dumps(
            [int(item) for item in bouquets],
            separators=(",", ":")
        ),

        "allowed_outputs": json.dumps(
            outputs,
            separators=(",", ":")
        )

    }

    return {

        "fields": fields,

        "expectedExpiry": expiry["timestamp"],

        "expectedBouquets": bouquets,

        "expectedOutputs": outputs,

        "expectedConnections": connections

    }


def normalize_expiry(value, timezone_name):

    if type(value) is int:

        return value

    if isinstance(value, str):

        value = value.strip()

        if value.isascii() and value.isdigit():

            if len(value) > 12:

                raise TransportError(
                    "INVALID_REMOTE_EXPIRY"
                )

            return int(value)

        try:

            parsed = datetime.strptime(
                value,
                "%Y-%m-%d %H:%M:%S"
            )

            zone = ZoneInfo(
                timezone_name
            )

            first = parsed.replace(
                tzinfo=zone,
                fold=0
            )

            second = parsed.replace(
                tzinfo=zone,
                fold=1
            )

            if first.utcoffset() != second.utcoffset():

                raise ValueError(
                    "AMBIGUOUS_EXPIRY"
                )

            timestamp = int(
                first.timestamp()
            )

            roundtrip = datetime.fromtimestamp(
                timestamp,
                zone
            ).replace(tzinfo=None)

            if roundtrip != parsed:

                raise ValueError(
                    "INVALID_LOCAL_TIME"
                )

            return timestamp

        except Exception:

            pass

    raise TransportError(
        "REMOTE_EXPIRY_NOT_VERIFIED"
    )


def confirm_custom_trial(
    record,
    expected,
    timezone_name,
    expected_line_id
):

    if not isinstance(record, dict):

        raise TransportError(
            "INVALID_LINE_RESPONSE"
        )

    fields = expected["fields"]

    if (
        identifier(record.get("id"))
            != identifier(expected_line_id)
        or record.get("username")
            != fields["username"]
        or record.get("password")
            != fields["password"]
        or str(record.get("is_trial")) != "1"
        or str(record.get("max_connections"))
            != fields["max_connections"]
        or str(record.get("enabled")) != "1"
        or str(record.get("admin_enabled")) != "1"
    ):

        raise TransportError(
            "TRIAL_CONFIRMATION_MISMATCH"
        )

    remote_expiry = normalize_expiry(
        record.get("exp_date"),
        timezone_name
    )

    if (
        remote_expiry <= int(time.time())
        or abs(
            remote_expiry
            - expected["expectedExpiry"]
        ) > 120
    ):

        raise TransportError(
            "TRIAL_EXPIRY_MISMATCH"
        )

    actual = bouquet_ids(
        record.get("bouquetIds")
    )

    if (
        actual is None
        or set(actual)
            != set(expected["expectedBouquets"])
    ):

        raise TransportError(
            "TRIAL_BOUQUETS_MISMATCH"
        )

    outputs = record.get(
        "outputFormats"
    )

    if (
        not isinstance(outputs, list)
        or any(type(item) is not int for item in outputs)
        or sorted(set(outputs))
            != expected["expectedOutputs"]
    ):

        raise TransportError(
            "TRIAL_OUTPUTS_MISMATCH"
        )

    if identifier(
        record.get("package_id")
    ) != fields["package_id"]:

        raise TransportError(
            "TRIAL_PACKAGE_MISMATCH"
        )

    return {

        "success": True,

        "code": "TRIAL_LINE_CONFIRMED",

        "remoteLineId": identifier(
            record["id"]
        ),

        "expiresAt": remote_expiry,

        "connections": expected[
            "expectedConnections"
        ]

    }
