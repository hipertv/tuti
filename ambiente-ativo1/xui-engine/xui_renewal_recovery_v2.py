"""Prepare recovery contracts without performing writes."""

import hashlib
import hmac
import json
import re

from datetime import datetime
from zoneinfo import ZoneInfo
from urllib.parse import urlencode

from xui_renewal_verify import (
    extract_line,
    parse_bool,
    parse_expiry,
    parse_ids
)

from xui_renewal_contract import positive_id

from xui_trial_transport import validate_credentials


class RecoveryError(RuntimeError):
    pass


def require(condition, code):

    if not condition:
        raise RecoveryError(code)


def same_secret(left, right):

    return (
        isinstance(left, str)
        and isinstance(right, str)
        and hmac.compare_digest(
            left.encode("utf-8"),
            right.encode("utf-8")
        )
    )


def check_inventory(pages, original_username, line_id):

    seen = set()
    total = None

    require(
        isinstance(pages, list)
        and bool(pages),
        "INVENTORY_REQUIRED"
    )

    require(
        len(pages) <= 1000,
        "INVENTORY_LIMIT"
    )

    for page in pages:

        require(
            isinstance(page, dict),
            "INVALID_INVENTORY"
        )

        data = page.get("data", page)

        if isinstance(data, dict):
            rows = data.get("rows")
            count = data.get(
                "recordsTotal",
                page.get("recordsTotal")
            )
        else:
            rows = data
            count = page.get("recordsTotal")

        require(
            isinstance(rows, list)
            and len(rows) <= 100
            and type(count) in (str, int)
            and str(count).isdigit(),
            "INCOMPLETE_INVENTORY"
        )

        count = int(count)

        require(
            1 <= count <= 100000,
            "INVALID_INVENTORY_TOTAL"
        )

        if total is None:
            total = count

        require(
            total == count,
            "INVENTORY_CHANGED"
        )

        require(
            len(rows) == min(
                100, total - len(seen)
            ),
            "INCOMPLETE_INVENTORY_PAGE"
        )

        for row in rows:

            require(
                isinstance(row, dict),
                "INVALID_INVENTORY_ROW"
            )

            current_id = positive_id(
                row.get("id")
            )

            username = row.get("username")

            require(
                current_id not in seen
                and isinstance(username, str)
                and bool(username),
                "AMBIGUOUS_INVENTORY"
            )

            require(
                current_id == line_id
                or username.casefold() !=
                    original_username.casefold(),
                "ORIGINAL_USERNAME_CONFLICT"
            )

            seen.add(current_id)

    require(
        len(seen) == total
        and line_id in seen,
        "INVENTORY_NOT_CONFIRMED"
    )

    return True


def preserve_proof(row):

    proof = {}

    for field in (

        "allowed_ips",
        "allowed_ua",
        "is_restreamer",
        "is_isplock",
        "bypass_ua",
        "admin_notes",
        "reseller_notes"

    ):

        if field in row:

            value = json.dumps(
                row[field],
                sort_keys=True,
                ensure_ascii=False,
                separators=(",", ":")
            )

            proof[field] = hashlib.sha256(
                value.encode()
            ).hexdigest()

    require(
        "allowed_ips" in proof
        and "allowed_ua" in proof,
        "ACCESS_RESTRICTIONS_NOT_PROVEN"
    )

    return proof


