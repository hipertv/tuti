"""Renewal V2 validation. Remote dispatch disabled."""

import json
import hmac
import hashlib

from urllib.parse import parse_qsl

from xui_renewal_verify import parse_expiry

from xui_renewal_contract_v2 import (
    PROFILE,
    verify_restriction_snapshot
)

from xui_renewal_dispatch import (
    RenewalDispatchError,
    contract_fingerprint
)


def require(condition, code):
    if not condition:
        raise RenewalDispatchError(code)


def same_secret(left, right):
    return (
        isinstance(left, str)
        and isinstance(right, str)
        and hmac.compare_digest(
            left.encode("utf-8"),
            right.encode("utf-8")
        )
    )


def validate_dispatch_v2(
    current,
    contract,
    password,
    restrictions
):

    require(
        contract.get("operation") == "edit_line"
        and contract.get("contractVersion") == 2
        and contract.get("profile") == PROFILE
        and contract.get("trialControl") == "omit"
        and contract.get("writeEnabled") is False
        and contract.get("profileCertified") is False,
        "INVALID_V2_CONTRACT"
    )

    expected = contract["expected"]

    require(
        current["remoteLineId"] ==
            expected["remoteLineId"]
        and current["ownerId"] ==
            expected["ownerId"]
        and current["username"] ==
            expected["username"]
        and current["packageId"] ==
            expected["previousPackageId"]
        and expected["packageId"] ==
            expected["previousPackageId"]
        and current["expiresAt"] ==
            expected["previousExpiry"]
        and expected["expectedExpiry"] >
            current["expiresAt"]
        and current["connections"] ==
            expected["connections"]
        and current["enabled"] is True
        and current["adminEnabled"] is True
        and expected["enabled"] is True
        and expected["adminEnabled"] is True
        and expected["isTrial"] is False
        and current["bouquets"] ==
            expected["bouquets"]
        and current["outputs"] ==
            expected["outputs"],
        "ORIGINAL_CLIENT_CHANGED"
    )

    require(
        (
            contract["strategy"] == "trial_conversion"
        ) == current["isTrial"],
        "TRIAL_STATE_CHANGED"
    )

    body = contract["body"]

    require(
        isinstance(body, bytes)
        and 1 <= len(body) <= 16384,
        "INVALID_BODY_SIZE"
    )

    fields = {}

    for key, value in parse_qsl(
        body.decode("ascii"),
        keep_blank_values=True,
        strict_parsing=True,
        max_num_fields=512
    ):
        fields.setdefault(key, []).append(value)

    required = {
        "id",
        "username",
        "password",
        "member_id",
        "package_id",
        "exp_date",
        "max_connections",
        "enabled",
        "admin_enabled",
        "bouquets_selected",
        "access_output[]"
    }

    require(
        set(fields) == required,
        "UNEXPECTED_V2_FIELDS"
    )

    for key in required - {"access_output[]"}:
        require(
            len(fields[key]) == 1,
            "DUPLICATE_FORM_FIELD"
        )

    expected_fields = {
        "id": expected["remoteLineId"],
        "username": current["username"],
        "password": password,
        "member_id": expected["ownerId"],
        "package_id": expected["packageId"],
        "max_connections": str(
            expected["connections"]
        ),
        "enabled": "1",
        "admin_enabled": "1"
    }

    for key, value in expected_fields.items():
        require(
            same_secret(fields[key][0], value),
            "V2_BODY_MISMATCH"
        )

    require(
        parse_expiry(
            fields["exp_date"][0],
            expected["timezone"]
        ) == expected["expectedExpiry"],
        "EXPIRY_MISMATCH"
    )

    require(
        json.loads(
            fields["bouquets_selected"][0]
        ) == expected["bouquets"],
        "BOUQUETS_MISMATCH"
    )

    require(
        fields["access_output[]"] == [
            str(v) for v in expected["outputs"]
        ],
        "OUTPUTS_MISMATCH"
    )

    require(
        verify_restriction_snapshot(
            contract,
            restrictions
        ),
        "RESTRICTIONS_CHANGED"
    )

    return {
        "success": True,
        "code": "V2_BODY_VALIDATED",
        "remoteLineId": expected["remoteLineId"],
        "expectedExpiry": expected["expectedExpiry"],
        "trialControl": "omit",
        "credentialsValidated": True,
        "restrictionsSnapshotValidated": True,
        "writeEnabled": False
    }


def prepare_dispatch_preview(
    panel_id,
    endpoint,
    api_key,
    current,
    contract,
    password,
    restrictions
):

    result = validate_dispatch_v2(
        current,
        contract,
        password,
        restrictions
    )

    legacy_hash = contract_fingerprint(
        panel_id,
        endpoint,
        api_key,
        contract,
        password
    )

    binding = {
        "version": 2,
        "profile": PROFILE,
        "legacyHash": legacy_hash,
        "current": current,
        "strategy": contract["strategy"],
        "trialControl": contract["trialControl"],
        "preserveProof": contract["preserveProof"]
    }

    fingerprint = hashlib.sha256(
        json.dumps(
            binding,
            sort_keys=True,
            ensure_ascii=False,
            separators=(",", ":"),
            allow_nan=False
        ).encode("utf-8")
    ).hexdigest()

    return {
        **result,
        "contractHash": fingerprint,
        "profileCertified": False,
        "dispatchState": "not_sent"
    }


def execute_renewal_v2(*args, **kwargs):

    return {
        "success": False,
        "code": "V2_REMOTE_PROFILE_NOT_CERTIFIED",
        "dispatchState": "not_sent",
        "retryAllowed": False
    }
