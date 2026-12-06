"""Read-only XUI pre-registration handshake."""

from xui_protocols import parse_endpoint
from xui_authorization import authorize_from_policy
from xui_compat import XuiClient, extract_groups
from xui_transport import TransportError


def preflight(
    endpoint,
    api_key,
    policy,
    consent=False
):

    if (
        not isinstance(api_key, str)
        or not api_key.strip()
        or len(api_key) > 512
    ):

        raise TransportError(
            "INVALID_API_KEY"
        )

    parsed = parse_endpoint(
        endpoint
    )

    if parsed["path"] == "/":

        raise TransportError(
            "ACCESS_CODE_REQUIRED"
        )

    destination = authorize_from_policy(
        parsed["endpoint"],
        policy,
        consent=consent
    )

    client = XuiClient(
        parsed["endpoint"],
        api_key,
        destination,
        allow_http=consent
    )

    response = client.request(
        "get_groups"
    )

    groups = extract_groups(
        response
    )

    if not groups:

        raise TransportError(
            "GROUPS_NOT_CONFIRMED"
        )

    if len(groups) > 500:

        raise TransportError(
            "GROUP_LIMIT_EXCEEDED"
        )

    return {
        "success": True,
        "code": "XUI_HANDSHAKE_OK",
        "connectionVerified": True,
        "protocol": parsed["scheme"],
        "encryptedTransport": parsed["encrypted"],
        "groupsCount": len(groups),
        "groups": groups
    }
