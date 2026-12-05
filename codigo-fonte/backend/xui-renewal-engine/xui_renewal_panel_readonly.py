"""Read-only remote renewal verification."""

import time

from xui_protocols import parse_endpoint
from xui_auto_destination import resolve_public_destination
from xui_authorization import authorize_from_policy
from xui_compat import XuiClient
from xui_trial_transport import validate_credentials

from xui_renewal_panel_prepare import (
    prepare_panel_renewal
)

from xui_renewal_panel_dispatch import (
    validate_scope
)

from xui_renewal_panel_gateway import (
    safe_preview
)


class ReadOnlyClient:

    def __init__(self, client, scope):

        self._client = client
        self.endpoint = client.endpoint
        self.api_key = client.api_key

        self._line = int(scope["remoteLineId"])
        self._package = int(scope["packageId"])

    def request(self, action, params=None):

        if action == "user_info":

            if params not in (None, {}):
                raise ValueError("INVALID_OWNER_QUERY")

        elif action == "get_line":

            if params != {"id": self._line}:
                raise ValueError("LINE_SCOPE_BLOCKED")

        elif action == "get_package":

            if params != {"id": self._package}:
                raise ValueError("PACKAGE_SCOPE_BLOCKED")

        else:

            raise ValueError("REMOTE_WRITE_BLOCKED")

        return self._client.request(
            action,
            params
        )


def prepare_readonly(
    endpoint,
    api_key,
    allow_http,
    scope,
    username,
    password,
    duration_value,
    duration_unit
):

    validate_scope(scope)

    validate_credentials(
        username,
        password
    )

    if type(allow_http) is not bool:
        raise ValueError("INVALID_HTTP_OPTION")

    if (
        type(duration_value) is not int
        or duration_value != 1
        or duration_unit != "months"
    ):
        raise ValueError("DURATION_NOT_AUTHORIZED")

    parsed = parse_endpoint(endpoint)

    if (
        parsed["endpoint"] != endpoint
        or parsed["path"] == "/"
    ):
        raise ValueError("INVALID_ENDPOINT")

    policy = resolve_public_destination(
        parsed["endpoint"],
        allow_http=allow_http
    )

    destination = authorize_from_policy(
        parsed["endpoint"],
        policy,
        consent=allow_http
    )

    transport = XuiClient(
        parsed["endpoint"],
        api_key,
        destination,
        allow_http=allow_http
    )

    client = ReadOnlyClient(
        transport,
        scope
    )

    result = prepare_panel_renewal(
        client,
        scope,
        username,
        password,
        duration_value,
        duration_unit,
        int(time.time())
    )

    preview = safe_preview(
        result["preview"],
        scope
    )

    preview["credentialsValidated"] = True
    preview["remoteWriteEnabled"] = False

    return preview

