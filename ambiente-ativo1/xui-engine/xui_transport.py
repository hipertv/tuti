"""Independent XUI HTTPS transport.

No external service dependencies.
Read-only API operations.
"""

import http.client
import ipaddress
import json
import re
import socket
import ssl

from urllib.parse import (
    urlsplit,
    urlencode
)

MAX_RESPONSE = 4 * 1024 * 1024

TIMEOUT = 10

OPERATIONS = {
    "account": "user_info",
    "clients": "get_lines",
    "client": "get_line",
    "resellers": "get_users",
    "reseller": "get_user",
    "packages": "get_packages",
    "bouquets": "get_bouquets",
    "servers": "get_servers"
}

LIST_OPERATIONS = {
    "clients",
    "resellers",
    "packages",
    "bouquets",
    "servers"
}


class TransportError(Exception):
    pass


def validate_origin(value):

    if not isinstance(value, str):
        raise TransportError("INVALID_ORIGIN")

    if not re.fullmatch(
        r"https://[A-Za-z0-9.-]+"
        r"(?::[0-9]{1,5})?/?",
        value
    ):
        raise TransportError("HTTPS_REQUIRED")

    try:

        parsed = urlsplit(value)

        host = parsed.hostname
        port = parsed.port or 443

    except ValueError:

        raise TransportError(
            "INVALID_ORIGIN"
        ) from None

    if (
        not host
        or len(host) > 253
        or "." not in host
        or not re.search(r"[a-z]", host)
        or host.endswith((
            ".local",
            ".localhost",
            ".internal",
            ".test"
        ))
    ):

        raise TransportError(
            "INVALID_HOST"
        )

    labels = host.split(".")

    for label in labels:

        if not re.fullmatch(
            r"[a-z0-9]"
            r"(?:[a-z0-9-]{0,61}[a-z0-9])?",
            label
        ):

            raise TransportError(
                "INVALID_HOST"
            )

    if not 1 <= port <= 65535:

        raise TransportError(
            "INVALID_PORT"
        )

    return host, port


def validate_public_ip(value):

    try:

        address = ipaddress.ip_address(
            value
        )

    except ValueError:

        raise TransportError(
            "INVALID_IP"
        ) from None

    if (
        not address.is_global
        or address.is_multicast
        or address.is_loopback
        or address.is_link_local
        or address.is_reserved
        or address.is_unspecified
        or getattr(
            address,
            "ipv4_mapped",
            None
        ) is not None
    ):

        raise TransportError(
            "NON_PUBLIC_DESTINATION"
        )

    return str(address)


def validate_destination(
    origin,
    approved_host,
    approved_port,
    approved_ip
):

    host, port = validate_origin(origin)

    if (
        host != approved_host
        or port != approved_port
    ):

        raise TransportError(
            "DESTINATION_NOT_AUTHORIZED"
        )

    address = validate_public_ip(
        approved_ip
    )

    return host, port, address


def build_payload(
    operation,
    api_key,
    access_code,
    params=None
):

    if operation not in OPERATIONS:

        raise TransportError(
            "OPERATION_NOT_ALLOWED"
        )

    if (
        not isinstance(api_key, str)
        or not 1 <= len(api_key) <= 512
    ):

        raise TransportError(
            "INVALID_API_KEY"
        )

    if (
        not isinstance(access_code, str)
        or not re.fullmatch(
            r"[A-Za-z0-9_-]{1,255}",
            access_code
        )
    ):

        raise TransportError(
            "INVALID_ACCESS_CODE"
        )

    if params is None:
        params = {}

    if not isinstance(params, dict):

        raise TransportError(
            "INVALID_PARAMETERS"
        )

    fields = {
        "action": OPERATIONS[operation],
        "api_key": api_key
    }

    def valid_int(value, minimum, maximum):

        return (
            type(value) is int
            and minimum <= value <= maximum
        )

    if operation in LIST_OPERATIONS:

        if set(params) - {"start", "limit"}:

            raise TransportError(
                "INVALID_PARAMETERS"
            )

        start = params.get("start", 0)
        limit = params.get("limit", 25)

        if not valid_int(
            start, 0, 2147483647
        ):

            raise TransportError(
                "INVALID_OFFSET"
            )

        if not valid_int(limit, 1, 100):

            raise TransportError(
                "INVALID_LIMIT"
            )

        fields["start"] = start
        fields["limit"] = limit

    elif operation in {
        "client",
        "reseller"
    }:

        if set(params) != {"id"}:

            raise TransportError(
                "INVALID_PARAMETERS"
            )

        record_id = params.get("id")

        if not valid_int(
            record_id, 1, 2147483647
        ):

            raise TransportError(
                "INVALID_ID"
            )

        fields["id"] = record_id

    elif params:

        raise TransportError(
            "INVALID_PARAMETERS"
        )

    path = "/" + access_code + "/"

    body = urlencode(fields).encode(
        "ascii"
    )

    return path, body


