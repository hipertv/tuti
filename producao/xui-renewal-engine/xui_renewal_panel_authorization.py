"""Restricted server-side authorization for renewal homologation."""

import time
import re
import hmac

from xui_renewal_panel_dispatch import validate_scope


def require(condition, code):

    if not condition:
        raise ValueError(code)


def authorize_renewal(
    scope,
    job,
    preview,
    verified_context,
    policy
):

    validate_scope(scope)

    require(
        isinstance(policy, dict)
        and set(policy) == {
            "enabled",
            "ownerId",
            "clientId",
            "panelId",
            "planId",
            "trialId",
            "remoteLineId",
            "remoteOwnerId",
            "packageId",
            "connections",
            "durationValue",
            "durationUnit",
            "timezone",
            "endpointHash",
            "credentialHash",
            "validUntil"
        },
        "INVALID_POLICY"
    )

    require(
        policy["enabled"] is True,
        "RENEWAL_POLICY_DISABLED"
    )

    now = int(time.time())

    require(
        type(policy["validUntil"]) is int
        and now < policy["validUntil"],
        "RENEWAL_POLICY_EXPIRED"
    )

    require(
        isinstance(verified_context, dict)
        and verified_context.get("authenticated") is True
        and verified_context.get("ownerVerified") is True
        and verified_context.get("planVerified") is True
        and verified_context.get("explicitConfirmation") is True,
        "AUTHENTICATED_CONTEXT_REQUIRED"
    )

    for field in (
        "ownerId",
        "clientId",
        "panelId",
        "planId",
        "remoteLineId"
    ):

        require(
            job.get(field) == policy[field]
            and verified_context.get(field) == policy[field],
            "POLICY_JOB_MISMATCH"
        )

    for field in (
        "panelId",
        "planId",
        "trialId",
        "remoteLineId",
        "remoteOwnerId",
        "packageId",
        "connections",
        "timezone"
    ):

        require(
            scope[field] == policy[field]
            and verified_context.get(field) == policy[field],
            "POLICY_SCOPE_MISMATCH"
        )

    require(
        verified_context.get("requestId") == scope["requestId"]
        and job.get("requestId") == scope["requestId"]
        and verified_context.get("previousExpiry")
            == scope["previousExpiry"]
        and job.get("previousExpiry")
            == scope["previousExpiry"],
        "REQUEST_BINDING_MISMATCH"
    )

    require(
        type(policy["durationValue"]) is int
        and policy["durationValue"] == 1
        and policy["durationUnit"] == "months"
        and verified_context.get("durationValue") == 1
        and verified_context.get("durationUnit") == "months",
        "PLAN_DURATION_NOT_AUTHORIZED"
    )

    for field in (
        "endpointHash",
        "credentialHash"
    ):

        expected = policy[field]

        actual = verified_context.get(field)

        require(
            isinstance(expected, str)
            and isinstance(actual, str)
            and re.fullmatch(
                r"[a-f0-9]{64}",
                expected
            ) is not None
            and re.fullmatch(
                r"[a-f0-9]{64}",
                actual
            ) is not None
            and hmac.compare_digest(
                expected,
                actual
            ),
            "SERVER_IDENTITY_MISMATCH"
        )

    require(
        isinstance(preview, dict)
        and preview.get("success") is True
        and preview.get("writeEnabled") is False
        and preview.get("dispatchState") == "not_sent"
        and preview.get("credentialsValidated") is True
        and preview.get("restrictionCount") == 7,
        "INVALID_CONTRACT_PREVIEW"
    )

    for field in (
        "panelId",
        "planId",
        "trialId",
        "remoteLineId",
        "previousExpiry",
        "connections"
    ):

        require(
            preview.get(field) == scope[field],
            "PREVIEW_SCOPE_MISMATCH"
        )

    fingerprint = preview.get("contractHash")

    require(
        isinstance(fingerprint, str)
        and re.fullmatch(
            r"[a-f0-9]{64}",
            fingerprint
        ) is not None,
        "INVALID_CONTRACT_HASH"
    )

    expiry = preview.get("expectedExpiry")

    require(
        type(expiry) is int
        and expiry > scope["previousExpiry"]
        and expiry > now
        and expiry <= max(
            now,
            scope["previousExpiry"]
        ) + 32 * 86400,
        "EXPIRY_OUTSIDE_AUTHORIZATION"
    )

    base_epoch = preview.get("baseEpoch")

    require(
        type(base_epoch) is int
        and abs(now - base_epoch) <= 120,
        "STALE_CONTRACT"
    )

    return {

        "panelId": scope["panelId"],

        "planId": scope["planId"],

        "trialId": scope["trialId"],

        "remoteLineId": scope["remoteLineId"],

        "requestId": scope["requestId"],

        "contractHash": fingerprint,

        "expectedExpiry": expiry,

        "validUntil": min(
            now + 120,
            policy["validUntil"]
        )
    }

