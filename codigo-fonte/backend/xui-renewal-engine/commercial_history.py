"""Read-only commercial renewal history checks."""

import sqlite3

from pathlib import Path
from contextlib import closing


def require(condition, code):

    if not condition:

        raise ValueError(code)


def open_readonly(path):

    db = sqlite3.connect(
        Path(path).resolve().as_uri()
        + "?mode=ro",
        uri=True,
        timeout=5
    )

    db.execute("PRAGMA query_only=ON")

    return db


def check_history(
    dispatch_db,
    jobs_db,
    binding,
    current_request_id
):

    scope = binding["scope"]

    with closing(
        open_readonly(dispatch_db)
    ) as db:

        rows = db.execute("""
            SELECT
                request_id,
                status,
                expected_expiry
            FROM renewal_dispatches
            WHERE panel_id = ?
              AND remote_line_id = ?
        """, (
            scope["panelId"],
            scope["remoteLineId"]
        )).fetchall()

    require(
        all(
            row[1] == "confirmed"
            for row in rows
        ),
        "PREVIOUS_RENEWAL_UNCERTAIN"
    )

    require(
        all(
            row[0] != current_request_id
            for row in rows
        ),
        "REQUEST_ALREADY_DISPATCHED"
    )

    require(
        all(
            row[2] <= scope["previousExpiry"]
            for row in rows
        ),
        "LOCAL_EXPIRY_NOT_SYNCHRONIZED"
    )

    with closing(
        open_readonly(jobs_db)
    ) as db:

        active = db.execute("""
            SELECT COUNT(*)
            FROM renewal_jobs
            WHERE panel_id = ?
              AND remote_line_id = ?
              AND request_id != ?
              AND status NOT IN (
                  'synchronized',
                  'rejected'
              )
        """, (
            scope["panelId"],
            scope["remoteLineId"],
            current_request_id
        )).fetchone()[0]

    require(
        active == 0,
        "ANOTHER_RENEWAL_PENDING"
    )

    return True