def tls_context():

    context = ssl.create_default_context()

    context.minimum_version = (
        ssl.TLSVersion.TLSv1_2
    )

    context.check_hostname = True

    context.verify_mode = (
        ssl.CERT_REQUIRED
    )

    context.set_alpn_protocols(
        ["http/1.1"]
    )

    return context


class PinnedHTTPSConnection(
    http.client.HTTPSConnection
):

    def __init__(self, host, port, ip):

        self.approved_ip = validate_public_ip(
            ip
        )

        super().__init__(
            host,
            port=port,
            timeout=TIMEOUT,
            context=tls_context()
        )

    def connect(self):

        # Connect only to the approved IP.
        # Preserve TLS hostname verification.

        raw_socket = socket.create_connection(
            (self.approved_ip, self.port),
            timeout=self.timeout
        )

        try:

            self.sock = self._context.wrap_socket(
                raw_socket,
                server_hostname=self.host
            )

        except Exception:

            raw_socket.close()
            raise


def validate_http_status(status):

    if 300 <= status <= 399:

        raise TransportError(
            "REDIRECT_BLOCKED"
        )

    if status in {401, 403}:

        raise TransportError(
            "ACCESS_DENIED"
        )

    if status == 429:

        raise TransportError(
            "RATE_LIMITED"
        )

    if status != 200:

        raise TransportError(
            "UPSTREAM_HTTP_ERROR"
        )


def parse_response(data):

    if len(data) > MAX_RESPONSE:

        raise TransportError(
            "RESPONSE_TOO_LARGE"
        )

    try:

        payload = json.loads(
            data.decode("utf-8")
        )

    except (
        UnicodeError,
        ValueError,
        RecursionError
    ):

        raise TransportError(
            "INVALID_JSON_RESPONSE"
        ) from None

    if not isinstance(payload, dict):

        raise TransportError(
            "INVALID_RESPONSE"
        )

    return payload


def request_xui(
    origin,
    approved_host,
    approved_port,
    approved_ip,
    operation,
    api_key,
    access_code,
    params=None
):

    host, port, address = validate_destination(
        origin,
        approved_host,
        approved_port,
        approved_ip
    )

    path, body = build_payload(
        operation,
        api_key,
        access_code,
        params
    )

    connection = PinnedHTTPSConnection(
        host,
        port,
        address
    )

    try:

        connection.request(
            "POST",
            path,
            body=body,
            headers={
                "Content-Type":
                    "application/x-www-form-urlencoded",
                "Accept":
                    "application/json",
                "Accept-Encoding":
                    "identity",
                "Connection":
                    "close",
                "User-Agent":
                    "Gestor-XUI/1.0"
            }
        )

        response = connection.getresponse()

        validate_http_status(
            response.status
        )

        content_type = (
            response.getheader(
                "Content-Type", ""
            ).lower()
        )

        if (
            "application/json" not in content_type
            and "+json" not in content_type
        ):

            raise TransportError(
                "INVALID_CONTENT_TYPE"
            )

        encoding = response.getheader(
            "Content-Encoding",
            "identity"
        ).lower()

        if encoding != "identity":

            raise TransportError(
                "UNSUPPORTED_ENCODING"
            )

        data = response.read(
            MAX_RESPONSE + 1
        )

        return parse_response(data)

    except TransportError:

        raise

    except ssl.SSLCertVerificationError:

        raise TransportError(
            "TLS_CERTIFICATE_INVALID"
        ) from None

    except (
        TimeoutError,
        socket.timeout
    ):

        raise TransportError(
            "CONNECTION_TIMEOUT"
        ) from None

    except (
        OSError,
        http.client.HTTPException
    ):

        raise TransportError(
            "CONNECTION_FAILED"
        ) from None

    finally:

        connection.close()
