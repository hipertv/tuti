"""Single-dispatch renewal with durable reconciliation state."""

import hashlib
import json
import re
import sqlite3
import time

from urllib.parse import urlencode, parse_qsl

from xui_protocols import open_connection

from xui_renewal_verify import (
    read_current,
    verify_renewal
)

from xui_renewal_contract import positive_id


class RenewalDispatchError(RuntimeError):
    pass


def initialize(db_path):

    with sqlite3.connect(db_path, timeout=5) as db:

        db.execute("PRAGMA synchronous=FULL")

        db.execute("""
            CREATE TABLE IF NOT EXISTS renewal_dispatches (
                request_id TEXT PRIMARY KEY,
                panel_id TEXT NOT NULL,
                remote_line_id TEXT NOT NULL,
                contract_hash TEXT NOT NULL,
                status TEXT NOT NULL CHECK (
                    status IN ('uncertain', 'confirmed')
                ),
                expected_expiry INTEGER NOT NULL,
                created_at INTEGER NOT NULL,
                confirmed_at INTEGER
            )
        """)

        db.execute("""
            CREATE UNIQUE INDEX IF NOT EXISTS
                renewal_single_pending
            ON renewal_dispatches (
                panel_id,
                remote_line_id
            )
            WHERE status = 'uncertain'
        """)


def validate_identifier(value):

    if (
        not isinstance(value, str)
        or not re.fullmatch(
            r"[A-Za-z0-9_-]{15,64}",
            value
        )
    ):

        raise RenewalDispatchError(
            "INVALID_REQUEST_IDENTIFIER"
        )

    return value


def contract_fingerprint(
    panel_id,
    endpoint,
    api_key,
    contract,
    password
):

    payload = {

        "version": 1,

        "panelId": panel_id,

        "endpointHash": hashlib.sha256(
            endpoint.encode()
        ).hexdigest(),

        "apiKeyHash": hashlib.sha256(
            api_key.encode()
        ).hexdigest(),

        "passwordHash": hashlib.sha256(
            password.encode()
        ).hexdigest(),

        "expected": contract["expected"],

        "bodyHash": hashlib.sha256(
            contract["body"]
        ).hexdigest()

    }

    return hashlib.sha256(

        json.dumps(
            payload,
            sort_keys=True,
            separators=(",", ":"),
            ensure_ascii=False
        ).encode()

    ).hexdigest()


def reserve_dispatch(
    db_path,
    request_id,
    panel_id,
    remote_line_id,
    fingerprint,
    expiry
):

    validate_identifier(request_id)
    validate_identifier(panel_id)

    remote_line_id = positive_id(remote_line_id)

    with sqlite3.connect(
        db_path,
        timeout=5
    ) as db:

        db.execute("PRAGMA synchronous=FULL")

        db.execute("BEGIN IMMEDIATE")

        try:

            db.execute("""
                INSERT INTO renewal_dispatches (
                    request_id,
                    panel_id,
                    remote_line_id,
                    contract_hash,
                    status,
                    expected_expiry,
                    created_at
                ) VALUES (?, ?, ?, ?, 'uncertain', ?, ?)
            """, (
                request_id,
                panel_id,
                remote_line_id,
                fingerprint,
                expiry,
                int(time.time())
            ))

        except sqlite3.IntegrityError:

            raise RenewalDispatchError(
                "RENEWAL_DUPLICATE_OR_PENDING"
            ) from None


def mark_confirmed(
    db_path,
    request_id,
    fingerprint
):

    with sqlite3.connect(
        db_path,
        timeout=5
    ) as db:

        db.execute("PRAGMA synchronous=FULL")

        cursor = db.execute("""
            UPDATE renewal_dispatches
            SET
                status = 'confirmed',
                confirmed_at = ?
            WHERE request_id = ?
              AND contract_hash = ?
              AND status = 'uncertain'
        """, (
            int(time.time()),
            request_id,
            fingerprint
        ))

        if cursor.rowcount != 1:

            raise RenewalDispatchError(
                "RENEWAL_CONFIRMATION_STATE_INVALID"
            )


def post_edit_once(
    connection_factory,
    endpoint_path,
    api_key,
    body
):

    if (
        not isinstance(endpoint_path, str)
        or not re.fullmatch(
            r"/[A-Za-z0-9_-]+/",
            endpoint_path
        )
        or not isinstance(api_key, str)
        or not 1 <= len(api_key) <= 512
        or not isinstance(body, bytes)
        or not 1 <= len(body) <= 16384
    ):

        raise RenewalDispatchError(
            "INVALID_RENEWAL_TRANSPORT"
        )

    path = endpoint_path + "?" + urlencode({

        "api_key": api_key,

        "action": "edit_line"

    })

    connection = connection_factory()

    try:

        connection.request(
            "POST",
            path,
            body=body,
            headers={
                "Accept": "application/json",
                "Content-Type":
                    "application/x-www-form-urlencoded",
                "Cache-Control": "no-cache",
                "Connection": "close",
                "User-Agent": "Gestor-XUI/Renewal"
            }
        )

        response = connection.getresponse()

        raw = response.read(
            4 * 1024 * 1024 + 1
        )

        if (
            response.status != 200
            or not raw
            or len(raw) > 4 * 1024 * 1024
        ):

            raise RenewalDispatchError(
                "RENEWAL_RESPONSE_UNCERTAIN"
            )

        return True

    finally:

        connection.close()


