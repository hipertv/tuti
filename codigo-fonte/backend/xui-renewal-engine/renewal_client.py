import json
import socket

from renewal_transport import (
    sign,
    canonical,
    MAX_SIZE
)


SOCKET = "/srv/gestor-isolado/run/gestor-xui-renewal.sock"


def exchange_envelope(envelope):

    raw = canonical(envelope)

    if len(raw) > MAX_SIZE:
        raise ValueError("REQUEST_TOO_LARGE")

    with socket.socket(
        socket.AF_UNIX,
        socket.SOCK_STREAM
    ) as connection:

        connection.settimeout(75)

        connection.connect(SOCKET)

        connection.sendall(raw)

        connection.shutdown(
            socket.SHUT_WR
        )

        response = bytearray()

        while True:

            chunk = connection.recv(4096)

            if not chunk:
                break

            response.extend(chunk)

            if len(response) > MAX_SIZE:
                raise ValueError(
                    "RESPONSE_TOO_LARGE"
                )

    result = json.loads(response)

    if not isinstance(result, dict):
        raise ValueError("INVALID_RESPONSE")

    return result


def exchange(payload):

    return exchange_envelope(
        sign(payload)
    )

