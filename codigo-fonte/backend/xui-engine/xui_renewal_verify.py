"""Read-only XUI renewal verification."""

import json
import re
import hmac

from datetime import datetime
from zoneinfo import ZoneInfo

from xui_renewal_contract import (
    positive_id,
    normalized_ids
)


class RenewalVerificationError(ValueError):
    pass


def fail(code):

    raise RenewalVerificationError(code)


def extract_line(payload):

    row = payload

    for _ in range(6):

        if isinstance(row, list):

            if len(row) != 1:
                fail("REMOTE_LINE_AMBIGUOUS")

            row = row[0]
            continue

        if not isinstance(row, dict):

            fail("INVALID_REMOTE_LINE")

        if (
            row.get("success") is False
            or row.get("result") is False
        ):

            fail("REMOTE_READ_REJECTED")

        status = row.get("status")

        if (
            status is not None
            and str(status).upper() not in (
                "STATUS_SUCCESS",
                "STATUS_SUCCESS_MULTI",
                "SUCCESS",
                "OK"
            )
        ):

            fail("REMOTE_READ_REJECTED")

        if (
            "id" in row
            and "username" in row
            and "member_id" in row
        ):

            return row

        nested = [
            row[key]
            for key in ("data", "item", "line")
            if key in row
        ]

        if len(nested) != 1:

            fail("REMOTE_LINE_NOT_FOUND")

        row = nested[0]

    fail("INVALID_REMOTE_STRUCTURE")


def parse_bool(value):

    if type(value) is bool:
        return value

    if type(value) is int:

        if value in (0, 1):
            return bool(value)

    if isinstance(value, str):

        if value == "0":
            return False

        if value == "1":
            return True

    fail("INVALID_REMOTE_BOOLEAN")


def parse_expiry(value, timezone_name):

    zone = ZoneInfo(timezone_name)

    if type(value) is int:

        epoch = value

    elif isinstance(value, str):

        if re.fullmatch(r"[0-9]{1,10}", value):

            epoch = int(value)

        else:

            try:

                parsed = datetime.strptime(
                    value,
                    "%Y-%m-%d %H:%M:%S"
                )

            except ValueError:

                fail("INVALID_REMOTE_EXPIRY")

            candidates = set()

            for fold in (0, 1):

                candidate = parsed.replace(
                    tzinfo=zone,
                    fold=fold
                )

                stamp = int(candidate.timestamp())

                check = datetime.fromtimestamp(
                    stamp,
                    zone
                ).replace(tzinfo=None)

                if check == parsed:
                    candidates.add(stamp)

            if len(candidates) != 1:

                fail("AMBIGUOUS_REMOTE_EXPIRY")

            epoch = candidates.pop()

    else:

        fail("INVALID_REMOTE_EXPIRY")

    if not 1 <= epoch <= 4102444800:

        fail("INVALID_REMOTE_EXPIRY")

    return epoch


def parse_ids(value):

    if isinstance(value, str):

        if len(value) > 16384:

            fail("REMOTE_ID_LIST_TOO_LARGE")

        try:

            value = json.loads(value)

        except ValueError:

            fail("INVALID_REMOTE_ID_LIST")

    return normalized_ids(value)


def parse_line(
    payload,
    remote_line_id,
    expected_username,
    expected_password,
    expected_owner_id,
    timezone_name
):

    row = extract_line(payload)

    line_id = positive_id(row.get("id"))

    owner_id = positive_id(
        row.get("member_id")
    )

    if line_id != positive_id(remote_line_id):

        fail("REMOTE_LINE_ID_MISMATCH")

    if owner_id != positive_id(expected_owner_id):

        fail("REMOTE_OWNER_MISMATCH")

    for field, expected in (
        ("username", expected_username),
        ("password", expected_password)
    ):

        actual = row.get(field)

        if (
            not isinstance(actual, str)
            or not isinstance(expected, str)
            or not expected
            or not hmac.compare_digest(
                actual.encode("utf-8"),
                expected.encode("utf-8")
            )
        ):

            fail("REMOTE_CREDENTIAL_MISMATCH")

    connections = int(
        positive_id(row.get("max_connections"))
    )

    if connections > 1000:

        fail("INVALID_REMOTE_CONNECTIONS")

    return {

        "remoteLineId": line_id,

        "ownerId": owner_id,

        "username": row["username"],

        "packageId":
            positive_id(row.get("package_id")),

        "expiresAt":
            parse_expiry(
                row.get("exp_date"),
                timezone_name
            ),

        "connections": connections,

        "isTrial":
            parse_bool(row.get("is_trial")),

        "enabled":
            parse_bool(row.get("enabled")),

        "adminEnabled":
            parse_bool(row.get("admin_enabled")),

        "bouquets":
            parse_ids(row.get("bouquet")),

        "outputs":
            parse_ids(row.get("allowed_outputs"))

    }


def read_current(
    client,
    remote_line_id,
    expected_username,
    expected_password,
    expected_owner_id,
    timezone_name
):

    remote_id = positive_id(remote_line_id)

    payload = client.request(
        "get_line",
        {"id": int(remote_id)}
    )

    return parse_line(
        payload,
        remote_id,
        expected_username,
        expected_password,
        expected_owner_id,
        timezone_name
    )


def verify_renewal(
    client,
    expected,
    expected_password
):

    try:

        current = read_current(
            client,
            expected["remoteLineId"],
            expected["username"],
            expected_password,
            expected["ownerId"],
            expected["timezone"]
        )

        checks = {

            "package":
                current["packageId"] ==
                expected["packageId"],

            "expiry":
                current["expiresAt"] ==
                expected["expectedExpiry"],

            "connections":
                current["connections"] ==
                expected["connections"],

            "paid":
                current["isTrial"] is False,

            "enabled":
                current["enabled"] ==
                expected["enabled"],

            "adminEnabled":
                current["adminEnabled"] ==
                expected["adminEnabled"],

            "bouquets":
                current["bouquets"] ==
                expected["bouquets"],

            "outputs":
                current["outputs"] ==
                expected["outputs"]

        }

        differences = [
            key for key, value in checks.items()
            if value is not True
        ]

        if differences:

            return {

                "success": False,

                "code":
                    "RENEWAL_RECONCILIATION_REQUIRED",

                "differences": differences,

                "retryAllowed": False

            }

        return {

            "success": True,

            "code": "XUI_RENEWAL_CONFIRMED",

            "remoteLineId":
                current["remoteLineId"],

            "expiresAt":
                current["expiresAt"],

            "packageId":
                current["packageId"],

            "connections":
                current["connections"],

            "credentialsPreserved": True,

            "ownerPreserved": True,

            "bouquetsVerified": True,

            "outputsVerified": True,

            "isTrial": False

        }

    except Exception:

        return {

            "success": False,

            "code":
                "RENEWAL_RECONCILIATION_REQUIRED",

            "retryAllowed": False

        }