def prepare_recovery(
    payload,
    inventory_pages,
    original_username,
    original_password,
    trial_control
):

    validate_credentials(
        original_username,
        original_password
    )

    require(
        trial_control in (
            "omit",
            "is_trial_zero",
            "trial_zero"
        ),
        "INVALID_TRIAL_PROFILE"
    )

    row = extract_line(payload)

    require(
        positive_id(row.get("id")) == "132",
        "REMOTE_LINE_MISMATCH"
    )

    require(
        positive_id(row.get("member_id")) == "1",
        "REMOTE_OWNER_MISMATCH"
    )

    require(
        positive_id(row.get("package_id")) == "1",
        "REMOTE_PACKAGE_MISMATCH"
    )

    require(
        positive_id(
            row.get("max_connections")
        ) == "1",
        "REMOTE_CONNECTIONS_MISMATCH"
    )

    require(
        parse_bool(row.get("is_trial")) is False,
        "REMOTE_PAID_STATE_NOT_CONFIRMED"
    )

    require(
        trial_control == "omit",
        "RECOVERY_TRIAL_CONTROL_BLOCKED"
    )

    require(
        parse_bool(row.get("enabled")) is True
        and parse_bool(
            row.get("admin_enabled")
        ) is True,
        "REMOTE_ACCESS_STATE_CHANGED"
    )

    expiry = parse_expiry(
        row.get("exp_date"),
        "America/Sao_Paulo"
    )

    require(
        expiry in (1798927794, 1798927740),
        "EXISTING_EXPIRY_CHANGED"
    )

    bouquets = parse_ids(row.get("bouquet"))

    outputs = parse_ids(
        row.get("allowed_outputs")
    )

    require(
        bouquets == [1,2,3,4,5,6,8]
        and outputs == [1,2,3],
        "REMOTE_CONTENT_CHANGED"
    )

    require(
        isinstance(row.get("username"), str)
        and bool(row["username"])
        and isinstance(row.get("password"), str)
        and bool(row["password"]),
        "CURRENT_CREDENTIALS_UNAVAILABLE"
    )

    require(
        not same_secret(
            row["username"],
            original_username
        )
        or not same_secret(
            row["password"],
            original_password
        ),
        "RECOVERY_NOT_REQUIRED"
    )

    check_inventory(
        inventory_pages,
        original_username,
        "132"
    )

    preserved = preserve_proof(row)

    wire = datetime.fromtimestamp(
        expiry,
        ZoneInfo("America/Sao_Paulo")
    ).strftime("%Y-%m-%d %H:%M:%S")

    require(
        wire in (
            "2027-01-02 19:09:54",
            "2027-01-02 19:09:00"
        ),
        "EXPIRY_SERIALIZATION_MISMATCH"
    )

    fields = [

        ("id", "132"),

        ("username", original_username),

        ("password", original_password),

        ("member_id", "1"),

        ("package_id", "1"),

        ("exp_date", wire),

        ("max_connections", "1"),

        ("enabled", "1"),

        ("admin_enabled", "1"),

        (
            "bouquets_selected",
            json.dumps(
                bouquets,
                separators=(",", ":")
            )
        )

    ]

    for output in outputs:

        fields.append((
            "access_output[]",
            str(output)
        ))

    if trial_control == "is_trial_zero":

        fields.append(("is_trial", "0"))

    elif trial_control == "trial_zero":

        fields.append(("trial", "0"))

    body = urlencode(fields).encode("ascii")

    require(
        1 <= len(body) <= 16384,
        "RECOVERY_BODY_INVALID"
    )

    return {

        "operation": "edit_line",

        "mode": "credential_recovery",

        "remoteLineId": "132",

        "ownerId": "1",

        "packageId": "1",

        "expectedExpiry": expiry,

        "connections": 1,

        "bouquets": bouquets,

        "outputs": outputs,

        "expectedTrial": False,

        "trialControl": trial_control,

        "preserveProof": preserved,

        "body": body,

        "writeEnabled": False,

        "profileCertified": False

    }


def verify_recovery(
    payload,
    contract,
    original_username,
    original_password
):

    row = extract_line(payload)

    checks = {

        "line":
            positive_id(row.get("id")) ==
            contract["remoteLineId"],

        "owner":
            positive_id(row.get("member_id")) ==
            contract["ownerId"],

        "package":
            positive_id(row.get("package_id")) ==
            contract["packageId"],

        "username":
            same_secret(
                row.get("username"),
                original_username
            ),

        "password":
            same_secret(
                row.get("password"),
                original_password
            ),

        "expiry":
            parse_expiry(
                row.get("exp_date"),
                "America/Sao_Paulo"
            ) == contract["expectedExpiry"],

        "trial":
            parse_bool(row.get("is_trial"))
            is False,

        "connections":
            positive_id(
                row.get("max_connections")
            ) == "1",

        "enabled":
            parse_bool(row.get("enabled"))
            is True,

        "adminEnabled":
            parse_bool(row.get("admin_enabled"))
            is True,

        "bouquets":
            parse_ids(row.get("bouquet")) ==
            contract["bouquets"],

        "outputs":
            parse_ids(
                row.get("allowed_outputs")
            ) == contract["outputs"],

        "restrictions":
            preserve_proof(row) ==
            contract["preserveProof"]

    }

    return {

        "success": all(checks.values()),

        "checks": checks,

        "retryAllowed": False

    }
