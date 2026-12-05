"""Single-dispatch CAT146 transport."""

import json
import re

from urllib.parse import urlencode

MAX_RESPONSE = 4 * 1024 * 1024


class Cat146NotSent(Exception):

    pass


class Cat146OutcomeUnknown(Exception):

    pass


def extract_remote_id(payload):

    if not isinstance(payload, dict):

        return ""

    if payload.get("result") is False:

        return ""

    status = payload.get("status")

    if (
        status is not None
        and str(status).upper() not in (
            "STATUS_SUCCESS",
            "SUCCESS",
            "OK"
        )
    ):

        return ""

    row = payload

    for _ in range(5):

        if isinstance(row, list):

            if len(row) != 1:

                return ""

            row = row[0]

            continue

        if (
            isinstance(row, (int, str))
            and not isinstance(row, bool)
        ):

            value = str(row)

            return value if re.fullmatch(
                r"[1-9][0-9]{0,9}",
                value
            ) else ""

        if not isinstance(row, dict):

            return ""

        identifiers = [
            str(row[key])
            for key in ("id", "line_id")
            if key in row
        ]

        if identifiers:

            if (
                len(set(identifiers)) == 1
                and re.fullmatch(
                    r"[1-9][0-9]{0,9}",
                    identifiers[0]
                )
            ):

                return identifiers[0]

            return ""

        nested = [
            row[key]
            for key in (
                "data",
                "item",
                "line"
            )
            if key in row
        ]

        if len(nested) != 1:

            return ""

        row = nested[0]

    return ""


def send_once(
    connection_factory,
    endpoint_path,
    api_key,
    prepared
):

    if (
        not isinstance(endpoint_path, str)
        or not re.fullmatch(
            r"/[A-Za-z0-9_-]+/",
            endpoint_path
        )
        or not isinstance(api_key, str)
        or not 1 <= len(api_key) <= 512
    ):

        raise Cat146NotSent(
            "INVALID_CAT146_DESTINATION"
        )

    if not isinstance(prepared, dict):

        raise Cat146NotSent(
            "INVALID_CAT146_PAYLOAD"
        )

    body = prepared.get("body")

    if (
        not isinstance(body, bytes)
        or not 1 <= len(body) <= 16384
    ):

        raise Cat146NotSent(
            "INVALID_CAT146_PAYLOAD"
        )

    query = urlencode({

        "api_key": api_key,

        "action": "create_line"

    })

    request_path = endpoint_path + "?" + query

    try:

        connection = connection_factory()

    except Exception:

        raise Cat146NotSent(
            "CAT146_CONNECTION_NOT_PREPARED"
        ) from None

    try:

        # Only one invocation of the write operation.
        # Network failure after this point is uncertain.

        connection.request(

            "POST",

            request_path,

            body=body,

            headers={

                "Accept": "application/json",

                "Content-Type":
                    "application/x-www-form-urlencoded",

                "Cache-Control": "no-cache",

                "User-Agent":
                    "Gestor-XUI/CAT146"

            }

        )

        response = connection.getresponse()

        if response.status != 200:

            raise Cat146OutcomeUnknown(
                "CAT146_HTTP_UNCERTAIN"
            )

        raw = response.read(
            MAX_RESPONSE + 1
        )

        if (
            not raw
            or len(raw) > MAX_RESPONSE
        ):

            raise Cat146OutcomeUnknown(
                "CAT146_RESPONSE_UNCERTAIN"
            )

        try:

            payload = json.loads(raw)

        except Exception:

            raise Cat146OutcomeUnknown(
                "CAT146_RESPONSE_UNCERTAIN"
            ) from None

        remote_id = extract_remote_id(
            payload
        )

        if not remote_id:

            raise Cat146OutcomeUnknown(
                "CAT146_REMOTE_ID_UNKNOWN"
            )

        # The remote ID alone does not prove that
        # the line has the requested attributes.

        return {

            "success": False,

            "code":
                "TRIAL_RECONCILIATION_REQUIRED",

            "dispatchState": "uncertain",

            "remoteLineId": remote_id

        }

    except Cat146OutcomeUnknown:

        raise

    except Exception:

        raise Cat146OutcomeUnknown(
            "CAT146_NETWORK_UNCERTAIN"
        ) from None

    finally:

        try:

            connection.close()

        except Exception:

            pass
