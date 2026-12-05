"""Read-only storage verification inside the actual renewal worker."""

import os

from pathlib import Path

from xui_renewal_panel_binding import (
    load_binding
)


ROOT = Path(__file__).resolve().parent

DATABASE = ROOT.parent / "data/data.db"


def check_binding(request):

    try:

        if set(request) != {

            "operation",

            "ownerId",

            "clientId",

            "planId",

            "requestId"

        }:

            raise ValueError(
                "INVALID_BINDING_FIELDS"
            )

        if request["ownerId"] != \
                "!SEM_AUTORIZACAO_DE_ORIGEM!":

            raise ValueError(
                "ACCESS_DENIED"
            )

        if os.access(
            DATABASE,
            os.W_OK
        ):

            raise ValueError(
                "DATABASE_NOT_PROTECTED"
            )

        if os.access(

            ROOT.parent / "xui-private/master.key",

            os.R_OK

        ):

            raise ValueError(
                "PRIVATE_KEY_NOT_PROTECTED"
            )

        binding = load_binding(

            DATABASE,

            request["ownerId"],

            request["clientId"],

            request["planId"],

            request["requestId"]

        )

        return {

            "success": True,

            "code": "RENEWAL_WORKER_BINDING_OK",

            "remoteLineId":
                binding["scope"]["remoteLineId"],

            "planId":
                binding["scope"]["planId"],

            "price":
                binding["price"],

            "databaseReadOnly": True,

            "privateKeyProtected": True,

            "writeEnabled": False

        }

    except Exception:

        return {

            "success": False,

            "code": "RENEWAL_WORKER_BINDING_FAILED",

            "writeEnabled": False,

            "dispatchState": "not_sent"

        }

