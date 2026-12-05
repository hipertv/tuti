"""Restricted execution adapter for authenticated renewal requests."""

import sys
import json
import time
import hashlib
import hmac
import re
import sqlite3

from commercial_authorization import resolve_policy
from commercial_history import check_history

from pathlib import Path

ROOT = Path(__file__).resolve().parent

sys.path.append(
    str(ROOT.parent / "xui-engine")
)

from renewal_intent import (
    consume_intent,
    digest
)

from xui_renewal_panel_binding import (
    load_binding
)

from xui_renewal_panel_controller import (
    run_renewal
)

from xui_renewal_panel_authorization import (
    authorize_renewal
)

DATABASE = ROOT.parent / "data/data.db"

STATE = Path(
    "/srv/gestor-isolado/state/gestor-xui-renewal"
)

INTENTS = STATE / "renewal-intents.sqlite3"

JOBS = STATE / "renewal-jobs.sqlite3"

DISPATCH = Path(
    "/srv/gestor-isolado/state/gestor-xui-dispatch/"
    "renewal.sqlite3"
)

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


def validate_request(request):

    require(
        isinstance(request, dict)
        and set(request) == {
            "operation",
            "ownerId",
            "clientId",
            "planId",
            "requestId",
            "endpoint",
            "apiKey",
            "allowHttp",
            "username",
            "password"
        },
        "INVALID_EXECUTION_FIELDS"
    )

    require(
        request["operation"] ==
            "renewal_panel_dispatch",
        "INVALID_OPERATION"
    )

    require(
        request["ownerId"] == OWNER,
        "ACCESS_DENIED"
    )

    for field in (
        "ownerId",
        "clientId",
        "planId"
    ):

        require(
            isinstance(request[field], str)
            and re.fullmatch(
                r"[a-z0-9]{15}",
                request[field]
            ) is not None,
            "INVALID_RECORD_ID"
        )

    require(
        isinstance(request["requestId"], str)
        and re.fullmatch(
            r"[A-Za-z0-9_-]{16,64}",
            request["requestId"]
        ) is not None,
        "INVALID_REQUEST_ID"
    )

    require(
        isinstance(request["endpoint"], str)
        and 1 <= len(request["endpoint"]) <= 500
        and isinstance(request["apiKey"], str)
        and 1 <= len(request["apiKey"]) <= 512
        and type(request["allowHttp"]) is bool,
        "INVALID_SERVER_CREDENTIALS"
    )

    require(
        isinstance(request["username"], str)
        and re.fullmatch(
            r"[A-Za-z0-9]{8,32}",
            request["username"]
        ) is not None
        and isinstance(request["password"], str)
        and re.fullmatch(
            r"[A-Za-z0-9]{12,64}",
            request["password"]
        ) is not None,
        "INVALID_CLIENT_CREDENTIALS"
    )


def load_policy():

    policy = json.loads(
        (ROOT / "policy.json").read_text()
    )

    require(
        isinstance(policy, dict)
        and policy.get("enabled") is True,
        "RENEWAL_POLICY_DISABLED"
    )

    return policy


def verify_policy(
    request,
    binding,
    policy
):

    now = int(time.time())

    scope = binding["scope"]

    job = binding["job"]

    require(
        policy.get("enabled") is True
        and type(policy.get("validUntil")) is int
        and now < policy["validUntil"],
        "RENEWAL_POLICY_NOT_ACTIVE"
    )

    for field in (
        "ownerId",
        "clientId",
        "panelId",
        "planId",
        "remoteLineId"
    ):

        require(
            policy.get(field) == job[field],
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
            policy.get(field) == scope[field],
            "POLICY_SCOPE_MISMATCH"
        )

    require(
        policy.get("durationValue") ==
            binding["durationValue"]
        and policy.get("durationUnit") ==
            binding["durationUnit"],
        "POLICY_DURATION_MISMATCH"
    )

    for field, value in (

        (
            "endpointHash",
            request["endpoint"]
        ),

        (
            "credentialHash",
            request["apiKey"]
        )

    ):

        require(
            isinstance(policy.get(field), str)
            and hmac.compare_digest(
                policy[field],
                fingerprint(value)
            ),
            "POLICY_SERVER_MISMATCH"
        )


def verify_original_diary(binding):

    scope = binding["scope"]

    with sqlite3.connect(
        DISPATCH.resolve().as_uri() + "?mode=ro",
        uri=True,
        timeout=5
    ) as db:

        count = db.execute("""
            SELECT COUNT(*)
            FROM renewal_dispatches
            WHERE panel_id = ?
              AND remote_line_id = ?
        """, (

            scope["panelId"],

            scope["remoteLineId"]

        )).fetchone()[0]

    require(
        count == 0,
        "EXISTING_RENEWAL_HISTORY"
    )


def execute(
    request,
    client_factory
):

    policy = load_policy()

    validate_request(request)

    require(
        callable(client_factory),
        "CLIENT_FACTORY_REQUIRED"
    )

    binding = load_binding(

        DATABASE,

        request["ownerId"],

        request["clientId"],

        request["planId"],

        request["requestId"]

    )

    policy = resolve_policy(
        request,
        binding,
        policy
    )

    verify_policy(
        request,
        binding,
        policy
    )

    check_history(
        DISPATCH,
        JOBS,
        binding,
        request["requestId"]
    )

    client = client_factory(

        request["endpoint"],

        request["apiKey"],

        request["allowHttp"]

    )

    require(
        consume_intent(
            INTENTS,
            binding
        ) is True,
        "RENEWAL_INTENT_NOT_AUTHORIZED"
    )

    original_binding_hash = digest(binding)

    scope = binding["scope"]

    job = binding["job"]

    def authorize_contract(
        actual_scope,
        actual_job,
        preview
    ):

        fresh = load_binding(

            DATABASE,

            request["ownerId"],

            request["clientId"],

            request["planId"],

            request["requestId"]

        )

        require(
            hmac.compare_digest(
                original_binding_hash,
                digest(fresh)
            ),
            "CLIENT_OR_PLAN_CHANGED"
        )

        fresh_policy = resolve_policy(
            request,
            fresh,
            load_policy()
        )

        check_history(
            DISPATCH,
            JOBS,
            fresh,
            request["requestId"]
        )

        verify_policy(
            request,
            fresh,
            fresh_policy
        )

        require(
            actual_scope == fresh["scope"]
            and actual_job == fresh["job"],
            "CONTRACT_BINDING_CHANGED"
        )

        context = {

            **actual_scope,

            **actual_job,

            "authenticated": True,

            "ownerVerified": True,

            "planVerified": True,

            "explicitConfirmation": True,

            "durationValue":
                fresh["durationValue"],

            "durationUnit":
                fresh["durationUnit"],

            "endpointHash":
                fingerprint(request["endpoint"]),

            "credentialHash":
                fingerprint(request["apiKey"])

        }

        return authorize_renewal(

            actual_scope,

            actual_job,

            preview,

            context,

            fresh_policy

        )

    return run_renewal(

        client,

        scope,

        job,

        request["username"],

        request["password"],

        binding["durationValue"],

        binding["durationUnit"],

        JOBS,

        DISPATCH,

        authorize_contract

    )

