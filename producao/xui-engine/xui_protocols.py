"""HTTP/HTTPS transport for authorized XUI destinations."""

import http.client
import ipaddress
import re
import socket

from urllib.parse import urlsplit

from xui_transport import (
    PinnedHTTPSConnection,
    TransportError
)

from xui_destinations import (
    check_ip,
    DestinationError
)


def validated_ip(value):

    try:

        return check_ip(value)

    except DestinationError:

        raise TransportError(
            "INVALID_DESTINATION_IP"
        ) from None


def parse_endpoint(value):

    if not isinstance(value, str):
        raise TransportError("INVALID_ENDPOINT")

    value = value.strip()

    if (
        not value
        or len(value) > 500
        or "\\" in value
        or "?" in value
        or "#" in value
        or any(
            ord(c) <= 32 or ord(c) == 127
            for c in value
        )
    ):
        raise TransportError("INVALID_ENDPOINT")

    if "://" not in value:
        value = "http://" + value

    try:

        parsed = urlsplit(value)

        scheme = parsed.scheme.lower()
        host = parsed.hostname

        if scheme not in ("http", "https"):
            raise TransportError("INVALID_PROTOCOL")

        default_port = (
            443 if scheme == "https" else 80
        )

        port = (
            default_port
            if parsed.port is None
            else parsed.port
        )

    except ValueError:

        raise TransportError(
            "INVALID_ENDPOINT"
        ) from None

    if (
        not host
        or parsed.username is not None
        or parsed.password is not None
        or not 1 <= port <= 65535
        or "%" in host
    ):
        raise TransportError("INVALID_ENDPOINT")

    try:

        address = ipaddress.ip_address(host)

    except ValueError:

        address = None

    if address is not None:

        host = validated_ip(str(address))

    else:

        host = host.lower()

        labels = host.split(".")

        if (
            len(host) > 253
            or len(labels) < 2
            or not re.search(r"[a-z]", host)
            or host.endswith((
                ".local",
                ".localhost",
                ".internal",
                ".test",
                ".onion"
            ))
            or not all(
                re.fullmatch(
                    r"[a-z0-9]"
                    r"(?:[a-z0-9-]{0,61}[a-z0-9])?",
                    label
                )
                for label in labels
            )
        ):
            raise TransportError("INVALID_HOST")

    path = parsed.path or "/"

    if (
        not re.fullmatch(
            r"/[A-Za-z0-9_./-]*",
            path
        )
        or "//" in path
        or any(
            part in (".", "..")
            for part in path.split("/")
        )
    ):
        raise TransportError(
            "INVALID_ENDPOINT_PATH"
        )

    display_host = (
        "[" + host + "]"
        if ":" in host
        else host
    )

    origin = scheme + "://" + display_host

    if port != default_port:

        origin += ":" + str(port)

    return {
        "scheme": scheme,
        "host": host,
        "port": port,
        "origin": origin,
        "path": path,
        "endpoint": origin + path,
        "encrypted": scheme == "https"
    }


class PinnedHTTPConnection(
    http.client.HTTPConnection
):

    def __init__(
        self,
        host,
        port,
        approved_ip
    ):

        super().__init__(
            host,
            port,
            timeout=10
        )

        self.approved_ip = validated_ip(
            approved_ip
        )

    def connect(self):

        self.sock = socket.create_connection(
            (self.approved_ip, self.port),
            self.timeout
        )


def open_connection(
    endpoint,
    approved_origin,
    approved_ip,
    allow_http=False
):

    parsed = parse_endpoint(endpoint)

    approved = parse_endpoint(
        approved_origin
    )

    if (
        approved["path"] != "/"
        or parsed["origin"] != approved["origin"]
    ):

        raise TransportError(
            "DESTINATION_NOT_AUTHORIZED"
        )

    address = validated_ip(
        approved_ip
    )

    try:

        literal = ipaddress.ip_address(
            parsed["host"]
        )

    except ValueError:

        literal = None

    if (
        literal is not None
        and literal != ipaddress.ip_address(address)
    ):

        raise TransportError(
            "DESTINATION_IP_MISMATCH"
        )

    if parsed["scheme"] == "http":

        if allow_http is not True:

            raise TransportError(
                "HTTP_CONSENT_REQUIRED"
            )

        return PinnedHTTPConnection(
            parsed["host"],
            parsed["port"],
            address
        )

    return PinnedHTTPSConnection(
        parsed["host"],
        parsed["port"],
        address
    )
