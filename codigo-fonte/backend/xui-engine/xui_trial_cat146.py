"""Native XUI CAT146 payload and confirmation engine."""

import json
import time
import re

from datetime import datetime
from zoneinfo import ZoneInfo
from urllib.parse import urlencode, parse_qs

from xui_transport import TransportError

from xui_compat import api_status

from xui_trial_transport import (
    validate_credentials
)

from xui_trial_custom import (
    normalize_expiry
)

from xui_packages import identifier


def fail(code):

    raise TransportError(code)


def unwrap_record(payload):

    api_status(payload)

    row = payload

    for _ in range(5):

        if isinstance(row, list):

            if len(row) != 1:
                fail("AMBIGUOUS_REMOTE_RECORD")

            row = row[0]
            continue

        if not isinstance(row, dict):

            fail("INVALID_REMOTE_RECORD")

        if "id" in row:

            return row

        nested = [
            row[key]
            for key in (
                "data",
                "item",
                "line",
                "user_info"
            )
            if isinstance(
                row.get(key),
                (dict, list)
            )
        ]

        if len(nested) != 1:

            fail("INVALID_REMOTE_RECORD")

        row = nested[0]

    fail("INVALID_REMOTE_RECORD")


def validated_ids(raw, maximum=256):

    if isinstance(raw, str):

        if len(raw) > 16384:

            fail("INVALID_REMOTE_IDS")

        try:

            raw = json.loads(raw)

        except Exception:

            fail("INVALID_REMOTE_IDS")

    if (
        not isinstance(raw, list)
        or not raw
        or len(raw) > maximum
    ):

        fail("INVALID_REMOTE_IDS")

    result = set()

    for value in raw:

        result.add(
            int(identifier(value))
        )

    return sorted(result)


def read_owner(client):

    row = unwrap_record(
        client.request("user_info")
    )

    return identifier(
        row.get("id")
    )


def read_package(client, package_id):

    from xui_packages import (
        normalized_catalogue
    )

    remote_id = identifier(package_id)

    response = client.request(
        "get_package",
        {"id": int(remote_id)}
    )

    raw = unwrap_record(response)

    if identifier(raw.get("id")) != remote_id:

        fail("REMOTE_PACKAGE_MISMATCH")

    packages = normalized_catalogue(
        response,
        "packages"
    )

    if (
        len(packages) != 1
        or packages[0]["id"] != remote_id
    ):

        fail("REMOTE_PACKAGE_MISMATCH")

    package = packages[0]

    formats = validated_ids(
        raw.get("output_formats"),
        maximum=16
    )

    if not {1, 2, 3}.issubset(formats):

        fail("PACKAGE_OUTPUTS_NOT_AUTHORIZED")

    bouquets = validated_ids(
        package.get("bouquetIds")
    )

    return {
        "packageId": remote_id,
        "bouquets": bouquets,
        "outputs": [1, 2, 3],
        "maxConnections":
            package.get("maxConnections"),
        "trialCredits":
            package.get("trialCredits")
    }


def read_context(client, package_id):

    owner = read_owner(client)

    package = read_package(
        client,
        package_id
    )

    return {
        **package,
        "ownerId": owner
    }


