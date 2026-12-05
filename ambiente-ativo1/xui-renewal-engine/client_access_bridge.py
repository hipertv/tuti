"""Private bridge for client access verification."""

import sys
import json
import signal

from pathlib import Path

ROOT = Path(
    "/opt/gestor-saas-multiagente/domain-v1"
)

sys.path.insert(
    0, str(ROOT / "xui-renewal-engine")
)

from renewal_client import exchange
from renewal_live_reader import hold_read_connection
from client_access_verify import (
    validate_payload,
    failure
)


def timeout(*args):

    raise TimeoutError()


def main():

    signal.signal(
        signal.SIGALRM, timeout
    )

    signal.alarm(45)

    try:

        raw = sys.stdin.buffer.read(8193)

        if not raw or len(raw) > 8192:

            raise ValueError(
                "INVALID_REQUEST_SIZE"
            )

        payload = json.loads(raw)

        validate_payload(payload)

        with hold_read_connection(
            ROOT / "data/data.db"
        ):

            result = exchange(payload)

        if (
            not isinstance(result, dict)
            or result.get("writeEnabled") is not False
        ):

            raise ValueError(
                "INVALID_ACCESS_RESPONSE"
            )

        if result.get("success") is True:

            if (
                result.get("code") !=
                    "CLIENT_ACCESS_VERIFIED"
                or result.get("remoteVerified") is not True
                or result.get("clientId") !=
                    payload["clientId"]
            ):

                raise ValueError(
                    "INVALID_ACCESS_RESPONSE"
                )

            allowed = {
                "success",
                "code",
                "clientId",
                "remoteLineId",
                "expiresAt",
                "connections",
                "isTrial",
                "enabled",
                "adminEnabled",
                "remoteVerified",
                "writeEnabled"
            }

            if set(result) != allowed:

                raise ValueError(
                    "INVALID_ACCESS_RESPONSE"
                )

        else:

            allowed_errors = {
                "ACCESS_DENIED",
                "CLIENT_NOT_AVAILABLE",
                "CLIENT_DATA_CHANGED",
                "ACCESS_BINDING_MISMATCH",
                "REMOTE_CREDENTIAL_MISMATCH",
                "REMOTE_OWNER_MISMATCH",
                "REMOTE_LINE_ID_MISMATCH"
            }

            code = result.get("code")

            result = failure(
                code if code in allowed_errors
                else "ACCESS_VERIFICATION_UNAVAILABLE"
            )

    except Exception:

        result = failure(
            "ACCESS_VERIFICATION_UNAVAILABLE"
        )

    finally:

        signal.alarm(0)

    print(json.dumps(
        result,
        separators=(",", ":"),
        allow_nan=False
    ))


if __name__ == "__main__":

    main()
