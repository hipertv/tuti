"""Restricted XUI trial creation transport."""

import json
import re
import secrets
import string
import time

from urllib.parse import urlencode

from xui_transport import (
    TransportError,
    validate_http_status,
    MAX_RESPONSE
)

from xui_protocols import open_connection

from xui_compat import (
    XuiClient,
    api_status
)

from xui_packages import identifier


class TrialOutcomeUnknown(Exception):
    """The upstream write may have been executed."""


def generate_credentials():

    alphabet = (
        string.ascii_letters
        + string.digits
    )

    username = "g" + secrets.token_hex(8)

    password = "".join(
        secrets.choice(alphabet)
        for _ in range(18)
    )

    return {
        "username": username,
        "password": password
    }


def validate_credentials(username, password):

    if (
        not isinstance(username, str)
        or not re.fullmatch(
            r"[A-Za-z0-9]{8,32}",
            username
        )
        or not isinstance(password, str)
        or not re.fullmatch(
            r"[A-Za-z0-9]{12,64}",
            password
        )
    ):

        raise TransportError(
            "INVALID_TRIAL_CREDENTIALS"
        )


def validate_trial_package(package, package_id):

    if not isinstance(package, dict):

        raise TransportError(
            "TRIAL_PACKAGE_NOT_VERIFIED"
        )

    if identifier(package.get("id")) != identifier(
        package_id
    ):

        raise TransportError(
            "REMOTE_ID_MISMATCH"
        )

    if package.get("isTrial") is not True:

        raise TransportError(
            "TRIAL_PACKAGE_NOT_VERIFIED"
        )

    if package.get("trialCredits") != "0":

        raise TransportError(
            "TRIAL_CREDIT_COST_NOT_VERIFIED"
        )

    return package


def validate_duration(package, seconds):

    if type(seconds) is not int:

        raise TransportError(
            "INVALID_TRIAL_DURATION"
        )

    units = {
        "minutes": 60,
        "hours": 3600,
        "days": 86400
    }

    unit = package.get("trialDurationUnit")
    value = package.get("trialDuration")

    if (
        unit not in units
        or type(value) is not int
        or value <= 0
    ):

        raise TransportError(
            "TRIAL_DURATION_NOT_VERIFIED"
        )

    expected = value * units[unit]

    if (
        seconds != expected
        or seconds < 60
        or seconds > 604800
    ):

        raise TransportError(
            "TRIAL_DURATION_MISMATCH"
        )


def validate_connections(package, connections):

    maximum = package.get("maxConnections")

    if (
        type(maximum) is not int
        or type(connections) is not int
        or connections < 1
        or connections != maximum
    ):

        raise TransportError(
            "TRIAL_CONNECTIONS_MISMATCH"
        )


def create_trial_once(
    client,
    package,
    package_id,
    username,
    password,
    duration_seconds,
    connections
):

    if not isinstance(client, XuiClient):

        raise TransportError(
            "INVALID_TRIAL_CLIENT"
        )

    validate_credentials(
        username,
        password
    )

    package = validate_trial_package(
        package,
        package_id
    )

    validate_duration(
        package,
        duration_seconds
    )

    validate_connections(
        package,
        connections
    )

    # The reseller package defines the permitted
    # duration, connections and bouquets.
    # Do not override the upstream package.

    fields = {
        "username": username,
        "password": password,
        "package_id": identifier(package_id),
        "is_trial": "1"
    }

    path = client.path + "?" + urlencode({
        "api_key": client.api_key,
        "action": "create_line"
    })

    body = urlencode(fields).encode("ascii")

    connection = open_connection(
        client.endpoint,
        client.approved_origin,
        client.ip,
        allow_http=client.allow_http
    )

    started_at = int(time.time())

    # No automatic retries after entering
    # the network write operation.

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
                "Cache-Control":
                    "no-cache",
                "Connection":
                    "close",
                "User-Agent":
                    "Gestor-XUI/2.0"
            }
        )

        response = connection.getresponse()

        validate_http_status(response.status)

        encoding = response.getheader(
            "Content-Encoding",
            "identity"
        ).lower()

        if encoding != "identity":

            raise TrialOutcomeUnknown(
                "TRIAL_OUTCOME_UNKNOWN"
            )

        data = response.read(
            MAX_RESPONSE + 1
        )

        if len(data) > MAX_RESPONSE:

            raise TrialOutcomeUnknown(
                "TRIAL_OUTCOME_UNKNOWN"
            )

        payload = json.loads(data)

        api_status(payload)

        if not isinstance(payload, dict):

            raise TrialOutcomeUnknown(
                "TRIAL_OUTCOME_UNKNOWN"
            )

        record = payload.get("data")

        if not isinstance(record, dict):

            record = payload

        line_id = identifier(
            record.get(
                "id",
                record.get("line_id")
            )
        )

        # A response is not sufficient to
        # report successful creation.
        # A separate read must confirm the line.

        return {
            "code": "TRIAL_RECONCILIATION_REQUIRED",
            "success": False,
            "remoteLineId": line_id,
            "startedAt": started_at
        }

    except Exception:

        raise TrialOutcomeUnknown(
            "TRIAL_OUTCOME_UNKNOWN"
        ) from None

    finally:

        try:
            connection.close()
        except Exception:
            pass


def unwrap_line(payload):

    api_status(payload)

    if not isinstance(payload, dict):

        raise TransportError(
            "INVALID_LINE_RESPONSE"
        )

    record = payload.get("data", payload)

    if not isinstance(record, dict):

        raise TransportError(
            "INVALID_LINE_RESPONSE"
        )

    return record


def confirm_trial(
    client,
    line_id,
    username,
    password,
    connections,
    started_at,
    duration_seconds
):

    remote_id = identifier(line_id)

    payload = client.request(
        "get_line",
        {"id": int(remote_id)}
    )

    record = unwrap_line(payload)

    if (
        identifier(record.get("id")) != remote_id
        or record.get("username") != username
        or record.get("password") != password
        or str(record.get("is_trial")) != "1"
        or str(record.get("max_connections"))
            != str(connections)
    ):

        raise TransportError(
            "TRIAL_CONFIRMATION_MISMATCH"
        )

    for field in (
        "enabled",
        "admin_enabled"
    ):

        if str(record.get(field)) != "1":

            raise TransportError(
                "TRIAL_NOT_ENABLED"
            )

    expiry_raw = str(
        record.get("exp_date", "")
    )

    if not re.fullmatch(
        r"[0-9]{1,12}",
        expiry_raw
    ):

        raise TransportError(
            "TRIAL_EXPIRY_NOT_VERIFIED"
        )

    expiry = int(expiry_raw)

    expected = started_at + duration_seconds

    if (
        expiry <= int(time.time())
        or abs(expiry - expected) > 120
    ):

        raise TransportError(
            "TRIAL_EXPIRY_MISMATCH"
        )

    return {
        "success": True,
        "code": "TRIAL_LINE_CONFIRMED",
        "remoteLineId": remote_id,
        "username": username,
        "password": password,
        "expiresAt": expiry,
        "connections": connections
    }
