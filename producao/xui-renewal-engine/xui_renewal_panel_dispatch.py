"""Scoped trial conversion executor for panel integration."""

import time
import hmac
import sqlite3

from pathlib import Path

from xui_protocols import open_connection

from xui_renewal_verify import (
    extract_line,
    parse_line
)

from xui_renewal_contract_v2 import (
    PRESERVED_FIELDS,
    restriction_proof
)

from xui_renewal_dispatch_v2 import (
    prepare_dispatch_preview
)

from xui_renewal_dispatch import (
    reserve_dispatch,
    post_edit_once,
    mark_confirmed
)











def require(condition, code):

    if not condition:

        raise ValueError(code)



def validate_scope(scope):

    from zoneinfo import ZoneInfo
    import re

    fields = {
        "panelId",
        "planId",
        "trialId",
        "remoteLineId",
        "remoteOwnerId",
        "requestId",
        "previousExpiry",
        "timezone",
        "packageId",
        "connections"
    }

    require(
        isinstance(scope, dict)
        and set(scope) == fields,
        "INVALID_RENEWAL_SCOPE"
    )

    for key in (
        "panelId",
        "planId",
        "trialId"
    ):

        require(
            isinstance(scope[key], str)
            and re.fullmatch(
                r"[a-z0-9]{15}",
                scope[key]
            ) is not None,
            "INVALID_LOCAL_IDENTIFIER"
        )

    for key in (
        "remoteLineId",
        "remoteOwnerId",
        "packageId"
    ):

        require(
            isinstance(scope[key], str)
            and re.fullmatch(
                r"[1-9][0-9]{0,9}",
                scope[key]
            ) is not None,
            "INVALID_REMOTE_IDENTIFIER"
        )

    require(
        isinstance(scope["requestId"], str)
        and re.fullmatch(
            r"[A-Za-z0-9_-]{16,64}",
            scope["requestId"]
        ) is not None,
        "INVALID_REQUEST_IDENTIFIER"
    )

    require(
        type(scope["previousExpiry"]) is int
        and 0 < scope["previousExpiry"] <= 4102444800,
        "INVALID_EXPIRY"
    )

    require(
        type(scope["connections"]) is int
        and 1 <= scope["connections"] <= 1000,
        "INVALID_CONNECTIONS"
    )

    require(
        isinstance(scope["timezone"], str)
        and 1 <= len(scope["timezone"]) <= 100,
        "INVALID_TIMEZONE"
    )

    ZoneInfo(scope["timezone"])



def read_state(
    client,
    username,
    password,
    scope
):

    LINE_ID = scope["remoteLineId"]
    OWNER_ID = scope["remoteOwnerId"]
    TIMEZONE = scope["timezone"]


    payload = client.request(
        "get_line",
        {"id": int(LINE_ID)}
    )

    state = parse_line(
        payload,
        LINE_ID,
        username,
        password,
        OWNER_ID,
        TIMEZONE
    )

    raw = extract_line(payload)

    require(
        all(key in raw for key in PRESERVED_FIELDS),
        "RESTRICTIONS_INCOMPLETE"
    )

    restrictions = {
        key: raw[key]
        for key in PRESERVED_FIELDS
    }

    return state, restrictions


def restrictions_are_default(restrictions):

    def empty(value):

        if value is None:
            return True

        if isinstance(value, str):

            return value.strip() in (
                "", "[]", "{}", "null"
            )

        return (
            isinstance(value, (list, dict))
            and len(value) == 0
        )

    def disabled(value):

        return (
            value is False
            or type(value) is int and value == 0
            or type(value) is str and value == "0"
        )

    for key in PRESERVED_FIELDS:

        value = restrictions[key]

        if key in (
            "is_restreamer",
            "is_isplock",
            "bypass_ua"
        ):

            if not disabled(value):
                return False

        elif not empty(value):

            return False

    return True


