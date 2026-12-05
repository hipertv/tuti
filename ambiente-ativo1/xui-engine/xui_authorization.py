"""Validate administrator-approved XUI destinations."""

import ipaddress

from xui_protocols import (
    parse_endpoint,
    validated_ip
)

from xui_transport import TransportError


def authorize_endpoint(
    endpoint,
    approved_origin,
    approved_ip,
    allow_http=False
):

    parsed = parse_endpoint(endpoint)

    approved = parse_endpoint(
        approved_origin
    )

    if approved["path"] != "/":

        raise TransportError(
            "INVALID_APPROVED_ORIGIN"
        )

    if (
        parsed["origin"] != approved["origin"]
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

    if (
        parsed["scheme"] == "http"
        and allow_http is not True
    ):

        raise TransportError(
            "HTTP_CONSENT_REQUIRED"
        )

    return {
        "host": parsed["host"],
        "port": parsed["port"],
        "ip": address,
        "origin": parsed["origin"],
        "allow_http": (
            parsed["scheme"] == "http"
            and allow_http is True
        )
    }


def authorize_from_policy(
    endpoint,
    policy,
    consent=False
):

    if not isinstance(policy, dict):

        raise TransportError(
            "DESTINATION_NOT_AUTHORIZED"
        )

    if set(policy) != {
        "origin",
        "ip",
        "enabled",
        "allow_http"
    }:

        raise TransportError(
            "INVALID_DESTINATION_POLICY"
        )

    if (
        type(policy["enabled"]) is not bool
        or type(policy["allow_http"]) is not bool
    ):

        raise TransportError(
            "INVALID_DESTINATION_POLICY"
        )

    if policy["enabled"] is not True:

        raise TransportError(
            "DESTINATION_NOT_AUTHORIZED"
        )

    return authorize_endpoint(
        endpoint,
        policy["origin"],
        policy["ip"],
        allow_http=(
            policy["allow_http"] is True
            and consent is True
        )
    )
