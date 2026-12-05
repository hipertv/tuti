"""Read-only renewal binding against trusted local records."""

import sqlite3
import re

from pathlib import Path
from contextlib import closing


def require(condition, code):

    if not condition:
        raise ValueError(code)


def validate_id(value):

    require(
        isinstance(value, str)
        and re.fullmatch(
            r"[a-z0-9]{15}",
            value
        ) is not None,
        "INVALID_LOCAL_ID"
    )


def load_binding(
    database,
    owner_id,
    client_id,
    plan_id,
    request_id
):

    for value in (
        owner_id,
        client_id,
        plan_id
    ):

        validate_id(value)

    require(
        isinstance(request_id, str)
        and re.fullmatch(
            r"[A-Za-z0-9_-]{16,64}",
            request_id
        ) is not None,
        "INVALID_REQUEST_ID"
    )

    uri = (
        Path(database).resolve().as_uri()
        + "?mode=ro"
    )

    with closing(
        sqlite3.connect(
            uri,
            uri=True,
            timeout=5
        )
    ) as db:

        db.row_factory = sqlite3.Row

        db.execute("PRAGMA query_only=ON")
        db.execute("BEGIN")

        client = db.execute("""
            SELECT
                id,
                owner,
                panel,
                plan,
                trial_request,
                remote_line_id,
                remote_package_id,
                remote_owner_id,
                expires_epoch,
                connections,
                is_trial,
                enabled,
                admin_enabled,
                adult_content
            FROM xui_clients
            WHERE id = ?
              AND owner = ?
        """, (
            client_id,
            owner_id
        )).fetchone()

        require(
            client is not None,
            "CLIENT_NOT_AVAILABLE"
        )

        require(
            client["is_trial"] in (0, 1)
            and client["enabled"] == 1
            and client["admin_enabled"] == 1,
            "CLIENT_STATE_NOT_AUTHORIZED"
        )

        plan = db.execute("""
            SELECT
                id,
                owner,
                panel,
                remote_package_id,
                duration_value,
                duration_unit,
                connections,
                is_test,
                adult_content,
                status,
                execution_status,
                price,
                credits
            FROM xui_plans
            WHERE id = ?
              AND owner = ?
        """, (
            plan_id,
            owner_id
        )).fetchone()

        require(
            plan is not None,
            "PLAN_NOT_AVAILABLE"
        )

        require(
            plan["panel"] == client["panel"]
            and plan["remote_package_id"]
                == client["remote_package_id"]
            and plan["connections"]
                == client["connections"]
            and plan["adult_content"]
                == client["adult_content"]
            and plan["is_test"] == 0
            and plan["status"] == "active"
            and plan["execution_status"] != "blocked",
            "PLAN_NOT_COMPATIBLE"
        )

        require(
            plan["duration_value"] == 1
            and plan["duration_unit"] == "months",
            "PLAN_DURATION_NOT_AUTHORIZED"
        )

        trial = db.execute("""
            SELECT
                id,
                owner,
                panel,
                plan,
                remote_line_id,
                remote_package_id,
                status
            FROM xui_trial_requests
            WHERE id = ?
              AND owner = ?
        """, (
            client["trial_request"],
            owner_id
        )).fetchone()

        require(
            trial is not None
            and trial["status"] == "confirmed"
            and trial["panel"] == client["panel"]
            and (
                client["is_trial"] == 0
                or trial["plan"] == client["plan"]
            )
            and trial["remote_line_id"]
                == client["remote_line_id"]
            and trial["remote_package_id"]
                == client["remote_package_id"],
            "TRIAL_BINDING_MISMATCH"
        )

        config = db.execute("""
            SELECT
                timezone,
                visibility
            FROM xui_panel_configuration
            WHERE panel = ?
        """, (
            client["panel"],
        )).fetchall()

        require(
            len(config) == 1,
            "PANEL_CONFIGURATION_NOT_AVAILABLE"
        )

        require(
            config[0]["visibility"] == "active",
            "PANEL_NOT_ACTIVE"
        )

        scope = {

            "panelId": client["panel"],

            "planId": plan["id"],

            "trialId": trial["id"],

            "remoteLineId": client["remote_line_id"],

            "remoteOwnerId": client["remote_owner_id"],

            "requestId": request_id,

            "previousExpiry": client["expires_epoch"],

            "timezone": config[0]["timezone"],

            "packageId": client["remote_package_id"],

            "connections": client["connections"]
        }

        job = {

            "requestId": request_id,

            "ownerId": owner_id,

            "clientId": client["id"],

            "panelId": client["panel"],

            "planId": plan["id"],

            "remoteLineId": client["remote_line_id"],

            "previousExpiry": client["expires_epoch"]
        }

        db.rollback()

        return {

            "scope": scope,

            "job": job,

            "durationValue": plan["duration_value"],

            "durationUnit": plan["duration_unit"],

            "price": plan["price"],

            "configuredCredits": plan["credits"],

            "originalTrialPlanId": trial["plan"]
        }

