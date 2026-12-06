"""Explicit, restricted XUI renewal authorization."""

import hashlib
import json
import os
import re
import stat
import time

from pathlib import Path


POLICY_FILE = Path(
    "/opt/gestor-saas-multiagente/"
    "domain-v1/xui-engine/renewal-policy.json"
)


class RenewalPolicyError(RuntimeError):
    pass


def fail(code):

    raise RenewalPolicyError(code)


def digest(value):

    if not isinstance(value, str) or not value:

        fail("INVALID_AUTHORIZATION_BINDING")

    return hashlib.sha256(
        value.encode("utf-8")
    ).hexdigest()


def load_policy(path=POLICY_FILE):

    fd = os.open(
        path,
        os.O_RDONLY | os.O_NOFOLLOW
    )

    with os.fdopen(fd, "rb") as file:

        info = os.fstat(file.fileno())

        if (
            not stat.S_ISREG(info.st_mode)
            or info.st_uid != 0
            or info.st_mode & 0o022
            or info.st_size > 65536
        ):

            fail("INSECURE_RENEWAL_POLICY")

        raw = file.read(65537)

    if len(raw) > 65536:

        fail("RENEWAL_POLICY_TOO_LARGE")

    policy = json.loads(raw)

    if (
        not isinstance(policy, dict)
        or set(policy) != {"version", "rules"}
        or type(policy["version"]) is not int
        or policy["version"] != 1
        or not isinstance(policy["rules"], list)
        or len(policy["rules"]) > 256
    ):

        fail("INVALID_RENEWAL_POLICY")

    return policy


def authorize(
    policy,
    panel_id,
    plan_id,
    trial_id,
    remote_line_id,
    endpoint,
    api_key,
    package_id,
    duration_value,
    duration_unit,
    connections,
    expected_expiry,
    now=None
):

    if now is None:

        now = int(time.time())

    if type(now) is not int:

        fail("INVALID_AUTHORIZATION_TIME")

    for value in (
        panel_id,
        plan_id,
        trial_id
    ):

        if (
            not isinstance(value, str)
            or not re.fullmatch(
                r"[A-Za-z0-9_-]{15,64}",
                value
            )
        ):

            fail("INVALID_LOCAL_BINDING")

    for value in (
        remote_line_id,
        package_id
    ):

        if (
            not isinstance(value, str)
            or not re.fullmatch(
                r"[1-9][0-9]{0,9}",
                value
            )
        ):

            fail("INVALID_REMOTE_BINDING")

    if (
        type(duration_value) is not int
        or not 1 <= duration_value <= 366
        or duration_unit not in (
            "minutes", "hours", "days",
            "months", "years"
        )
        or type(connections) is not int
        or not 1 <= connections <= 1000
        or type(expected_expiry) is not int
        or not now < expected_expiry <= 4102444800
    ):

        fail("INVALID_RENEWAL_TERMS")

    required = {

        "enabled",

        "operation",

        "panelId",

        "planId",

        "trialId",

        "remoteLineId",

        "endpointHash",

        "credentialHash",

        "packageId",

        "durationValue",

        "durationUnit",

        "connections",

        "expectedExpiry",

        "validUntil"

    }

    matches = []

    for rule in policy["rules"]:

        if (
            not isinstance(rule, dict)
            or set(rule) != required
        ):

            fail("INVALID_RENEWAL_RULE")

        if (
            type(rule["validUntil"]) is not int
            or type(rule["expectedExpiry"]) is not int
            or type(rule["durationValue"]) is not int
            or type(rule["connections"]) is not int
        ):

            fail("INVALID_RENEWAL_RULE")

        if (

            rule["enabled"] is True

            and rule["operation"] ==
                "trial_conversion"

            and rule["panelId"] == panel_id

            and rule["planId"] == plan_id

            and rule["trialId"] == trial_id

            and rule["remoteLineId"] ==
                remote_line_id

            and rule["endpointHash"] ==
                digest(endpoint)

            and rule["credentialHash"] ==
                digest(api_key)

            and rule["packageId"] == package_id

            and rule["durationValue"] ==
                duration_value

            and rule["durationUnit"] ==
                duration_unit

            and rule["connections"] ==
                connections

            and rule["expectedExpiry"] ==
                expected_expiry

            and now < rule["validUntil"]

            and rule["validUntil"] <= now + 900

        ):

            matches.append(rule)

    if len(matches) != 1:

        fail("RENEWAL_AUTHORIZATION_REQUIRED")

    return True
