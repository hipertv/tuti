"""Automatic public destination validation for XUI."""

import socket
import ipaddress
import json
import subprocess

from xui_protocols import (
    parse_endpoint,
    validated_ip
)

from xui_transport import TransportError
from xui_authorization import authorize_from_policy


def local_addresses():

    try:

        result = subprocess.run(
            ["/usr/sbin/ip", "-j", "address", "show"],
            capture_output=True,
            check=True,
            timeout=3
        )

        interfaces = json.loads(result.stdout)

        addresses = set()

        for interface in interfaces:

            for entry in interface.get("addr_info", []):

                address = entry.get("local")

                if address:

                    addresses.add(
                        str(ipaddress.ip_address(address))
                    )

        if not addresses:

            raise ValueError()

        return addresses

    except Exception:

        raise TransportError(
            "LOCAL_NETWORK_CHECK_FAILED"
        ) from None


def resolve_public_destination(
    endpoint,
    allow_http=False
):

    parsed = parse_endpoint(endpoint)

    if parsed["path"] == "/":

        raise TransportError(
            "ACCESS_CODE_REQUIRED"
        )

    if (
        parsed["scheme"] == "http"
        and allow_http is not True
    ):

        raise TransportError(
            "HTTP_CONSENT_REQUIRED"
        )

    local_ips = local_addresses()

    host = parsed["host"]
    port = parsed["port"]

    try:

        literal = ipaddress.ip_address(host)

    except ValueError:

        literal = None

    if literal is not None:

        candidates = {
            validated_ip(str(literal))
        }

    else:

        try:

            answers = socket.getaddrinfo(
                host + ".",
                port,
                family=socket.AF_UNSPEC,
                type=socket.SOCK_STREAM,
                proto=socket.IPPROTO_TCP
            )

        except OSError:

            raise TransportError(
                "DNS_RESOLUTION_FAILED"
            ) from None

        if not answers or len(answers) > 128:

            raise TransportError(
                "DNS_RESPONSE_REJECTED"
            )

        candidates = set()

        # Reject the entire answer if any
        # returned address is unsafe.

        for answer in answers:

            if answer[0] not in (
                socket.AF_INET,
                socket.AF_INET6
            ):

                raise TransportError(
                    "DNS_RESPONSE_REJECTED"
                )

            candidates.add(
                validated_ip(answer[4][0])
            )

    if not candidates:

        raise TransportError(
            "DNS_RESOLUTION_FAILED"
        )

    for value in candidates:

        address = ipaddress.ip_address(value)

        if (
            not address.is_global
            or address.is_multicast
            or address.is_reserved
            or address.is_loopback
            or address.is_link_local
            or address.is_unspecified
        ):

            raise TransportError(
                "INVALID_DESTINATION_IP"
            )

        if value in local_ips:

            raise TransportError(
                "LOCAL_DESTINATION_BLOCKED"
            )

    # Prefer IPv4 while preserving IPv6 support.
    # The transport must use this exact IP.

    selected = sorted(
        candidates,
        key=lambda value: (
            ipaddress.ip_address(value).version,
            int(ipaddress.ip_address(value))
        )
    )[0]

    policy = {
        "origin": parsed["origin"],
        "ip": selected,
        "enabled": True,
        "allow_http": (
            parsed["scheme"] == "http"
            and allow_http is True
        )
    }

    authorize_from_policy(
        parsed["endpoint"],
        policy,
        consent=allow_http
    )

    return policy
