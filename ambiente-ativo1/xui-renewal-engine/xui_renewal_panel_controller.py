"""Internal renewal controller. Not a public authorization endpoint."""

import time

from xui_renewal_jobs import (
    create_job,
    transition,
    get_owned_job
)

from xui_renewal_panel_prepare import (
    prepare_panel_renewal
)

from xui_renewal_panel_dispatch import (
    execute_scoped,
    validate_scope
)


def require(condition, code):

    if not condition:
        raise ValueError(code)


def run_renewal(
    client,
    scope,
    job,
    username,
    password,
    duration_value,
    duration_unit,
    jobs_db,
    dispatch_db,
    authorize_contract
):

    validate_scope(scope)

    require(
        callable(authorize_contract),
        "AUTHORIZATION_REQUIRED"
    )

    for field in (
        "requestId",
        "panelId",
        "planId",
        "remoteLineId",
        "previousExpiry"
    ):

        require(
            scope[field] == job[field],
            "JOB_SCOPE_MISMATCH"
        )

    request_id = scope["requestId"]

    created = create_job(
        jobs_db,
        job
    )

    if not created:

        return {
            "success": False,
            "code": "RENEWAL_ALREADY_REGISTERED",
            "retryAllowed": False,
            "job": get_owned_job(
                jobs_db,
                request_id,
                job["ownerId"]
            )
        }

    state = "pending"

    try:

        transition(
            jobs_db,
            request_id,
            state,
            "preparing"
        )

        state = "preparing"

        prepared = prepare_panel_renewal(
            client,
            scope,
            username,
            password,
            duration_value,
            duration_unit,
            int(time.time())
        )

        preview = prepared["preview"]

        require(
            preview["success"] is True
            and preview["writeEnabled"] is False
            and preview["dispatchState"] == "not_sent",
            "INVALID_RENEWAL_PREVIEW"
        )

        expected = preview["expectedExpiry"]

        fingerprint = preview["contractHash"]

        transition(
            jobs_db,
            request_id,
            state,
            "prepared",
            expected_expiry=expected,
            contract_hash=fingerprint
        )

        state = "prepared"

        # Authorization must be supplied by a trusted
        # server-side implementation, never the browser.

        approval = authorize_contract(
            dict(scope),
            dict(job),
            dict(preview)
        )

        require(
            isinstance(approval, dict),
            "AUTHORIZATION_DENIED"
        )

        require(
            approval.get("requestId") == request_id
            and approval.get("panelId") == scope["panelId"]
            and approval.get("planId") == scope["planId"]
            and approval.get("trialId") == scope["trialId"]
            and approval.get("remoteLineId") == scope["remoteLineId"]
            and approval.get("contractHash") == fingerprint
            and approval.get("expectedExpiry") == expected,
            "AUTHORIZATION_SCOPE_MISMATCH"
        )

        now = int(time.time())

        require(
            type(approval.get("validUntil")) is int
            and now <= approval["validUntil"] <= now + 300,
            "AUTHORIZATION_EXPIRED"
        )

        transition(
            jobs_db,
            request_id,
            state,
            "dispatching"
        )

        state = "dispatching"

        result = execute_scoped(
            client,
            prepared["current"],
            prepared["contract"],
            password,
            prepared["restrictions"],
            approval,
            dispatch_db,
            scope
        )

        confirmed = (
            isinstance(result, dict)
            and result.get("success") is True
            and result.get("code") == "XUI_RENEWAL_CONFIRMED"
            and result.get("dispatchState") == "confirmed"
            and result.get("remoteLineId") == scope["remoteLineId"]
            and result.get("planId") == scope["planId"]
            and result.get("requestId") == request_id
            and result.get("expiresAt") == expected
            and result.get("isTrial") is False
            and result.get("credentialsPreserved") is True
            and result.get("restrictionsPreserved") is True
        )

        if not confirmed:

            transition(
                jobs_db,
                request_id,
                state,
                "uncertain",
                error_code="RENEWAL_RECONCILIATION_REQUIRED"
            )

            return {
                "success": False,
                "code": "RENEWAL_RECONCILIATION_REQUIRED",
                "requestId": request_id,
                "retryAllowed": False
            }

        transition(
            jobs_db,
            request_id,
            state,
            "confirmed"
        )

        state = "confirmed"

        return {
            "success": True,
            "code": "XUI_RENEWAL_CONFIRMED",
            "requestId": request_id,
            "clientId": job["clientId"],
            "remoteLineId": scope["remoteLineId"],
            "planId": scope["planId"],
            "expiresAt": expected,
            "isTrial": False,
            "credentialsPreserved": True,
            "restrictionsPreserved": True,
            "localSynchronizationRequired": True,
            "retryAllowed": False
        }

    except Exception:

        if state in (
            "pending",
            "preparing",
            "prepared"
        ):

            transition(
                jobs_db,
                request_id,
                state,
                "rejected",
                error_code="RENEWAL_PRECONDITION_FAILED"
            )

            return {
                "success": False,
                "code": "RENEWAL_PRECONDITION_FAILED",
                "requestId": request_id,
                "retryAllowed": False
            }

        if state == "dispatching":

            transition(
                jobs_db,
                request_id,
                state,
                "uncertain",
                error_code="RENEWAL_RECONCILIATION_REQUIRED"
            )

        return {
            "success": False,
            "code": "RENEWAL_RECONCILIATION_REQUIRED",
            "requestId": request_id,
            "retryAllowed": False
        }

