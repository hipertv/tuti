import sys
import os
import json
import socket
import struct
import pwd
import sqlite3
import time
import signal

from pathlib import Path

from renewal_transport import (
    verify,
    canonical,
    MAX_SIZE
)


ROOT = Path(__file__).resolve().parent

STATE = Path("/srv/gestor-isolado/state/gestor-xui-renewal")

EXPECTED_UID = pwd.getpwnam("gestorsaas").pw_uid


def failure(code):

    return {
        "success": False,
        "code": code,
        "writeEnabled": False,
        "dispatchState": "not_sent"
    }


def deadline(*args):

    raise TimeoutError()


def consume_nonce(envelope):

    with sqlite3.connect(
        STATE / "transport.sqlite3",
        timeout=3
    ) as db:

        db.execute("PRAGMA synchronous=FULL")

        db.execute("""
            CREATE TABLE IF NOT EXISTS used_nonces (
                nonce TEXT PRIMARY KEY,
                expires_at INTEGER NOT NULL
            )
        """)

        db.execute("BEGIN IMMEDIATE")

        db.execute("""
            DELETE FROM used_nonces
            WHERE expires_at < ?
        """, (int(time.time()),))

        db.execute("""
            INSERT INTO used_nonces (
                nonce,
                expires_at
            ) VALUES (?, ?)
        """, (
            envelope["nonce"],
            envelope["expiresAt"]
        ))


def process(envelope):

    payload = verify(envelope)

    consume_nonce(envelope)

    policy = json.loads(
        (ROOT / "policy.json").read_text()
    )

    if payload == {"operation": "health"}:

        return {
            "success": True,
            "code": "RENEWAL_TRANSPORT_HEALTHY",
            "authenticated": True,
            "writeEnabled": False,
            "policyEnabled":
                policy.get("enabled") is True
        }


    if payload.get("operation") == "client_access_verify":

        from client_access_verify import safe_execute

        return safe_execute(payload)


    if payload.get("operation") == "renewal_panel_preview":

        from renewal_preview_adapter import (
            safe_execute_preview
        )

        return safe_execute_preview(payload)


    if payload.get("operation") == "renewal_panel_dispatch":

        from renewal_worker_dispatch import dispatch

        return dispatch(payload)


    if payload.get("operation") == "renewal_binding_check":

        from renewal_binding_check import check_binding

        return check_binding(payload)


    if payload.get("operation") == "finalize_sync":

        from renewal_sync_finalize import safe_finalize

        return safe_finalize(payload)


    if payload.get("operation") == "confirm_intent":

        try:

            if set(payload) != {
                "operation",
                "ownerId",
                "clientId",
                "planId",
                "requestId",
                "confirmation"
            }:

                raise ValueError("INVALID_CONFIRMATION_FIELDS")

            if payload["ownerId"] != "!SEM_AUTORIZACAO_DE_ORIGEM!":

                raise ValueError("ACCESS_DENIED")

            from renewal_confirmation import confirm_request

            return confirm_request({
                key: value
                for key, value in payload.items()
                if key != "operation"
            })

        except ValueError as error:

            import re

            code = str(error)

            if not re.fullmatch(
                r"[A-Z0-9_]{3,80}",
                code
            ):

                code = "CONFIRMATION_REJECTED"

            return {
                "success": False,
                "code": code,
                "writeEnabled": False,
                "dispatchState": "not_sent"
            }

        except Exception:

            return {
                "success": False,
                "code": "CONFIRMATION_UNAVAILABLE",
                "writeEnabled": False,
                "dispatchState": "not_sent"
            }

    if policy.get("enabled") is not True:

        return failure(
            "RENEWAL_POLICY_DISABLED"
        )

    return failure(
        "RENEWAL_DISPATCH_NOT_RELEASED"
    )


def main():

    signal.signal(signal.SIGALRM, deadline)
    signal.alarm(65)

    with socket.socket(fileno=0) as connection:

        connection.settimeout(5)

        try:

            peer = connection.getsockopt(
                socket.SOL_SOCKET,
                socket.SO_PEERCRED,
                struct.calcsize("3i")
            )

            pid, uid, gid = struct.unpack(
                "3i",
                peer
            )

            if uid != EXPECTED_UID:

                result = failure(
                    "PEER_NOT_AUTHORIZED"
                )

            else:

                raw = bytearray()

                while True:

                    chunk = connection.recv(4096)

                    if not chunk:
                        break

                    raw.extend(chunk)

                    if len(raw) > MAX_SIZE:
                        raise ValueError(
                            "REQUEST_TOO_LARGE"
                        )

                result = process(
                    json.loads(raw)
                )

        except sqlite3.IntegrityError:

            result = failure(
                "REQUEST_REPLAY_BLOCKED"
            )

        except Exception:

            result = failure(
                "RENEWAL_REQUEST_REJECTED"
            )

        try:

            connection.sendall(
                canonical(result)
            )

        finally:

            signal.alarm(0)


if __name__ == "__main__":

    main()

