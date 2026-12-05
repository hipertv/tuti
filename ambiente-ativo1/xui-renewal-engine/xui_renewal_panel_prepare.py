"""Read-only preparation of scoped trial conversions."""

import time

from xui_trial_cat146 import (
    read_owner,
    read_package
)

from xui_renewal_panel_dispatch import (
    validate_scope,
    read_state,
    restrictions_are_default
)

from xui_renewal_contract_v2 import (
    PROFILE,
    prepare_renewal_v2
)

from xui_renewal_dispatch_v2 import (
    prepare_dispatch_preview
)


def require(condition, code):

    if not condition:
        raise ValueError(code)


def prepare_panel_renewal(
    client,
    scope,
    username,
    password,
    duration_value,
    duration_unit,
    base_epoch
):

    validate_scope(scope)

    require(
        type(base_epoch) is int
        and abs(int(time.time()) - base_epoch) <= 120,
        "PREVIEW_EXPIRED"
    )

    require(
        type(duration_value) is int
        and 1 <= duration_value <= 366,
        "INVALID_DURATION"
    )

    require(
        duration_unit in (
            "minutes",
            "hours",
            "days",
            "months",
            "years"
        ),
        "INVALID_DURATION_UNIT"
    )

    require(
        read_owner(client) == scope["remoteOwnerId"],
        "REMOTE_OWNER_CHANGED"
    )

    current, restrictions = read_state(
        client,
        username,
        password,
        scope
    )

    require(
        current["remoteLineId"] == scope["remoteLineId"]
        and current["ownerId"] == scope["remoteOwnerId"]
        and current["packageId"] == scope["packageId"]
        and current["expiresAt"] == scope["previousExpiry"]
        and current["connections"] == scope["connections"]
        and type(current["isTrial"]) is bool
        and current["enabled"] is True
        and current["adminEnabled"] is True,
        "REMOTE_STATE_CHANGED"
    )

    require(
        restrictions_are_default(restrictions),
        "CUSTOM_RESTRICTIONS_BLOCKED"
    )

    package = read_package(
        client,
        scope["packageId"]
    )

    require(
        package["packageId"] == scope["packageId"],
        "REMOTE_PACKAGE_CHANGED"
    )

    require(
        type(package["maxConnections"]) is int
        and package["maxConnections"] >= scope["connections"],
        "PACKAGE_CONNECTIONS_MISMATCH"
    )

    plan = {
        "packageId": scope["packageId"],
        "durationValue": duration_value,
        "durationUnit": duration_unit,
        "connections": scope["connections"],
        "isTest": False,
        "bouquets": package["bouquets"],
        "outputs": package["outputs"],
        "maxConnections": package["maxConnections"]
    }

    contract = prepare_renewal_v2(
        current,
        plan,
        password,
        base_epoch,
        scope["timezone"],
        "local_datetime",
        restrictions,
        PROFILE
    )

    require(
        (
            contract["strategy"] == "trial_conversion"
        ) == current["isTrial"],
        "INVALID_CONVERSION_STRATEGY"
    )

    preview = prepare_dispatch_preview(
        scope["panelId"],
        client.endpoint,
        client.api_key,
        current,
        contract,
        password,
        restrictions
    )

    require(
        preview["success"] is True
        and preview["dispatchState"] == "not_sent"
        and preview["writeEnabled"] is False,
        "INVALID_PREVIEW"
    )

    return {
        "current": current,
        "restrictions": restrictions,
        "contract": contract,
        "preview": {
            **preview,
            "panelId": scope["panelId"],
            "planId": scope["planId"],
            "trialId": scope["trialId"],
            "remoteLineId": scope["remoteLineId"],
            "previousExpiry": current["expiresAt"],
            "expectedExpiry": contract["expected"]["expectedExpiry"],
            "connections": current["connections"],
            "baseEpoch": base_epoch,
            "restrictionCount": len(restrictions),
            "credentialsValidated": True,
            "retryAllowed": False
        }
    }

