"""Bridge between the existing XUI route and private gateway."""

import json
import signal
import sys

from xui_gateway_client import exchange, failure


def deadline(signum, frame):
    raise TimeoutError()


def main():

    signal.signal(signal.SIGALRM, deadline)
    signal.alarm(30)

    try:

        if len(sys.argv) != 1:
            raise ValueError()

        raw = sys.stdin.buffer.read(8193)

        if not raw or len(raw) > 8192:
            raise ValueError()

        data = json.loads(raw)

        if (
            not isinstance(data, dict)
            or set(data) != {
                "endpoint",
                "apiKey",
                "allowHttp"
            }
        ):

            raise ValueError()

        request = {
            "operation": "preflight",
            "endpoint": data["endpoint"],
            "apiKey": data["apiKey"],
            "allowHttp": data["allowHttp"]
        }

        result = exchange(request)

    except TimeoutError:

        result = failure("EXECUTION_TIMEOUT")

    except (
        ValueError,
        TypeError,
        RecursionError
    ):

        result = failure("INVALID_REQUEST")

    except OSError:

        result = failure("GATEWAY_UNAVAILABLE")

    except Exception:

        result = failure("CONNECTION_FAILED")

    finally:

        signal.alarm(0)

    print(json.dumps(
        result,
        separators=(",", ":")
    ))


if __name__ == "__main__":
    main()
