"""Private backend-to-worker dispatch bridge."""

import sys
import json
import signal

from pathlib import Path

from renewal_execution_adapter import (
    validate_request
)

from renewal_coordinated_transport import (
    coordinated_exchange
)


ROOT = Path(__file__).resolve().parent

MAX_INPUT = 8192

MAX_OUTPUT = 8192


def unavailable(code, state="not_sent"):

    return {

        "success": False,

        "code": code,

        "dispatchState": state,

        "retryAllowed": False

    }


def execute_request(payload):

    try:

        validate_request(payload)

        policy = json.loads(
            (ROOT / "policy.json").read_text()
        )

        if policy.get("enabled") is not True:

            return unavailable(
                "RENEWAL_POLICY_DISABLED"
            )

    except Exception:

        return unavailable(
            "RENEWAL_REQUEST_REJECTED"
        )

    try:

        result = coordinated_exchange(payload)

        if not isinstance(result, dict):

            raise ValueError(
                "INVALID_WORKER_RESPONSE"
            )

        if result.get("success") is True:

            if not (

                result.get("code") ==
                    "XUI_RENEWAL_CONFIRMED"

                and result.get("dispatchState") ==
                    "confirmed"

                and result.get("requestId") ==
                    payload["requestId"]

                and result.get("clientId") ==
                    payload["clientId"]

                and result.get("planId") ==
                    payload["planId"]

                and result.get("credentialsPreserved")
                    is True

                and result.get("restrictionsPreserved")
                    is True

                and result.get("isTrial") is False

                and result.get(
                    "localSynchronizationRequired"
                ) is True

                and result.get("retryAllowed") is False

                and type(result.get("expiresAt")) is int

            ):

                raise ValueError(
                    "INVALID_CONFIRMATION"
                )

            allowed = (

                "success",

                "code",

                "requestId",

                "clientId",

                "planId",

                "remoteLineId",

                "expiresAt",

                "isTrial",

                "credentialsPreserved",

                "restrictionsPreserved",

                "dispatchState",

                "localSynchronizationRequired",

                "retryAllowed"

            )

            return {

                key: result[key]

                for key in allowed

            }

        if (

            result.get("code") ==
                "RENEWAL_POLICY_DISABLED"

            and result.get("dispatchState") ==
                "not_sent"

        ):

            return unavailable(
                "RENEWAL_POLICY_DISABLED"
            )

        return unavailable(

            "RENEWAL_RECONCILIATION_REQUIRED",

            "unknown"

        )

    except Exception:

        return unavailable(

            "RENEWAL_RECONCILIATION_REQUIRED",

            "unknown"

        )


def deadline(signum, frame):

    raise TimeoutError(
        "RENEWAL_DEADLINE"
    )


def main():

    signal.signal(
        signal.SIGALRM,
        deadline
    )

    signal.alarm(85)

    try:

        raw = sys.stdin.buffer.read(
            MAX_INPUT + 1
        )

        if not 0 < len(raw) <= MAX_INPUT:

            result = unavailable(
                "INVALID_INPUT_SIZE"
            )

        else:

            payload = json.loads(
                raw.decode("utf-8")
            )

            result = execute_request(payload)

    except Exception:

        result = unavailable(

            "RENEWAL_RECONCILIATION_REQUIRED",

            "unknown"

        )

    finally:

        signal.alarm(0)

    output = json.dumps(

        result,

        separators=(",", ":"),

        ensure_ascii=True

    ).encode("utf-8")

    if len(output) > MAX_OUTPUT:

        output = json.dumps(

            unavailable(

                "RENEWAL_RECONCILIATION_REQUIRED",

                "unknown"

            )

        ).encode("utf-8")

    sys.stdout.buffer.write(output)

    sys.stdout.buffer.flush()


if __name__ == "__main__":

    main()

