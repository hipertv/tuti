"""Private read-only catalogue bridge."""

import json
import sys
import signal

from xui_gateway_client import exchange, failure


def deadline(signum, frame):

    raise TimeoutError()


def main():

    signal.signal(
        signal.SIGALRM,
        deadline
    )

    signal.alarm(30)

    try:

        raw = sys.stdin.buffer.read(8193)

        if not raw or len(raw) > 8192:
            raise ValueError()

        request = json.loads(raw)

        if not isinstance(request, dict):
            raise ValueError()

        if request.get("operation") not in (
            "packages",
            "bouquets",
            "package",
            "package_trial"
        ):

            result = failure(
                "OPERATION_NOT_ALLOWED"
            )

        else:

            result = exchange(request)

    except TimeoutError:

        result = failure(
            "EXECUTION_TIMEOUT"
        )

    except Exception:

        result = failure(
            "CATALOGUE_EXECUTION_FAILED"
        )

    finally:

        signal.alarm(0)

    print(json.dumps(
        result,
        separators=(",", ":"),
        ensure_ascii=True
    ))


if __name__ == "__main__":

    main()
