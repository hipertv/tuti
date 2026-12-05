"""Gestor XUI - independent destination policy."""

import ipaddress
import json
import pathlib
import re
import os
import stat

from xui_transport import (
    validate_origin,
    validate_public_ip
)

CONFIG = pathlib.Path(
    "/opt/gestor-saas-multiagente/"
    "domain-v1/xui-private/"
    "authorized-destinations.json"
)

BLOCKED_NETWORKS = tuple(
    ipaddress.ip_network(value)
    for value in (
        "0.0.0.0/8",
        "10.0.0.0/8",
        "100.64.0.0/10",
        "127.0.0.0/8",
        "169.254.0.0/16",
        "172.16.0.0/12",
        "192.0.0.0/24",
        "192.0.2.0/24",
        "192.168.0.0/16",
        "198.18.0.0/15",
        "198.51.100.0/24",
        "203.0.113.0/24",
        "224.0.0.0/4",
        "240.0.0.0/4",
        "::/96",
        "::ffff:0:0/96",
        "64:ff9b::/96",
        "64:ff9b:1::/48",
        "100::/64",
        "2001::/23",
        "2001:db8::/32",
        "2002::/16",
        "fc00::/7",
        "fe80::/10",
        "fec0::/10",
        "ff00::/8"
    )
)


class DestinationError(Exception):
    pass


def check_ip(value):

    try:

        address = ipaddress.ip_address(
            validate_public_ip(value)
        )

    except Exception:

        raise DestinationError(
            "INVALID_DESTINATION_IP"
        ) from None

    if getattr(address, "scope_id", None):

        raise DestinationError(
            "SCOPED_IP_BLOCKED"
        )

    for network in BLOCKED_NETWORKS:

        if (
            address.version == network.version
            and address in network
        ):

            raise DestinationError(
                "SPECIAL_NETWORK_BLOCKED"
            )

    return str(address)


def validate_config(data):

    if (
        not isinstance(data, dict)
        or set(data) != {"version", "panels"}
        or data["version"] != 1
        or not isinstance(data["panels"], dict)
        or len(data["panels"]) > 100
    ):

        raise DestinationError(
            "INVALID_POLICY"
        )

    result = {}

    for panel_id, entry in data["panels"].items():

        if not re.fullmatch(
            r"[A-Za-z0-9_-]{1,64}",
            panel_id
        ):

            raise DestinationError(
                "INVALID_PANEL_ID"
            )

        if (
            not isinstance(entry, dict)
            or set(entry) != {
                "origin", "ip", "enabled"
            }
            or type(entry["enabled"]) is not bool
        ):

            raise DestinationError(
                "INVALID_PANEL_POLICY"
            )

        host, port = validate_origin(
            entry["origin"]
        )

        address = check_ip(entry["ip"])

        result[panel_id] = {
            "host": host,
            "port": port,
            "ip": address,
            "enabled": entry["enabled"]
        }

    return result


def read_config():

    flags = (
        os.O_RDONLY |
        os.O_NOFOLLOW |
        os.O_CLOEXEC
    )

    fd = os.open(CONFIG, flags)

    with os.fdopen(fd, "rb") as handle:

        info = os.fstat(handle.fileno())

        if (
            not stat.S_ISREG(info.st_mode)
            or info.st_uid != 0
            or info.st_mode & 0o027
            or info.st_size > 65536
        ):

            raise DestinationError(
                "UNSAFE_POLICY_FILE"
            )

        raw = handle.read(65537)

        if len(raw) > 65536:

            raise DestinationError(
                "POLICY_TOO_LARGE"
            )

    try:

        data = json.loads(
            raw.decode("utf-8")
        )

    except (
        ValueError,
        UnicodeError,
        RecursionError
    ):

        raise DestinationError(
            "INVALID_POLICY_JSON"
        ) from None

    return validate_config(data)


def authorize(panel_id, origin, policy):

    entry = policy.get(panel_id)

    if not entry or not entry["enabled"]:

        raise DestinationError(
            "PANEL_NOT_AUTHORIZED"
        )

    host, port = validate_origin(origin)

    if (
        host != entry["host"]
        or port != entry["port"]
    ):

        raise DestinationError(
            "PANEL_ORIGIN_MISMATCH"
        )

    return {
        "host": host,
        "port": port,
        "ip": check_ip(entry["ip"])
    }


def authorize_panel(panel_id, origin):

    return authorize(
        panel_id,
        origin,
        read_config()
    )