def prepare_payload(
    context,
    username,
    password,
    duration_seconds,
    connections,
    timezone_name,
    started_at
):

    validate_credentials(
        username,
        password
    )

    if (
        type(duration_seconds) is not int
        or not 60 <= duration_seconds <= 604800
        or type(connections) is not int
        or not 1 <= connections <= 1000
        or type(started_at) is not int
        or abs(started_at - int(time.time())) > 120
    ):

        fail("INVALID_TRIAL_CONFIGURATION")

    maximum = context.get("maxConnections")

    if (
        type(maximum) is not int
        or connections > maximum
    ):

        fail("PACKAGE_CONNECTIONS_MISMATCH")

    if context.get("trialCredits") != "0":

        fail("TRIAL_COST_NOT_VERIFIED")

    if (
        not isinstance(timezone_name, str)
        or not timezone_name
        or len(timezone_name) > 100
    ):

        fail("SERVER_TIMEZONE_REQUIRED")

    try:

        zone = ZoneInfo(timezone_name)

    except Exception:

        fail("INVALID_SERVER_TIMEZONE")

    expiry = started_at + duration_seconds

    wire_expiry = datetime.fromtimestamp(
        expiry,
        zone
    ).strftime(
        "%Y-%m-%d %H:%M:%S"
    )

    if normalize_expiry(
        wire_expiry,
        timezone_name
    ) != expiry:

        fail("AMBIGUOUS_SERVER_EXPIRY")

    bouquets = validated_ids(
        context.get("bouquets")
    )

    if context.get("outputs") != [1, 2, 3]:

        fail("PACKAGE_OUTPUTS_NOT_AUTHORIZED")

    fields = {
        "username": username,
        "password": password,

        "package_id": identifier(
            context["packageId"]
        ),

        "member_id": identifier(
            context["ownerId"]
        ),

        "max_connections": str(connections),

        "exp_date": wire_expiry,

        "is_trial": "1",

        "enabled": "1",

        "admin_enabled": "1",

        "bouquets_selected": json.dumps(
            bouquets,
            separators=(",", ":")
        )
    }

    pairs = list(fields.items())

    for output in (1, 2, 3):

        pairs.append(
            ("access_output[]", str(output))
        )

    body = urlencode(pairs)

    check = parse_qs(
        body,
        strict_parsing=True
    )

    if (
        check.get("access_output[]")
            != ["1", "2", "3"]
        or "allowed_outputs" in check
        or "trial" in check
        or body.count(
            "access_output%5B%5D="
        ) != 3
    ):

        fail("INVALID_CAT146_ENCODING")

    for key, value in fields.items():

        if check.get(key) != [value]:

            fail("INVALID_CAT146_ENCODING")

    return {
        "fields": fields,
        "body": body.encode("ascii"),
        "expectedExpiry": expiry,
        "expectedBouquets": bouquets,
        "expectedOutputs": [1, 2, 3],
        "timezone": timezone_name,
        "connections": connections
    }


def confirm_created(
    client,
    line_id,
    prepared
):

    remote_id = identifier(line_id)

    row = unwrap_record(
        client.request(
            "get_line",
            {"id": int(remote_id)}
        )
    )

    fields = prepared["fields"]

    for field in (
        "username",
        "password",
        "package_id",
        "member_id",
        "max_connections",
        "is_trial",
        "enabled",
        "admin_enabled"
    ):

        if str(row.get(field, "")) != fields[field]:

            fail("REMOTE_TRIAL_FIELD_MISMATCH")

    if identifier(row.get("id")) != remote_id:

        fail("REMOTE_LINE_ID_MISMATCH")

    if validated_ids(
        row.get("bouquet")
    ) != prepared["expectedBouquets"]:

        fail("REMOTE_BOUQUETS_MISMATCH")

    if validated_ids(
        row.get("allowed_outputs"),
        maximum=16
    ) != prepared["expectedOutputs"]:

        fail("REMOTE_OUTPUTS_MISMATCH")

    expiry = normalize_expiry(
        row.get("exp_date"),
        prepared["timezone"]
    )

    if (
        expiry <= int(time.time())
        or abs(
            expiry -
            prepared["expectedExpiry"]
        ) > 120
    ):

        fail("REMOTE_EXPIRY_MISMATCH")

    return {
        "success": True,
        "code": "TRIAL_CAT146_CONFIRMED",
        "remoteLineId": remote_id,
        "expiresAt": expiry,
        "connections": prepared["connections"],
        "ownerVerified": True,
        "packageVerified": True,
        "bouquetsVerified": True,
        "outputsVerified": True
    }
