"""Internal confirmation registry for authenticated renewal requests."""

import re
import json
import sqlite3

from pathlib import Path

from renewal_intent import create_intent

from xui_renewal_panel_binding import load_binding


DATABASE = Path(
    "/srv/gestor-isolado/"
    "domain-v1/data/data.db"
)

INTENTS = Path(
    "/srv/gestor-isolado/state/gestor-xui-renewal/"
    "renewal-intents.sqlite3"
)

JOBS = Path(
    "/srv/gestor-isolado/state/gestor-xui-renewal/"
    "renewal-jobs.sqlite3"
)

ADMINISTRATOR = "!SEM_AUTORIZACAO_DE_ORIGEM!"


def require(condition, code):

    if not condition:
        raise ValueError(code)


def confirm_request(
    request,
    database=DATABASE,
    intents=INTENTS,
    jobs=JOBS
):

    require(
        isinstance(request, dict)
        and set(request) == {
            "ownerId",
            "clientId",
            "planId",
            "requestId",
            "confirmation"
        },
        "INVALID_CONFIRMATION_FIELDS"
    )

    require(
        request["ownerId"] == ADMINISTRATOR,
        "ACCESS_DENIED"
    )

    require(
        request["confirmation"] ==
            "CONFIRM_RENEWAL",
        "EXPLICIT_CONFIRMATION_REQUIRED"
    )

    for field in (
        "ownerId",
        "clientId",
        "planId"
    ):

        require(
            isinstance(request[field], str)
            and re.fullmatch(
                r"[a-z0-9]{15}",
                request[field]
            ) is not None,
            "INVALID_RECORD_ID"
        )

    require(
        isinstance(request["requestId"], str)
        and re.fullmatch(
            r"[A-Za-z0-9_-]{16,64}",
            request["requestId"]
        ) is not None,
        "INVALID_REQUEST_ID"
    )

    binding = load_binding(

        database,

        request["ownerId"],

        request["clientId"],

        request["planId"],

        request["requestId"]

    )

    job = binding["job"]

    with sqlite3.connect(
        Path(jobs).resolve().as_uri() + "?mode=ro",
        uri=True,
        timeout=5
    ) as db:

        previous = db.execute("""
            SELECT COUNT(*)
            FROM renewal_jobs
            WHERE request_id = ?
               OR (
                   panel_id = ?
                   AND remote_line_id = ?
                   AND status IN (
                       'pending',
                       'preparing',
                       'prepared',
                       'dispatching',
                       'confirmed',
                       'uncertain'
                   )
               )
        """, (

            job["requestId"],

            job["panelId"],

            job["remoteLineId"]

        )).fetchone()[0]

    require(
        previous == 0,
        "RENEWAL_ALREADY_REGISTERED"
    )

    try:

        request_id = create_intent(
            intents,
            binding
        )

    except sqlite3.IntegrityError:

        raise ValueError(
            "RENEWAL_CONFIRMATION_ALREADY_EXISTS"
        ) from None

    return {

        "success": True,

        "code": "RENEWAL_CONFIRMATION_REGISTERED",

        "requestId": request_id,

        "clientId": job["clientId"],

        "planId": job["planId"],

        "remoteLineId": job["remoteLineId"],

        "price": binding["price"],

        "confirmationRegistered": True,

        "expiresInSeconds": 120,

        "writeEnabled": False,

        "dispatchState": "not_sent"

    }