def execute_scoped(

    client,
    current,
    contract,
    password,
    restrictions,
    approval,
    db_path,
    scope

):

    reserved = False

    try:

        validate_scope(scope)

        PANEL_ID = scope["panelId"]
        PLAN_ID = scope["planId"]
        TRIAL_ID = scope["trialId"]
        LINE_ID = scope["remoteLineId"]
        OWNER_ID = scope["remoteOwnerId"]
        REQUEST_ID = scope["requestId"]
        PREVIOUS_EXPIRY = scope["previousExpiry"]
        TIMEZONE = scope["timezone"]


        require(
            isinstance(approval, dict)
            and set(approval) == {
                "panelId",
                "planId",
                "trialId",
                "remoteLineId",
                "requestId",
                "contractHash",
                "expectedExpiry",
                "validUntil"
            },
            "INVALID_APPROVAL"
        )

        require(

            approval["panelId"] == PANEL_ID

            and approval["planId"] == PLAN_ID

            and approval["trialId"] == TRIAL_ID

            and approval["remoteLineId"] == LINE_ID

            and approval["requestId"] == REQUEST_ID,

            "APPROVAL_SCOPE_MISMATCH"

        )

        now = int(time.time())

        require(

            type(approval["validUntil"]) is int

            and now <= approval["validUntil"] <= now + 300,

            "APPROVAL_EXPIRED"

        )

        require(

            current["remoteLineId"] == LINE_ID

            and current["ownerId"] == OWNER_ID

            and current["packageId"] == scope["packageId"]

            and current["connections"] == scope["connections"]

            and current["expiresAt"] == PREVIOUS_EXPIRY

            and type(current["isTrial"]) is bool

            and current["enabled"] is True

            and current["adminEnabled"] is True,

            "UNEXPECTED_ORIGINAL_STATE"

        )

        require(

            restrictions_are_default(restrictions),

            "CUSTOM_RESTRICTIONS_BLOCKED"

        )

        preview = prepare_dispatch_preview(

            PANEL_ID,
            client.endpoint,
            client.api_key,
            current,
            contract,
            password,
            restrictions

        )

        expected = contract["expected"]

        require(

            preview["success"] is True

            and preview["dispatchState"] == "not_sent"

            and hmac.compare_digest(

                preview["contractHash"],

                approval["contractHash"]

            )

            and expected["expectedExpiry"] ==
                approval["expectedExpiry"]

            and expected["expectedExpiry"] >
                current["expiresAt"],

            "CONTRACT_APPROVAL_MISMATCH"

        )

        actual, actual_restrictions = read_state(
            client,
            current["username"],
            password,
            scope
        )

        require(

            actual == current

            and restriction_proof(actual_restrictions) ==
                restriction_proof(restrictions),

            "REMOTE_STATE_CHANGED"

        )

        with sqlite3.connect(
            db_path,
            timeout=5
        ) as db:

            count = db.execute("""
                SELECT COUNT(*)
                FROM renewal_dispatches
                WHERE panel_id = ?
                  AND remote_line_id = ?
                  AND (
                      status != 'confirmed'
                      OR expected_expiry > ?
                      OR request_id = ?
                  )
            """, (
                PANEL_ID,
                LINE_ID,
                PREVIOUS_EXPIRY,
                REQUEST_ID
            )).fetchone()[0]

            require(
                count == 0,
                "PREVIOUS_RENEWAL_EXISTS"
            )

        require(

            int(time.time()) <= approval["validUntil"],

            "APPROVAL_EXPIRED_BEFORE_DISPATCH"

        )

        fingerprint = preview["contractHash"]

        reserve_dispatch(

            db_path,
            REQUEST_ID,
            PANEL_ID,
            LINE_ID,
            fingerprint,
            expected["expectedExpiry"]

        )

        reserved = True

        try:

            post_edit_once(

                lambda: open_connection(

                    client.endpoint,
                    client.approved_origin,
                    client.ip,
                    allow_http=client.allow_http

                ),

                client.path,
                client.api_key,
                contract["body"]

            )

        except Exception:

            # Never resend after an ambiguous result.
            pass

        after, after_restrictions = read_state(
            client,
            current["username"],
            password,
            scope
        )

        checks = {

            "remoteLineId":
                after["remoteLineId"] == LINE_ID,

            "owner":
                after["ownerId"] == OWNER_ID,

            "package":
                after["packageId"] == expected["packageId"],

            "expiry":
                after["expiresAt"] == expected["expectedExpiry"],

            "connections":
                after["connections"] == expected["connections"],

            "paid":
                after["isTrial"] is False,

            "enabled":
                after["enabled"] == current["enabled"],

            "adminEnabled":
                after["adminEnabled"] == current["adminEnabled"],

            "bouquets":
                after["bouquets"] == current["bouquets"],

            "outputs":
                after["outputs"] == current["outputs"],

            "restrictions":
                restriction_proof(after_restrictions) ==
                restriction_proof(restrictions)

        }

        differences = [
            field
            for field, valid in checks.items()
            if valid is not True
        ]

        if differences:

            return {

                "success": False,

                "code": "RENEWAL_RECONCILIATION_REQUIRED",

                "dispatchState": "uncertain",

                "differences": differences,

                "retryAllowed": False

            }

        mark_confirmed(
            db_path,
            REQUEST_ID,
            fingerprint
        )

        return {

            "success": True,

            "code": "XUI_RENEWAL_CONFIRMED",

            "dispatchState": "confirmed",

            "remoteLineId": LINE_ID,

            "planId": PLAN_ID,

            "requestId": REQUEST_ID,

            "expiresAt": after["expiresAt"],

            "isTrial": False,

            "credentialsPreserved": True,

            "restrictionsPreserved": True,

            "retryAllowed": False

        }

    except Exception:

        return {

            "success": False,

            "code": (

                "RENEWAL_RECONCILIATION_REQUIRED"

                if reserved else

                "RENEWAL_PRECONDITION_FAILED"

            ),

            "dispatchState": (

                "uncertain"

                if reserved else

                "not_sent"

            ),

            "retryAllowed": False

        }
