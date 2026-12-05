"""Short-lived reservation authorization for CAT146."""

import hashlib
import hmac
import json
import re
import time


MAX_TTL = 120

PURPOSE = "gestor-xui-cat146-dispatch-v1"


class ReservationAuthorizationError(Exception):
    pass


def fail():

    raise ReservationAuthorizationError(
        "CAT146_RESERVATION_NOT_AUTHORIZED"
    )


def valid_digest(value):

    return (
        isinstance(value, str)
        and re.fullmatch(
            r"[0-9a-f]{64}",
            value
        ) is not None
    )


def validate_key(key):

    if (
        not isinstance(key, bytes)
        or len(key) != 32
    ):
        fail()

    return key


def canonical_message(
    request_id,
    contract_digest,
    issued_at,
    expires_at
):

    if (
        not isinstance(request_id, str)
        or not re.fullmatch(
            r"[A-Za-z0-9_-]{15,64}",
            request_id
        )
        or not valid_digest(contract_digest)
        or type(issued_at) is not int
        or type(expires_at) is not int
        or not 1 <= expires_at - issued_at <= MAX_TTL
    ):

        fail()

    return json.dumps(
        {
            "purpose": PURPOSE,
            "requestId": request_id,
            "contractDigest": contract_digest,
            "issuedAt": issued_at,
            "expiresAt": expires_at
        },
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=True
    ).encode("utf-8")


def issue(
    key,
    request_id,
    contract_digest,
    ttl=60
):

    validate_key(key)

    if (
        type(ttl) is not int
        or not 1 <= ttl <= MAX_TTL
    ):
        fail()

    issued_at = int(time.time())
    expires_at = issued_at + ttl

    message = canonical_message(
        request_id,
        contract_digest,
        issued_at,
        expires_at
    )

    signature = hmac.new(
        key,
        message,
        hashlib.sha256
    ).hexdigest()

    return {
        "version": 1,
        "requestId": request_id,
        "contractDigest": contract_digest,
        "issuedAt": issued_at,
        "expiresAt": expires_at,
        "signature": signature
    }


def verify(
    key,
    authorization,
    request_id,
    contract_digest
):

    try:

        validate_key(key)

        fields = {
            "version",
            "requestId",
            "contractDigest",
            "issuedAt",
            "expiresAt",
            "signature"
        }

        if (
            not isinstance(authorization, dict)
            or set(authorization) != fields
            or type(authorization["version"]) is not int
            or authorization["version"] != 1
            or authorization["requestId"] != request_id
            or authorization["contractDigest"] != contract_digest
            or not valid_digest(
                authorization["signature"]
            )
        ):

            return False

        message = canonical_message(
            request_id,
            contract_digest,
            authorization["issuedAt"],
            authorization["expiresAt"]
        )

        now = int(time.time())

        if (
            authorization["issuedAt"] > now + 5
            or authorization["expiresAt"] <= now
        ):

            return False

        expected = hmac.new(
            key,
            message,
            hashlib.sha256
        ).hexdigest()

        return hmac.compare_digest(
            expected,
            authorization["signature"]
        )

    except Exception:

        return False


def build_verifier(
    key,
    authorization
):

    validate_key(key)

    if not isinstance(authorization, dict):
        fail()

    saved = dict(authorization)

    def verify_reservation(
        request_id,
        contract_digest
    ):

        return verify(
            key,
            saved,
            request_id,
            contract_digest
        )

    return verify_reservation
