"""Pinned XUI connection factory for renewal execution."""

import sys

from pathlib import Path

ROOT = Path(__file__).resolve().parent

sys.path.append(
    str(ROOT.parent / "xui-engine")
)

from xui_protocols import parse_endpoint

from xui_auto_destination import (
    resolve_public_destination
)

from xui_authorization import (
    authorize_from_policy
)

from xui_compat import XuiClient


def require(condition, code):

    if not condition:
        raise ValueError(code)


def create_client(
    endpoint,
    api_key,
    allow_http
):

    require(
        isinstance(endpoint, str)
        and 1 <= len(endpoint) <= 500,
        "INVALID_ENDPOINT"
    )

    require(
        isinstance(api_key, str)
        and 1 <= len(api_key) <= 512,
        "INVALID_API_KEY"
    )

    require(
        type(allow_http) is bool,
        "INVALID_TRANSPORT_POLICY"
    )

    parsed = parse_endpoint(endpoint)

    require(
        parsed["endpoint"] == endpoint,
        "ENDPOINT_NOT_CANONICAL"
    )

    destination_policy = resolve_public_destination(

        parsed["endpoint"],

        allow_http=allow_http

    )

    destination = authorize_from_policy(

        parsed["endpoint"],

        destination_policy,

        consent=allow_http

    )

    return XuiClient(

        parsed["endpoint"],

        api_key,

        destination,

        allow_http=allow_http

    )

