"""Fail-closed authorization for CAT146 trial dispatch."""

import hashlib
import hmac
import json
import os
import re
import stat
import time

from pathlib import Path


class DispatchPolicyError(Exception):
    pass


POLICY_PATH = Path(
    "/opt/gestor-saas-multiagente/domain-v1/"
    "xui-engine/cat146-dispatch-policy.json"
)


def fail():

    raise DispatchPolicyError(
        "CAT146_AUTHORIZATION_REQUIRED"
    )


def endpoint_fingerprint(endpoint):

    if (
        not isinstance(endpoint, str)
        or not 1 <= len(endpoint) <= 500
    ):
        fail()

    return hashlib.sha256(
        endpoint.encode("utf-8")
    ).hexdigest()


def credential_fingerprint(api_key):

    if (
        not isinstance(api_key, str)
        or not 1 <= len(api_key) <= 512
    ):
        fail()

    return hashlib.sha256(
        api_key.encode("utf-8")
    ).hexdigest()


def load_policy(path=POLICY_PATH):

    flags = (
        os.O_RDONLY |
        os.O_NOFOLLOW |
        os.O_CLOEXEC |
        os.O_NONBLOCK
    )

    try:

        fd = os.open(path, flags)

        with os.fdopen(fd, "rb") as stream:

            info = os.fstat(stream.fileno())

            if (
                not stat.S_ISREG(info.st_mode)
                or info.st_uid != 0
                or info.st_mode & 0o022
                or not 1 <= info.st_size <= 65536
            ):
                fail()

            raw = stream.read(65537)

            if len(raw) > 65536:
                fail()

            policy = json.loads(raw)

    except Exception:

        fail()

    if (
        not isinstance(policy, dict)
        or set(policy) != {"version", "rules"}
        or type(policy["version"]) is not int
        or policy["version"] != 1
        or not isinstance(policy["rules"], list)
        or len(policy["rules"]) > 256
    ):
        fail()

    return policy


def authorize_dispatch(
    policy,
    endpoint,
    api_key,
    package_id,
    duration_seconds,
    connections
):

    if (
        not isinstance(policy, dict)
        or type(policy.get("version")) is not int
        or policy.get("version") != 1
        or not isinstance(policy.get("rules"), list)
        or len(policy["rules"]) > 256
        or not isinstance(package_id, str)
        or not re.fullmatch(
            r"[1-9][0-9]{0,9}", package_id
        )
        or int(package_id) > 2147483647
        or type(duration_seconds) is not int
        or not 60 <= duration_seconds <= 604800
        or type(connections) is not int
        or not 1 <= connections <= 1000
    ):
        fail()

    endpoint_hash = endpoint_fingerprint(
        endpoint
    )

    credential_hash = credential_fingerprint(
        api_key
    )

    expected = {
        "enabled",
        "profile",
        "endpointHash",
        "credentialHash",
        "packageId",
        "maxDurationSeconds",
        "maxConnections",
        "validUntil"
    }

    matches = 0

    now = int(time.time())

    for rule in policy["rules"]:

        if (
            not isinstance(rule, dict)
            or set(rule) != expected
        ):
            fail()

        if (
            rule["enabled"] is not True
            or rule["profile"] != "cat146"
        ):
            continue

        if (
            not isinstance(rule["endpointHash"], str)
            or not isinstance(rule["credentialHash"], str)
            or not re.fullmatch(
                r"[0-9a-f]{64}",
                rule["endpointHash"]
            )
            or not re.fullmatch(
                r"[0-9a-f]{64}",
                rule["credentialHash"]
            )
            or type(rule["validUntil"]) is not int
            or rule["validUntil"] <= now
            or type(rule["maxDurationSeconds"]) is not int
            or not 60 <= rule["maxDurationSeconds"] <= 604800
            or type(rule["maxConnections"]) is not int
            or not 1 <= rule["maxConnections"] <= 1000
        ):
            continue

        if (
            hmac.compare_digest(
                rule["endpointHash"],
                endpoint_hash
            )
            and hmac.compare_digest(
                rule["credentialHash"],
                credential_hash
            )
            and rule["packageId"] == package_id
            and duration_seconds <=
                rule["maxDurationSeconds"]
            and connections <=
                rule["maxConnections"]
        ):

            matches += 1

    if matches != 1:
        fail()

    return True
