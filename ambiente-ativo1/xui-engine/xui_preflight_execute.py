"""Private executor for read-only XUI registration."""

import json
import os
import signal
import stat
import sys

from xui_protocols import parse_endpoint
from xui_authorization import authorize_from_policy
from xui_preflight import preflight
from xui_transport import TransportError

POLICY_FILE = (
    "/opt/gestor-saas-multiagente/"
    "domain-v1/xui-private/"
    "preflight-destinations.json"
)

MAX_REQUEST = 8192
MAX_POLICY = 65536

SAFE_ERRORS = frozenset({
    "INVALID_ENDPOINT",
    "INVALID_ENDPOINT_PATH",
    "INVALID_PROTOCOL",
    "INVALID_HOST",
    "INVALID_API_KEY",
    "INVALID_DESTINATION_IP",
    "INVALID_DESTINATION_POLICY",
    "DESTINATION_NOT_AUTHORIZED",
    "DESTINATION_IP_MISMATCH",
    "HTTP_CONSENT_REQUIRED",
    "ACCESS_CODE_REQUIRED",
    "ACCESS_DENIED",
    "GROUPS_NOT_CONFIRMED",
    "GROUP_LIMIT_EXCEEDED",
    "TLS_CERTIFICATE_INVALID",
    "CONNECTION_TIMEOUT",
    "CONNECTION_FAILED",
    "EXECUTION_TIMEOUT",
    "INVALID_JSON_RESPONSE",
    "UPSTREAM_HTTP_ERROR",
    "REDIRECT_BLOCKED",
    "RATE_LIMITED",
    "API_REJECTED",
    "RESPONSE_TOO_LARGE",
    "INVALID_REQUEST",
    "POLICY_UNAVAILABLE"
})


def fail(code):

    return {
        "success": False,
        "connectionVerified": False,
        "code": code
    }


def deadline(signum, frame):

    raise TransportError(
        "EXECUTION_TIMEOUT"
    )


def read_policy(path=POLICY_FILE):

    try:

        fd = os.open(
            path,
            os.O_RDONLY |
            os.O_NOFOLLOW |
            os.O_CLOEXEC |
            os.O_NONBLOCK
        )

        with os.fdopen(fd, "rb") as stream:

            info = os.fstat(
                stream.fileno()
            )

            if (
                not stat.S_ISREG(info.st_mode)
                or info.st_uid != 0
                or info.st_mode & 0o027
                or info.st_size > MAX_POLICY
            ):

                raise ValueError()

            raw = stream.read(
                MAX_POLICY + 1
            )

            if len(raw) > MAX_POLICY:
                raise ValueError()

            data = json.loads(raw)

        if (
            not isinstance(data, dict)
            or set(data) != {
                "version", "destinations"
            }
            or type(data["version"]) is not int
            or data["version"] != 1
            or not isinstance(
                data["destinations"], dict
            )
            or len(data["destinations"]) > 100
        ):

            raise ValueError()

        for origin, policy in (
            data["destinations"].items()
        ):

            parsed = parse_endpoint(origin)

            if (
                parsed["origin"] != origin
                or parsed["path"] != "/"
                or not isinstance(policy, dict)
                or set(policy) != {
                    "origin",
                    "ip",
                    "enabled",
                    "allow_http"
                }
                or policy["origin"] != origin
                or type(policy["enabled"]) is not bool
                or type(policy["allow_http"]) is not bool
            ):

                raise ValueError()

            from xui_protocols import validated_ip

            validated_ip(policy["ip"])

        return data["destinations"]

    except (
        OSError,
        ValueError,
        TypeError,
        TransportError
    ):

        raise TransportError(
            "POLICY_UNAVAILABLE"
        ) from None


def execute(request, destinations):

    if (
        not isinstance(request, dict)
        or set(request) != {
            "endpoint",
            "apiKey",
            "allowHttp"
        }
        or type(request["allowHttp"]) is not bool
    ):

        raise TransportError(
            "INVALID_REQUEST"
        )

    parsed = parse_endpoint(
        request["endpoint"]
    )

    api_key = request["apiKey"]

    if (
        not isinstance(api_key, str)
        or not api_key.strip()
        or len(api_key) > 512
    ):

        raise TransportError(
            "INVALID_API_KEY"
        )

    policy = destinations.get(
        parsed["origin"]
    )

    if policy is None:

        raise TransportError(
            "DESTINATION_NOT_AUTHORIZED"
        )

    authorize_from_policy(
        parsed["endpoint"],
        policy,
        consent=request["allowHttp"]
    )

    result = preflight(
        parsed["endpoint"],
        api_key,
        policy,
        consent=request["allowHttp"]
    )

    if (
        result.get("success") is not True
        or result.get("connectionVerified") is not True
        or result.get("code") != "XUI_HANDSHAKE_OK"
    ):

        raise TransportError(
            "GROUPS_NOT_CONFIRMED"
        )

    # Return only a bounded connection summary.
    # Never return credentials or the upstream response.

    count = result.get("groupsCount")

    if type(count) is not int or not 1 <= count <= 500:

        raise TransportError(
            "GROUPS_NOT_CONFIRMED"
        )

    return {
        "success": True,
        "code": "XUI_HANDSHAKE_OK",
        "connectionVerified": True,
        "protocol": parsed["scheme"],
        "encryptedTransport": parsed["encrypted"],
        "groupsCount": count
    }


def main():

    signal.signal(
        signal.SIGALRM,
        deadline
    )

    signal.alarm(15)

    try:

        if len(sys.argv) != 1:

            raise TransportError(
                "INVALID_REQUEST"
            )

        raw = sys.stdin.buffer.read(
            MAX_REQUEST + 1
        )

        if not raw or len(raw) > MAX_REQUEST:

            raise TransportError(
                "INVALID_REQUEST"
            )

        request = json.loads(raw)

        result = execute(
            request,
            read_policy()
        )

    except TransportError as error:

        code = str(error)

        result = fail(
            code if code in SAFE_ERRORS
            else "CONNECTION_FAILED"
        )

    except (
        ValueError,
        TypeError,
        RecursionError
    ):

        result = fail(
            "INVALID_REQUEST"
        )

    except Exception:

        result = fail(
            "CONNECTION_FAILED"
        )

    finally:

        signal.alarm(0)

    print(json.dumps(
        result,
        separators=(",", ":")
    ))


if __name__ == "__main__":

    main()
