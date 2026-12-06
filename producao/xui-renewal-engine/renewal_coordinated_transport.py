"""Keep SQLite read coordination active during private transport."""

from pathlib import Path

from renewal_live_reader import (
    hold_read_connection
)

from renewal_client import exchange


ROOT = Path(__file__).resolve().parent

DATABASE = ROOT.parent / "data/data.db"


def coordinated_exchange(
    payload,
    database=DATABASE
):

    if not isinstance(payload, dict):

        raise ValueError(
            "INVALID_TRANSPORT_PAYLOAD"
        )

    operation = payload.get("operation")

    if operation not in (

        "health",

        "renewal_panel_preview",

        "renewal_panel_dispatch",

        "renewal_binding_check"

    ):

        raise ValueError(
            "INVALID_TRANSPORT_OPERATION"
        )

    with hold_read_connection(database):

        result = exchange(payload)

        if not isinstance(result, dict):

            raise ValueError(
                "INVALID_TRANSPORT_RESPONSE"
            )

        return result

