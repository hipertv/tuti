"""Read-only renewal preparation through native XUI API."""

from zoneinfo import ZoneInfo

from xui_compat import XuiClient
from xui_protocols import parse_endpoint
from xui_auto_destination import resolve_public_destination
from xui_authorization import authorize_from_policy
from xui_trial_transport import validate_credentials
from xui_trial_cat146 import read_owner
from xui_renewal_verify import read_current
from xui_renewal_contract import positive_id


def execute_renewal_read(request):

    required = {
        "operation",
        "endpoint",
        "apiKey",
        "allowHttp",
        "remoteLineId",
        "ownerId",
        "username",
        "password",
        "timezone"
    }

    try:

        if (
            not isinstance(request, dict)
            or set(request) != required
            or request["operation"] != "renewal_read"
            or type(request["allowHttp"]) is not bool
            or not isinstance(request["endpoint"], str)
            or not 1 <= len(request["endpoint"]) <= 500
            or not isinstance(request["apiKey"], str)
            or not 1 <= len(request["apiKey"]) <= 512
            or not isinstance(request["timezone"], str)
            or not 1 <= len(request["timezone"]) <= 100
        ):

            raise ValueError("INVALID_REQUEST")

        remote_id = positive_id(
            request["remoteLineId"]
        )

        owner_id = positive_id(
            request["ownerId"]
        )

        ZoneInfo(request["timezone"])

        validate_credentials(
            request["username"],
            request["password"]
        )

        parsed = parse_endpoint(
            request["endpoint"]
        )

        if parsed["path"] == "/":

            raise ValueError(
                "ACCESS_CODE_REQUIRED"
            )

        policy = resolve_public_destination(
            parsed["endpoint"],
            allow_http=request["allowHttp"]
        )

        destination = authorize_from_policy(
            parsed["endpoint"],
            policy,
            consent=request["allowHttp"]
        )

        client = XuiClient(
            parsed["endpoint"],
            request["apiKey"],
            destination,
            allow_http=request["allowHttp"]
        )

        actual_owner = read_owner(client)

        if actual_owner != owner_id:

            return {
                "success": False,
                "code": "REMOTE_OWNER_MISMATCH"
            }

        current = read_current(
            client,
            remote_id,
            request["username"],
            request["password"],
            owner_id,
            request["timezone"]
        )

        return {
            "success": True,
            "code": "XUI_RENEWAL_READ_OK",
            "connectionVerified": True,
            "writeEnabled": False,
            "remoteLineId": current["remoteLineId"],
            "ownerId": current["ownerId"],
            "packageId": current["packageId"],
            "expiresAt": current["expiresAt"],
            "connections": current["connections"],
            "isTrial": current["isTrial"],
            "enabled": current["enabled"],
            "adminEnabled": current["adminEnabled"],
            "bouquets": current["bouquets"],
            "outputs": current["outputs"],
            "credentialsVerified": True
        }

    except Exception:

        return {
            "success": False,
            "code": "XUI_RENEWAL_READ_FAILED",
            "writeEnabled": False
        }
