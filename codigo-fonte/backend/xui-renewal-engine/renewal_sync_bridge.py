"""Private read-only interface for confirmed renewal evidence."""

import sys
import json
import re
import signal
from pathlib import Path

from renewal_sync_proof import read_proof


def require(condition, code):

    if not condition:
        raise ValueError(code)


def execute_request(payload):

    try:

        require(

            isinstance(payload, dict)

            and set(payload) == {

                "operation",

                "ownerId",

                "clientId",

                "requestId"

            },

            "INVALID_REQUEST_FIELDS"

        )

        if payload["operation"] == "finalize_sync":

            require(
                payload["ownerId"] == "!SEM_AUTORIZACAO_DE_ORIGEM!",
                "ACCESS_DENIED"
            )

            from renewal_live_reader import hold_read_connection
            from renewal_client import exchange

            database = Path(__file__).resolve().parent.parent / "data/data.db"

            with hold_read_connection(database):

                return exchange(payload)

        require(

            payload["operation"] ==
                "read_sync_proof",

            "OPERATION_NOT_ALLOWED"

        )

        require(

            payload["ownerId"] ==
                "!SEM_AUTORIZACAO_DE_ORIGEM!",

            "ACCESS_DENIED"

        )

        result = read_proof(

            payload["ownerId"],

            payload["clientId"],

            payload["requestId"]

        )

        return {

            **result,

            "writeEnabled": False,

            "retryAllowed": False

        }

    except ValueError as error:

        code = str(error)

        if not re.fullmatch(
            r"[A-Z0-9_]{3,80}",
            code
        ):

            code = "SYNC_PROOF_UNAVAILABLE"

        return {

            "success": False,

            "code": code,

            "writeEnabled": False,

            "retryAllowed": False

        }

    except Exception:

        return {

            "success": False,

            "code": "SYNC_PROOF_UNAVAILABLE",

            "writeEnabled": False,

            "retryAllowed": False

        }


def deadline(signum, frame):

    raise TimeoutError("SYNC_PROOF_TIMEOUT")


def main():

    signal.signal(
        signal.SIGALRM,
        deadline
    )

    signal.alarm(20)

    try:

        raw = sys.stdin.buffer.read(8193)

        if not 0 < len(raw) <= 8192:

            raise ValueError(
                "INVALID_REQUEST_SIZE"
            )

        result = execute_request(
            json.loads(raw.decode("utf-8"))
        )

    except Exception:

        result = {

            "success": False,

            "code": "SYNC_PROOF_UNAVAILABLE",

            "writeEnabled": False,

            "retryAllowed": False

        }

    finally:

        signal.alarm(0)

    output = json.dumps(

        result,

        separators=(",", ":"),

        ensure_ascii=True

    ).encode("utf-8")

    if len(output) > 8192:

        output = b'{"success":false,"code":"SYNC_PROOF_UNAVAILABLE","writeEnabled":false,"retryAllowed":false}'

    sys.stdout.buffer.write(output)

    sys.stdout.buffer.flush()


if __name__ == "__main__":

    main()