def execute_renewal(
    client,
    db_path,
    request_id,
    panel_id,
    original,
    contract,
    password,
    authorization_verified=False
):

    if authorization_verified is not True:

        return {
            "success": False,
            "code": "RENEWAL_AUTHORIZATION_REQUIRED",
            "dispatchState": "not_sent"
        }

    reserved = False

    try:

        validate_identifier(request_id)
        validate_identifier(panel_id)

        expected = contract["expected"]

        if contract["operation"] != "edit_line":

            raise RenewalDispatchError(
                "INVALID_OPERATION"
            )

        if contract["writeEnabled"] is not False:

            raise RenewalDispatchError(
                "INVALID_CONTRACT"
            )

        if (
            original["remoteLineId"] !=
                expected["remoteLineId"]
            or original["ownerId"] !=
                expected["ownerId"]
            or original["username"] !=
                expected["username"]
            or original["expiresAt"] !=
                expected["previousExpiry"]
            or original["packageId"] !=
                expected["previousPackageId"]
            or expected["expectedExpiry"] <=
                original["expiresAt"]
        ):

            raise RenewalDispatchError(
                "ORIGINAL_CONTRACT_MISMATCH"
            )

        current = read_current(
            client,
            expected["remoteLineId"],
            expected["username"],
            password,
            expected["ownerId"],
            expected["timezone"]
        )

        if current != original:

            return {
                "success": False,
                "code": "REMOTE_CLIENT_CHANGED",
                "dispatchState": "not_sent"
            }

        if (
            not current["enabled"]
            or not current["adminEnabled"]
            or expected["expectedExpiry"] <= int(time.time())
        ):

            raise RenewalDispatchError(
                "INVALID_RENEWAL_STATE"
            )

        pairs = parse_qsl(
            contract["body"].decode("ascii"),
            keep_blank_values=True,
            strict_parsing=True,
            max_num_fields=512
        )

        fields = {}

        for key, value in pairs:

            fields.setdefault(key, []).append(value)

        required = {
            "id",
            "package_id",
            "exp_date",
            "is_trial",
            "max_connections",
            "bouquets_selected",
            "access_output[]"
        }

        if set(fields) != required:

            raise RenewalDispatchError(
                "UNEXPECTED_RENEWAL_FIELDS"
            )

        for field, value in (

            ("id", expected["remoteLineId"]),

            ("package_id", expected["packageId"]),

            ("is_trial", "0"),

            (
                "max_connections",
                str(expected["connections"])
            )

        ):

            if fields[field] != [value]:

                raise RenewalDispatchError(
                    "RENEWAL_BODY_MISMATCH"
                )

        from xui_renewal_verify import parse_expiry

        if len(fields["exp_date"]) != 1:

            raise RenewalDispatchError(
                "INVALID_EXPIRY_FIELD"
            )

        if parse_expiry(
            fields["exp_date"][0],
            expected["timezone"]
        ) != expected["expectedExpiry"]:

            raise RenewalDispatchError(
                "RENEWAL_EXPIRY_MISMATCH"
            )

        if (
            len(fields["bouquets_selected"]) != 1
            or json.loads(
                fields["bouquets_selected"][0]
            ) != expected["bouquets"]
            or fields["access_output[]"] != [
                str(v) for v in expected["outputs"]
            ]
        ):

            raise RenewalDispatchError(
                "RENEWAL_CONTENT_MISMATCH"
            )

        fingerprint = contract_fingerprint(
            panel_id,
            client.endpoint,
            client.api_key,
            contract,
            password
        )

        reserve_dispatch(
            db_path,
            request_id,
            panel_id,
            expected["remoteLineId"],
            fingerprint,
            expected["expectedExpiry"]
        )

        reserved = True

        try:

            post_edit_once(
                lambda: open_connection(
                    client.endpoint,
                    client.approved_origin,
                    client.ip,
                    allow_http=client.allow_http
                ),
                client.path,
                client.api_key,
                contract["body"]
            )

        except Exception:

            # A falha de transporte nao autoriza
            # repetir a solicitacao de escrita.
            pass

        result = verify_renewal(
            client,
            expected,
            password
        )

        if result.get("success") is not True:

            return {
                "success": False,
                "code":
                    "RENEWAL_RECONCILIATION_REQUIRED",
                "dispatchState": "uncertain",
                "retryAllowed": False
            }

        mark_confirmed(
            db_path,
            request_id,
            fingerprint
        )

        return {
            **result,
            "dispatchState": "confirmed",
            "retryAllowed": False
        }

    except Exception:

        return {

            "success": False,

            "code": (
                "RENEWAL_RECONCILIATION_REQUIRED"
                if reserved else
                "RENEWAL_PRECONDITION_FAILED"
            ),

            "dispatchState": (
                "uncertain"
                if reserved else
                "not_sent"
            ),

            "retryAllowed": False

        }
