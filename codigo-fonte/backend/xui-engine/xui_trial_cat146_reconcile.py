"""Read-only CAT146 reconciliation against persisted expectations."""

import time
from zoneinfo import ZoneInfo

from xui_packages import identifier

from xui_trial_transport import (
    validate_credentials
)

from xui_trial_cat146 import (
    confirm_created
)

from xui_transport import TransportError


def validate_snapshot(snapshot):

    expected = {
        "version",
        "profile",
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
        or set(snapshot) != expected
        or type(snapshot["version"]) is not int
        or snapshot["version"] != 1
        or snapshot["profile"] != "cat146"
    ):

        raise TransportError(
            "INVALID_CAT146_SNAPSHOT"
        )

    for field in ("ownerId", "packageId"):

        if (
            not isinstance(snapshot[field], str)
            or identifier(snapshot[field]) != snapshot[field]
        ):

            raise TransportError(
                "INVALID_REMOTE_ID"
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

        raise TransportError(
            "INVALID_CAT146_BOUQUETS"
        )

    outputs = snapshot["outputs"]

    if (
        outputs != [1, 2, 3]
        or any(
            type(value) is not int
            for value in outputs
        )
    ):

        raise TransportError(
            "INVALID_CAT146_OUTPUTS"
        )

    if (
        type(snapshot["connections"]) is not int
        or not 1 <= snapshot["connections"] <= 1000
        or type(snapshot["expectedExpiry"]) is not int
        or not int(time.time()) <
            snapshot["expectedExpiry"] <= 4102444800
        or not isinstance(snapshot["timezone"], str)
        or not 1 <= len(snapshot["timezone"]) <= 100
    ):

        raise TransportError(
            "INVALID_CAT146_CONFIGURATION"
        )

    ZoneInfo(snapshot["timezone"])

    return snapshot


def reconcile(
    client,
    remote_line_id,
    username,
    password,
    persisted_snapshot
):

    try:

        remote_id = identifier(
            remote_line_id
        )

        validate_credentials(
            username,
            password
        )

        snapshot = validate_snapshot(
            persisted_snapshot
        )

        prepared = {
            "fields": {
                "username": username,
                "password": password,
                "package_id": snapshot["packageId"],
                "member_id": snapshot["ownerId"],
                "max_connections":
                    str(snapshot["connections"]),
                "is_trial": "1",
                "enabled": "1",
                "admin_enabled": "1"
            },
            "expectedExpiry":
                snapshot["expectedExpiry"],
            "expectedBouquets":
                snapshot["bouquets"],
            "expectedOutputs":
                snapshot["outputs"],
            "timezone":
                snapshot["timezone"],
            "connections":
                snapshot["connections"]
        }

        result = confirm_created(
            client,
            remote_id,
            prepared
        )

        if (
            not isinstance(result, dict)
            or result.get("success") is not True
            or result.get("code") !=
                "TRIAL_CAT146_CONFIRMED"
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

            raise TransportError(
                "CAT146_CONFIRMATION_FAILED"
            )

        for field in (
            "ownerVerified",
            "packageVerified",
            "bouquetsVerified",
            "outputsVerified"
        ):

            if result.get(field) is not True:

                raise TransportError(
                    "CAT146_VERIFICATION_INCOMPLETE"
                )

        return {
            "success": True,
            "code": "TRIAL_CAT146_CONFIRMED",
            "remoteLineId": remote_id,
            "expiresAt": result["expiresAt"],
            "connections": result["connections"],
            "ownerVerified": True,
            "packageVerified": True,
            "bouquetsVerified": True,
            "outputsVerified": True
        }

    except Exception:

        return {
            "success": False,
            "code": "TRIAL_RECONCILIATION_REQUIRED"
        }
