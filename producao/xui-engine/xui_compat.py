"""Native XUI compatibility adapter."""

import http.client
import json
import re
import ssl
import ipaddress
import signal
import threading

from urllib.parse import urlsplit, urlencode

from xui_transport import (
    PinnedHTTPSConnection,
    TransportError,
    validate_http_status,
    MAX_RESPONSE
)

from xui_destinations import check_ip

from xui_protocols import (
    parse_endpoint,
    open_connection
)


READ_ACTIONS = frozenset({
    "get_groups",
    "user_info",
    "get_server_info",
    "get_settings",
    "get_packages",
    "get_package",
    "get_package_trial",
    "get_bouquets",
    "get_lines",
    "get_line",
    "get_users",
    "get_user",
    "get_servers"
})

SUCCESS_STATUS = frozenset({
    "STATUS_SUCCESS",
    "STATUS_SUCCESS_MULTI",
    "SUCCESS",
    "OK"
})


def normalize_endpoint(value):
    return parse_endpoint(value)


def api_status(payload):

    if not isinstance(
        payload,
        (dict, list)
    ):

        raise TransportError(
            "INVALID_RESPONSE"
        )

    if isinstance(payload, list):

        return payload

    if payload.get("result") is False:

        raise TransportError(
            "API_REJECTED"
        )

    if payload.get("success") is False:

        raise TransportError(
            "API_REJECTED"
        )

    status = str(
        payload.get("status")
        or payload.get("error")
        or ""
    ).strip().upper()

    if (
        "NO_KEY" in status
        or "INVALID KEY" in status
        or "INVALID API" in status
    ):

        raise TransportError(
            "INVALID_API_KEY"
        )

    if status == "STATUS_NO_PERMISSIONS":

        raise TransportError(
            "ACCESS_DENIED"
        )

    if (
        status
        and status not in SUCCESS_STATUS
    ):

        raise TransportError(
            "API_REJECTED"
        )

    return payload


def extract_groups(payload):

    api_status(payload)

    source = payload

    if isinstance(payload, dict):

        for field in (
            "data",
            "groups",
            "results"
        ):

            if isinstance(
                payload.get(field),
                (dict, list)
            ):

                source = payload[field]

                break

    if isinstance(source, dict):

        if any(
            key in source
            for key in (
                "id",
                "group_id",
                "groupId"
            )
        ):

            source = [source]

        else:

            source = list(source.values())

    if not isinstance(source, list):

        return []

    groups = {}

    for row in source:

        if not isinstance(row, dict):

            continue

        group_id = row.get(
            "group_id",
            row.get(
                "id",
                row.get("groupId")
            )
        )

        name = row.get(
            "group_name",
            row.get(
                "name",
                row.get("groupName")
            )
        )

        if (
            type(group_id) not in (str, int)
            or not re.fullmatch(
                r"[1-9][0-9]{0,18}",
                str(group_id)
            )
            or not isinstance(name, str)
            or not name.strip()
            or len(name) > 255
        ):

            continue

        groups[str(group_id)] = {
            "id": str(group_id),
            "name": name.strip()
        }

    return list(groups.values())


