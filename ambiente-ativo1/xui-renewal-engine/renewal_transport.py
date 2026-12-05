import json
import hmac
import time
import hashlib
import secrets
import re
import os
import stat

from pathlib import Path


ROOT = Path(__file__).resolve().parent

MAX_SIZE = 16384

PURPOSE = "gestor-xui-renewal-transport-v1"


def require(condition, code):

    if not condition:
        raise ValueError(code)


def load_key():

    fd = os.open(
        ROOT / "transport.key",
        os.O_RDONLY |
        os.O_NOFOLLOW |
        os.O_CLOEXEC
    )

    with os.fdopen(fd, "rb") as stream:

        info = os.fstat(stream.fileno())

        require(
            stat.S_ISREG(info.st_mode)
            and info.st_uid == 0
            and info.st_mode & 0o022 == 0
            and info.st_size == 32,
            "INVALID_TRANSPORT_KEY"
        )

        key = stream.read(33)

    require(
        len(key) == 32,
        "INVALID_TRANSPORT_KEY"
    )

    return key


def canonical(data):

    return json.dumps(
        data,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=True,
        allow_nan=False
    ).encode("utf-8")


def sign(payload):

    now = int(time.time())

    envelope = {

        "purpose": PURPOSE,

        "issuedAt": now,

        "expiresAt": now + 60,

        "nonce": secrets.token_hex(24),

        "payload": payload

    }

    envelope["signature"] = hmac.new(
        load_key(),
        canonical(envelope),
        hashlib.sha256
    ).hexdigest()

    return envelope


def verify(envelope):

    require(
        isinstance(envelope, dict)
        and set(envelope) == {
            "purpose",
            "issuedAt",
            "expiresAt",
            "nonce",
            "payload",
            "signature"
        },
        "INVALID_ENVELOPE"
    )

    require(
        envelope["purpose"] == PURPOSE,
        "INVALID_PURPOSE"
    )

    now = int(time.time())

    require(
        type(envelope["issuedAt"]) is int
        and type(envelope["expiresAt"]) is int
        and envelope["issuedAt"] <= now + 5
        and envelope["expiresAt"] > now
        and 1 <=
            envelope["expiresAt"] -
            envelope["issuedAt"] <= 60,
        "EXPIRED_ENVELOPE"
    )

    require(
        isinstance(envelope["nonce"], str)
        and re.fullmatch(
            r"[a-f0-9]{48}",
            envelope["nonce"]
        ) is not None,
        "INVALID_NONCE"
    )

    signature = envelope["signature"]

    require(
        isinstance(signature, str)
        and re.fullmatch(
            r"[a-f0-9]{64}",
            signature
        ) is not None,
        "INVALID_SIGNATURE"
    )

    unsigned = {
        key: value
        for key, value in envelope.items()
        if key != "signature"
    }

    expected = hmac.new(
        load_key(),
        canonical(unsigned),
        hashlib.sha256
    ).hexdigest()

    require(
        hmac.compare_digest(
            signature,
            expected
        ),
        "AUTHORIZATION_DENIED"
    )

    require(
        isinstance(envelope["payload"], dict),
        "INVALID_PAYLOAD"
    )

    return envelope["payload"]

