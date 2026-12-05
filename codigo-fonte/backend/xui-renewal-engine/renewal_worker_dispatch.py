"""Private dispatch entry point; never retries remote writes."""

import json
import re

from pathlib import Path

from renewal_execution_adapter import execute

from renewal_client_factory import create_client

ROOT = Path(__file__).resolve().parent


def dispatch(request):

    try:

        policy = json.loads(
            (ROOT / "policy.json").read_text()
        )

    except Exception:

        return {

            "success": False,

            "code": "RENEWAL_POLICY_UNAVAILABLE",

            "writeEnabled": False,

            "dispatchState": "not_sent",

            "retryAllowed": False

        }

    if policy.get("enabled") is not True:

        return {

            "success": False,

            "code": "RENEWAL_POLICY_DISABLED",

            "writeEnabled": False,

            "dispatchState": "not_sent",

            "retryAllowed": False

        }

    request_id = request.get("requestId")

    try:

        result = execute(
            request,
            create_client
        )

        if (

            isinstance(result, dict)

            and result.get("success") is True

            and result.get("code") ==
                "XUI_RENEWAL_CONFIRMED"

            and result.get("requestId") ==
                request_id

            and result.get("credentialsPreserved")
                is True

            and result.get("restrictionsPreserved")
                is True

            and result.get("isTrial") is False

            and result.get("localSynchronizationRequired")
                is True

            and result.get("retryAllowed") is False

        ):

            fields = (

                "success",

                "code",

                "requestId",

                "clientId",

                "remoteLineId",

                "planId",

                "expiresAt",

                "isTrial",

                "credentialsPreserved",

                "restrictionsPreserved",

                "localSynchronizationRequired",

                "retryAllowed"

            )

            return {

                **{
                    key: result[key]
                    for key in fields
                },

                "dispatchState": "confirmed"

            }

    except Exception:

        pass

    # Once execution has been entered, an exception
    # cannot prove that no remote write occurred.

    response = {

        "success": False,

        "code": "RENEWAL_RECONCILIATION_REQUIRED",

        "dispatchState": "unknown",

        "retryAllowed": False

    }

    if (

        isinstance(request_id, str)

        and re.fullmatch(
            r"[A-Za-z0-9_-]{16,64}",
            request_id
        )

    ):

        response["requestId"] = request_id

    return response