class XuiClient:

    def __init__(
        self,
        endpoint,
        api_key,
        destination,
        allow_http=False
    ):

        parsed = normalize_endpoint(
            endpoint
        )

        if (
            parsed["host"] != destination["host"]
            or parsed["port"] != destination["port"]
        ):

            raise TransportError(
                "DESTINATION_NOT_AUTHORIZED"
            )

        if (
            not isinstance(api_key, str)
            or not 1 <= len(api_key) <= 512
        ):

            raise TransportError(
                "INVALID_API_KEY"
            )

        self.host = parsed["host"]
        self.port = parsed["port"]
        self.path = parsed["path"]
        self.endpoint = parsed["endpoint"]

        self.approved_origin = destination.get(
            "origin",
            ""
        )

        # Legacy destinations are HTTPS-only.
        if not self.approved_origin:

            if parsed["scheme"] != "https":

                raise TransportError(
                    "DESTINATION_NOT_AUTHORIZED"
                )

            self.approved_origin = parsed["origin"]

        approved = parse_endpoint(
            self.approved_origin
        )

        if (
            approved["path"] != "/"
            or approved["origin"] != parsed["origin"]
        ):

            raise TransportError(
                "DESTINATION_NOT_AUTHORIZED"
            )

        self.allow_http = (
            allow_http is True
            and destination.get("allow_http") is True
        )

        if (
            parsed["scheme"] == "http"
            and not self.allow_http
        ):

            raise TransportError(
                "HTTP_CONSENT_REQUIRED"
            )

        self.ip = check_ip(
            destination["ip"]
        )

        self.api_key = api_key

    def request(
        self,
        action,
        params=None
    ):

        if (
            not isinstance(action, str)
            or action not in READ_ACTIONS
        ):

            raise TransportError(
                "ACTION_NOT_ALLOWED"
            )

        if params is None:

            params = {}

        if (
            not isinstance(params, dict)
            or set(params) - {
                "id", "start", "limit"
            }
        ):

            raise TransportError(
                "INVALID_PARAMETERS"
            )

        fields = {}

        for key, value in params.items():

            if type(value) is not int:

                raise TransportError(
                    "INVALID_PARAMETERS"
                )

            if key == "id":

                if not 1 <= value <= 2147483647:

                    raise TransportError(
                        "INVALID_ID"
                    )

            elif key == "start":

                if not 0 <= value <= 2147483647:

                    raise TransportError(
                        "INVALID_OFFSET"
                    )

            elif key == "limit":

                if not 1 <= value <= 100:

                    raise TransportError(
                        "INVALID_LIMIT"
                    )

            fields[key] = value

        fields.update({
            "api_key": self.api_key,
            "action": action
        })

        path = (
            self.path
            + "?"
            + urlencode(fields)
        )

        connection = open_connection(
            self.endpoint,
            self.approved_origin,
            self.ip,
            allow_http=self.allow_http
        )

        # The executor must call this adapter
        # from the main thread on Linux.

        if (
            threading.current_thread()
            is not threading.main_thread()
        ):

            raise TransportError(
                "DEADLINE_UNAVAILABLE"
            )

        def deadline(signum, frame):

            raise TimeoutError()

        existing_timer = signal.getitimer(
            signal.ITIMER_REAL
        )

        owns_timer = existing_timer[0] <= 0

        previous_handler = None

        if owns_timer:

            previous_handler = signal.signal(
                signal.SIGALRM,
                deadline
            )

            signal.setitimer(
                signal.ITIMER_REAL,
                12
            )

        try:

            connection.request(
                "GET",
                path,
                headers={
                    "Accept":
                        "application/json",
                    "Accept-Encoding":
                        "identity",
                    "Cache-Control":
                        "no-cache",
                    "Connection":
                        "close",
                    "User-Agent":
                        "Gestor-XUI/2.0"
                }
            )

            response = connection.getresponse()

            validate_http_status(
                response.status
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

            if len(data) > MAX_RESPONSE:

                raise TransportError(
                    "RESPONSE_TOO_LARGE"
                )

            try:

                payload = json.loads(data)

            except (
                ValueError,
                UnicodeError,
                RecursionError
            ):

                raise TransportError(
                    "INVALID_JSON_RESPONSE"
                ) from None

            return api_status(payload)

        except TransportError:

            raise

        except ssl.SSLCertVerificationError:

            raise TransportError(
                "TLS_CERTIFICATE_INVALID"
            ) from None

        except TimeoutError:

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

            if owns_timer:

                signal.setitimer(
                    signal.ITIMER_REAL,
                    0
                )

                signal.signal(
                    signal.SIGALRM,
                    previous_handler
                )

            connection.close()

    def test_connection(self):

        payload = self.request(
            "get_groups"
        )

        groups = extract_groups(
            payload
        )

        if not groups:

            raise TransportError(
                "GROUPS_NOT_CONFIRMED"
            )

        return {
            "success": True,
            "code": "XUI_HANDSHAKE_OK",
            "groups_count": len(groups)
        }
