"""Commercial renewal authorization."""

import time
import hashlib
import hmac
import re


OWNER = "!SEM_AUTORIZACAO_DE_ORIGEM!"


def require(condition, code):

    if not condition:

        raise ValueError(code)


def fingerprint(value):

    require(
        isinstance(value, str)
        and bool(value),
        "INVALID_SERVER_IDENTITY"
    )

    return hashlib.sha256(
        value.encode("utf-8")
    ).hexdigest()


def resolve_policy(
    request,
    binding,
    commercial_policy
):

    require(
        isinstance(commercial_policy, dict)
        and set(commercial_policy) == {
            "enabled",
            "version",
            "ownerId",
            "rules"
        }
        and commercial_policy["enabled"] is True
        and commercial_policy["version"] == 2,
        "COMMERCIAL_POLICY_DISABLED"
    )

    scope = binding["scope"]
    job = binding["job"]

    require(
        commercial_policy["ownerId"] == OWNER
        and request["ownerId"] == OWNER
        and job["ownerId"] == OWNER,
        "ACCESS_DENIED"
    )

    for field in (
        "clientId",
        "planId",
        "requestId"
    ):

        require(
            request[field] == job[field],
            "REQUEST_BINDING_MISMATCH"
        )

    for field in (
        "panelId",
        "planId",
        "remoteLineId",
        "requestId",
        "previousExpiry"
    ):

        require(
            scope[field] == job[field],
            "SCOPE_BINDING_MISMATCH"
        )

    require(
        binding["durationValue"] == 1
        and binding["durationUnit"] == "months",
        "PLAN_DURATION_NOT_AUTHORIZED"
    )

    require(
        type(scope["connections"]) is int
        and 1 <= scope["connections"] <= 1000,
        "INVALID_CONNECTIONS"
    )

    rules = commercial_policy["rules"]

    require(
        isinstance(rules, list)
        and 1 <= len(rules) <= 1000,
        "INVALID_COMMERCIAL_RULES"
    )

    endpoint_hash = fingerprint(
        request["endpoint"]
    )

    credential_hash = fingerprint(
        request["apiKey"]
    )

    matches = []

    for rule in rules:

        require(
            isinstance(rule, dict)
            and set(rule) == {
                "panelId",
                "packageId",
                "endpointHash",
                "credentialHash",
                "maxConnections"
            },
            "INVALID_COMMERCIAL_RULE"
        )

        for field in (
            "endpointHash",
            "credentialHash"
        ):

            require(
                isinstance(rule[field], str)
                and re.fullmatch(
                    r"[a-f0-9]{64}",
                    rule[field]
                ) is not None,
                "INVALID_SERVER_FINGERPRINT"
            )

        require(
            type(rule["maxConnections"]) is int
            and 1 <= rule["maxConnections"] <= 1000,
            "INVALID_CONNECTION_LIMIT"
        )

        if (
            rule["panelId"] == scope["panelId"]
            and rule["packageId"] == scope["packageId"]
            and scope["connections"] <= rule["maxConnections"]
            and hmac.compare_digest(
                rule["endpointHash"],
                endpoint_hash
            )
            and hmac.compare_digest(
                rule["credentialHash"],
                credential_hash
            )
        ):

            matches.append(rule)

    require(
        len(matches) == 1,
        "SERVER_OR_PACKAGE_NOT_AUTHORIZED"
    )

    # Individual approval generated automatically.
    # Permanent account permission remains separate.

    return {

        "enabled": True,

        "ownerId": job["ownerId"],
        "clientId": job["clientId"],

        "panelId": scope["panelId"],
        "planId": scope["planId"],
        "trialId": scope["trialId"],

        "remoteLineId": scope["remoteLineId"],
        "remoteOwnerId": scope["remoteOwnerId"],

        "packageId": scope["packageId"],
        "connections": scope["connections"],

        "durationValue": binding["durationValue"],
        "durationUnit": binding["durationUnit"],

        "timezone": scope["timezone"],

        "endpointHash": endpoint_hash,
        "credentialHash": credential_hash,

        "validUntil": int(time.time()) + 120

    }
