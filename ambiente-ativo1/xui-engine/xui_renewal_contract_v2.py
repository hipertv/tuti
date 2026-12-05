"""XUI renewal V2 candidate. No remote writes."""

import hashlib
import json
import re

from urllib.parse import urlencode, parse_qsl

from xui_renewal_contract import (
    prepare_renewal,
    positive_id,
    RenewalContractError
)


PROFILE = "xui-edit-omit-trial-v2"

PRESERVED_FIELDS = (
    "allowed_ips",
    "allowed_ua",
    "is_restreamer",
    "is_isplock",
    "bypass_ua",
    "admin_notes",
    "reseller_notes"
)


def require(condition, code):

    if not condition:
        raise RenewalContractError(code)


def valid_secret(value, maximum):

    return (
        isinstance(value, str)
        and 1 <= len(value) <= maximum
        and not any(
            ord(c) < 32 or ord(c) == 127
            for c in value
        )
    )


def restriction_proof(restrictions):

    require(
        isinstance(restrictions, dict)
        and set(restrictions) ==
            set(PRESERVED_FIELDS),
        "INCOMPLETE_RESTRICTION_SNAPSHOT"
    )

    proof = {}

    for key in PRESERVED_FIELDS:

        value = json.dumps(
            restrictions[key],
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
            allow_nan=False
        ).encode("utf-8")

        require(
            len(value) <= 16384,
            "RESTRICTION_VALUE_TOO_LARGE"
        )

        proof[key] = hashlib.sha256(
            value
        ).hexdigest()

    return proof


def prepare_renewal_v2(
    current,
    plan,
    password,
    now,
    timezone_name,
    expiry_format,
    restrictions,
    profile
):

    require(
        profile == PROFILE,
        "UNSUPPORTED_RENEWAL_PROFILE"
    )

    require(
        valid_secret(password, 128),
        "INVALID_ORIGINAL_PASSWORD"
    )

    contract = prepare_renewal(
        current,
        plan,
        now,
        timezone_name,
        expiry_format
    )

    expected = contract["expected"]

    username = expected["username"]

    require(
        valid_secret(username, 128),
        "INVALID_ORIGINAL_USERNAME"
    )

    require(
        expected["previousPackageId"] ==
            expected["packageId"],
        "PACKAGE_CHANGE_NOT_AUTHORIZED"
    )

    require(
        expected["connections"] ==
            current["connections"],
        "CONNECTION_CHANGE_NOT_AUTHORIZED"
    )

    require(
        expected["expectedExpiry"] >
            expected["previousExpiry"],
        "EXPIRY_NOT_EXTENDED"
    )

    preserved = restriction_proof(
        restrictions
    )

    pairs = parse_qsl(
        contract["body"].decode("ascii"),
        keep_blank_values=True,
        strict_parsing=True,
        max_num_fields=512
    )

    pairs = [
        (key, value)
        for key, value in pairs
        if key not in (
            "is_trial",
            "trial",
            "username",
            "password",
            "member_id",
            "enabled",
            "admin_enabled"
        )
    ]

    pairs.extend([

        ("username", username),

        ("password", password),

        (
            "member_id",
            positive_id(expected["ownerId"])
        ),

        ("enabled", "1"),

        ("admin_enabled", "1")

    ])

    body = urlencode(pairs).encode("ascii")

    require(
        1 <= len(body) <= 16384,
        "INVALID_RENEWAL_BODY_SIZE"
    )

    return {

        **contract,

        "body": body,

        "profile": PROFILE,

        "contractVersion": 2,

        "trialControl": "omit",

        "preserveProof": preserved,

        "restrictionsEncoded": False,

        "profileCertified": False,

        "writeEnabled": False

    }


def verify_restriction_snapshot(
    contract,
    remote_restrictions
):

    return (
        restriction_proof(
            remote_restrictions
        ) == contract["preserveProof"]
    )
