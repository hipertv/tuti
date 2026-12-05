"""Read-only database connection lifetime guard."""

import sqlite3

from pathlib import Path

from contextlib import contextmanager


@contextmanager
def hold_read_connection(database):

    path = Path(database).resolve()

    connection = sqlite3.connect(

        path.as_uri() + "?mode=ro",

        uri=True,

        timeout=5

    )

    try:

        connection.execute(
            "PRAGMA query_only=ON"
        )

        mode = connection.execute(
            "PRAGMA journal_mode"
        ).fetchone()[0]

        if mode.lower() != "wal":

            raise ValueError(
                "UNEXPECTED_DATABASE_MODE"
            )

        connection.execute(
            "SELECT COUNT(*) FROM sqlite_master"
        ).fetchone()

        yield connection

    finally:

        connection.close()

