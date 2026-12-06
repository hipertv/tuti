"""Prepare renewal contracts without remote writes."""

import re
import json

from urllib.parse import urlencode
from datetime import datetime
from zoneinfo import ZoneInfo

from xui_renewal_dates import calculate_renewal


class RenewalContractError(ValueError):
    pass


def fail(code):

    raise RenewalContractError(code)


def positive_id(value):

    if type(value) not in (str, int):
        fail("INVALID_REMOTE_ID")

    value = str(value)

    if not re.fullmatch(
        r"[1-9][0-9]{0,9}",
        value
    ):
        fail("INVALID_REMOTE_ID")

    if int(value) > 2147483647:
        fail("INVALID_REMOTE_ID")

    return value


def normalized_ids(values):

    if not isinstance(values, list):
        fail("INVALID_ID_LIST")

    if not 1 <= len(values) <= 256:
        fail("INVALID_ID_LIST")

    return sorted({
        int(positive_id(value))
        for value in values
    })


def prepare_renewal(
    current,
    plan,
    now,
    timezone_name,
    expiry_format
):

    required_current = {
        "remoteLineId",
        "ownerId",
        "username",
        "packageId",
        "expiresAt",
        "connections",
        "isTrial",
        "enabled",
        "adminEnabled",
        "bouquets",
        "outputs"
    }

    required_plan = {
        "packageId",
        "durationValue",
        "durationUnit",
        "connections",
        "isTest",
        "bouquets",
        "outputs",
        "maxConnections"
    }

    if (
        not isinstance(current, dict)
        or set(current) != required_current
        or not isinstance(plan, dict)
        or set(plan) != required_plan
    ):

        fail("INVALID_RENEWAL_INPUT")

    line_id = positive_id(
        current["remoteLineId"]
    )

    owner_id = positive_id(
        current["ownerId"]
    )

    old_package = positive_id(
        current["packageId"]
    )

    new_package = positive_id(
        plan["packageId"]
    )

    username = current["username"]

    if (
        not isinstance(username, str)
        or not 1 <= len(username) <= 128
        or any(ord(c) < 32 for c in username)
    ):

        fail("INVALID_USERNAME")

    for field in (
        "isTrial",
        "enabled",
        "adminEnabled"
    ):

        if type(current[field]) is not bool:
            fail("INVALID_CLIENT_STATE")

    if plan["isTest"] is not False:

        fail("PAID_PLAN_REQUIRED")

    if not current["adminEnabled"]:

        fail("ADMIN_DISABLED_CLIENT")

    if not current["enabled"]:

        fail("CLIENT_DISABLED_REVIEW_REQUIRED")

    for value in (
        current["connections"],
        plan["connections"],
        plan["maxConnections"]
    ):

        if (
            type(value) is not int
            or not 1 <= value <= 1000
        ):

            fail("INVALID_CONNECTIONS")

    if (
        plan["connections"] >
        plan["maxConnections"]
    ):

        fail("PACKAGE_CONNECTION_LIMIT")

    current_bouquets = normalized_ids(
        current["bouquets"]
    )

    target_bouquets = normalized_ids(
        plan["bouquets"]
    )

    current_outputs = normalized_ids(
        current["outputs"]
    )

    target_outputs = normalized_ids(
        plan["outputs"]
    )

    if not set(current_outputs).issubset(
        target_outputs
    ):

        fail("OUTPUT_COMPATIBILITY_MISMATCH")

    if not set(current_bouquets).issubset(
        target_bouquets
    ):

        fail("PACKAGE_CONTENT_CHANGE_REQUIRES_REVIEW")

    dates = calculate_renewal(
        current["expiresAt"],
        now,
        plan["durationValue"],
        plan["durationUnit"],
        timezone_name,
        converting_trial=current["isTrial"]
    )

    expiry = dates["expectedExpiry"]

    if expiry_format == "epoch":

        wire = str(expiry)

    elif expiry_format == "local_datetime":

        local = datetime.fromtimestamp(
            expiry,
            ZoneInfo(timezone_name)
        )

        wire = local.strftime(
            "%Y-%m-%d %H:%M:%S"
        )

        parsed = datetime.strptime(
            wire,
            "%Y-%m-%d %H:%M:%S"
        )

        parsed = parsed.replace(
            tzinfo=ZoneInfo(timezone_name)
        )

        if int(parsed.timestamp()) != expiry:

            fail("AMBIGUOUS_EXPIRY_FORMAT")

    else:

        fail("UNVERIFIED_EXPIRY_PROFILE")

    fields = {

        "id": line_id,

        "package_id": new_package,

        "exp_date": wire,

        "is_trial": "0",

        "max_connections":
            str(plan["connections"]),

        "bouquets_selected":
            json.dumps(
                current_bouquets,
                separators=(",", ":")
            )
    }

    body_fields = list(fields.items())

    for output in current_outputs:

        body_fields.append((
            "access_output[]",
            str(output)
        ))

    expected = {

        "remoteLineId": line_id,

        "ownerId": owner_id,

        "username": username,

        "previousPackageId": old_package,

        "packageId": new_package,

        "previousExpiry":
            current["expiresAt"],

        "expectedExpiry": expiry,

        "connections":
            plan["connections"],

        "isTrial": False,

        "enabled": current["enabled"],

        "adminEnabled":
            current["adminEnabled"],

        "bouquets": current_bouquets,

        "outputs": current_outputs,

        "timezone": timezone_name
    }

    return {

        "operation": "edit_line",

        "strategy": dates["strategy"],

        "expiryFormat": expiry_format,

        "previousLocalDate":
            dates["previousLocalDate"],

        "newLocalDate":
            dates["newLocalDate"],

        "expected": expected,

        "body":
            urlencode(body_fields).encode("ascii"),

        "writeEnabled": False
    }
