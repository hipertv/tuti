"""Private Unix socket worker for XUI."""

import json
import signal
import socket
import struct

from xui_gateway import (
    process_request,
    MAX_REQUEST,
    MAX_RESPONSE,
    MAX_PREFLIGHT_RESPONSE
)

GESTOR_UID = 988
REQUEST_TIMEOUT = 20
SOCKET_TIMEOUT = 5


class GatewayDeadline(Exception):
    pass


def deadline(signum, frame):
    raise GatewayDeadline()


def error_response(code):

    return json.dumps({
        "success": False,
        "connectionVerified": False,
        "code": code
    }, separators=(",", ":")).encode()


def peer_uid(connection):

    if connection.family != socket.AF_UNIX:
        raise ValueError("INVALID_SOCKET_FAMILY")

    credentials = connection.getsockopt(
        socket.SOL_SOCKET,
        socket.SO_PEERCRED,
        struct.calcsize("3i")
    )

    pid, uid, gid = struct.unpack(
        "3i", credentials
    )

    return uid


def receive_request(connection):

    data = bytearray()

    while True:

        remaining = MAX_REQUEST + 1 - len(data)

        if remaining <= 0:
            raise ValueError("REQUEST_TOO_LARGE")

        chunk = connection.recv(
            min(4096, remaining)
        )

        if not chunk:
            break

        data.extend(chunk)

        if len(data) > MAX_REQUEST:
            raise ValueError("REQUEST_TOO_LARGE")

    if not data:
        raise ValueError("INVALID_REQUEST")

    return bytes(data)


def send_response(connection, response):

    try:

        connection.sendall(response)

        connection.shutdown(socket.SHUT_WR)

    except OSError:
        pass


def close_connection(connection):

    try:
        connection.shutdown(socket.SHUT_RD)
    except OSError:
        pass

    connection.close()


def serve_connection(
    connection,
    expected_uid=GESTOR_UID
):

    connection.settimeout(SOCKET_TIMEOUT)

    previous_handler = signal.signal(
        signal.SIGALRM,
        deadline
    )

    signal.alarm(REQUEST_TIMEOUT)

    try:

        authorized = (
            peer_uid(connection) == expected_uid
        )

        if not authorized:

            # Read only bounded transport data.
            # Never execute unauthorized requests.

            try:
                receive_request(connection)
            except Exception:
                pass

            response = error_response(
                "ACCESS_DENIED"
            )

        else:

            raw = receive_request(connection)

            response = process_request(raw)
            try:
                request = json.loads(raw)
                limit = (MAX_PREFLIGHT_RESPONSE if isinstance(request, dict)
                         and request.get("operation") == "preflight" else MAX_RESPONSE)
            except (ValueError, TypeError, RecursionError):
                limit = MAX_RESPONSE

            if (
                not isinstance(response, bytes)
                or len(response) > limit
            ):

                response = error_response(
                    "INVALID_EXECUTOR_RESPONSE"
                )

        send_response(connection, response)

    except GatewayDeadline:

        send_response(
            connection,
            error_response("EXECUTION_TIMEOUT")
        )

    except TimeoutError:

        send_response(
            connection,
            error_response("CONNECTION_TIMEOUT")
        )

    except ValueError:

        send_response(
            connection,
            error_response("INVALID_REQUEST")
        )

    except Exception:

        send_response(
            connection,
            error_response("CONNECTION_FAILED")
        )

    finally:

        signal.alarm(0)

        signal.signal(
            signal.SIGALRM,
            previous_handler
        )

        close_connection(connection)


def main():

    connection = socket.fromfd(
        0,
        socket.AF_UNIX,
        socket.SOCK_STREAM
    )

    serve_connection(connection)


if __name__ == "__main__":
    main()
