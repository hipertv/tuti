"""Gestor XUI - internal execution bridge.

Only local self-test operations are enabled.
No external HTTP requests are performed.
"""

import json
import pathlib
import signal
import sys

sys.dont_write_bytecode = True

sys.path.insert(
    0,
    str(pathlib.Path(__file__).resolve().parent)
)

import xui_transport as transport


def deadline(signum, frame):

    raise TimeoutError(
        "EXECUTION_DEADLINE"
    )


def emit(payload):

    sys.stdout.write(
        json.dumps(
            payload,
            ensure_ascii=True,
            separators=(",", ":")
        ) + "\n"
    )

    sys.stdout.flush()


def selftest():

    path, body = transport.build_payload(
        "clients",
        "FICTITIOUS_KEY",
        "fictitious_code",
        {
            "start": 0,
            "limit": 1
        }
    )

    assert path == "/fictitious_code/"
    assert b"action=get_lines" in body

    context = transport.tls_context()

    assert context.check_hostname

    return {
        "success": True,
        "code": "XUI_BRIDGE_READY",
        "transport": "native_https",
        "externalRequests": False,
        "writeOperations": False
    }


def main():

    signal.signal(
        signal.SIGALRM,
        deadline
    )

    signal.alarm(15)

    try:

        if (
            len(sys.argv) != 2
            or sys.argv[1] != "selftest"
        ):

            emit({
                "success": False,
                "code": "OPERATION_NOT_ALLOWED"
            })

            return

        emit(selftest())

    except TimeoutError:

        emit({
            "success": False,
            "code": "EXECUTION_TIMEOUT"
        })

    except Exception:

        emit({
            "success": False,
            "code": "BRIDGE_INTERNAL_ERROR"
        })

    finally:

        signal.alarm(0)


if __name__ == "__main__":

    main()
