"""Restricted renewal preparation and authorized dispatch."""

import time
import json
import hashlib

from pathlib import Path

from xui_renewal_contract import (
    prepare_renewal,
    positive_id
)

from xui_renewal_verify import read_current

from xui_trial_cat146 import (
    read_owner,
    read_package
)

from xui_renewal_policy import (
    load_policy,
    authorize
)

from xui_renewal_dispatch import (
    execute_renewal,
    validate_identifier,
    contract_fingerprint
)


STATE_DB = Path(
    "/srv/gestor-isolado/state/gestor-xui-dispatch/"
    "renewal.sqlite3"
)


class RenewalExecutionError(RuntimeError):
    pass


def prepare_conversion(
    client,
    binding,
    username,
    password,
    base_epoch
):

    required = {

        "panelId",
        "planId",
        "trialId",
        "remoteLineId",
        "ownerId",
        "packageId",
        "previousExpiry",
        "durationValue",
        "durationUnit",
        "connections",
        "timezone",
        "expiryFormat"

    }

    if (
        not isinstance(binding, dict)
        or set(binding) != required
    ):

        raise RenewalExecutionError(
            "INVALID_RENEWAL_BINDING"
        )

    for field in (
        "panelId",
        "planId",
        "trialId"
    ):

        validate_identifier(
            binding[field]
        )

    # Initial homologation is restricted to
    # the explicitly selected test and plan.

    if (
        binding["panelId"] != "!SEM_AUTORIZACAO_DE_ORIGEM!"
        or binding["planId"] != "!SEM_AUTORIZACAO_DE_ORIGEM!"
        or binding["trialId"] != "!SEM_AUTORIZACAO_DE_ORIGEM!"
        or binding["remoteLineId"] != "!INATIVO!"
        or binding["ownerId"] != "1"
        or binding["packageId"] != "1"
        or type(binding["durationValue"]) is not int
        or binding["durationValue"] != 1
        or binding["durationUnit"] != "months"
        or type(binding["connections"]) is not int
        or binding["connections"] != 1
        or binding["timezone"] != "America/Sao_Paulo"
        or binding["expiryFormat"] not in (
            "epoch",
            "local_datetime"
        )
    ):

        raise RenewalExecutionError(
            "HOMOLOGATION_SCOPE_MISMATCH"
        )

    now = int(time.time())

    if (
        type(base_epoch) is not int
        or abs(now - base_epoch) > 300
    ):

        raise RenewalExecutionError(
            "RENEWAL_PREVIEW_EXPIRED"
        )

    owner = read_owner(client)

    if owner != positive_id(
        binding["ownerId"]
    ):

        raise RenewalExecutionError(
            "REMOTE_OWNER_MISMATCH"
        )

    current = read_current(
        client,
        binding["remoteLineId"],
        username,
        password,
        owner,
        binding["timezone"]
    )

    if (
        current["isTrial"] is not True
        or current["expiresAt"] !=
            binding["previousExpiry"]
        or current["packageId"] !=
            binding["packageId"]
        or current["connections"] !=
            binding["connections"]
    ):

        raise RenewalExecutionError(
            "REMOTE_CLIENT_CHANGED"
        )

    remote_package = read_package(
        client,
        binding["packageId"]
    )

    if (
        remote_package["packageId"] !=
        binding["packageId"]
    ):

        raise RenewalExecutionError(
            "REMOTE_PACKAGE_MISMATCH"
        )

    plan = {

        "packageId":
            remote_package["packageId"],

        "durationValue":
            binding["durationValue"],

        "durationUnit":
            binding["durationUnit"],

        "connections":
            binding["connections"],

        "isTest": False,

        "bouquets":
            remote_package["bouquets"],

        "outputs":
            remote_package["outputs"],

        "maxConnections":
            remote_package["maxConnections"]

    }

    contract = prepare_renewal(
        current,
        plan,
        base_epoch,
        binding["timezone"],
        binding["expiryFormat"]
    )

    if contract["strategy"] != "trial_conversion":

        raise RenewalExecutionError(
            "INVALID_CONVERSION_STRATEGY"
        )

    return current, contract


def prepare_preview(
    client,
    binding,
    username,
    password,
    base_epoch
):

    current, contract = prepare_conversion(
        client,
        binding,
        username,
        password,
        base_epoch
    )

    expected = contract["expected"]

    fingerprint = contract_fingerprint(
        binding["panelId"],
        client.endpoint,
        client.api_key,
        contract,
        password
    )

    return {

        "success": True,

        "code": "RENEWAL_PREVIEW_READY",

        "remoteLineId":
            expected["remoteLineId"],

        "packageId":
            expected["packageId"],

        "previousExpiry":
            expected["previousExpiry"],

        "expectedExpiry":
            expected["expectedExpiry"],

        "previousLocalDate":
            contract["previousLocalDate"],

        "newLocalDate":
            contract["newLocalDate"],

        "connections":
            expected["connections"],

        "bouquets":
            expected["bouquets"],

        "outputs":
            expected["outputs"],

        "baseEpoch": base_epoch,

        "contractHash": fingerprint,

        "expiryFormat":
            contract["expiryFormat"],

        "writeEnabled": False,

        "renewalVerified": False

    }


def execute_authorized_conversion(
    client,
    binding,
    username,
    password,
    base_epoch,
    approved_contract_hash,
    request_id,
    db_path=STATE_DB
):

    try:

        validate_identifier(request_id)

        if (
            not isinstance(
                approved_contract_hash,
                str
            )
            or len(approved_contract_hash) != 64
        ):

            raise RenewalExecutionError(
                "INVALID_APPROVED_CONTRACT"
            )

        policy = load_policy()

        if not policy["rules"]:

            return {

                "success": False,

                "code":
                    "RENEWAL_AUTHORIZATION_REQUIRED",

                "dispatchState": "not_sent"

            }

        current, contract = prepare_conversion(
            client,
            binding,
            username,
            password,
            base_epoch
        )

        fingerprint = contract_fingerprint(
            binding["panelId"],
            client.endpoint,
            client.api_key,
            contract,
            password
        )

        if fingerprint != approved_contract_hash:

            raise RenewalExecutionError(
                "APPROVED_CONTRACT_MISMATCH"
            )

        expected = contract["expected"]

        authorized = authorize(
            policy,
            panel_id=binding["panelId"],
            plan_id=binding["planId"],
            trial_id=binding["trialId"],
            remote_line_id=binding["remoteLineId"],
            endpoint=client.endpoint,
            api_key=client.api_key,
            package_id=binding["packageId"],
            duration_value=binding["durationValue"],
            duration_unit=binding["durationUnit"],
            connections=binding["connections"],
            expected_expiry=expected["expectedExpiry"]
        )

        if authorized is not True:

            raise RenewalExecutionError(
                "RENEWAL_AUTHORIZATION_REQUIRED"
            )

    except Exception:

        return {

            "success": False,

            "code": "RENEWAL_PRECONDITION_FAILED",

            "dispatchState": "not_sent",

            "retryAllowed": False

        }

    # Once dispatch starts, uncertainty must
    # never be reported as a safe retry.

    try:

        return execute_renewal(
            client,
            db_path,
            request_id,
            binding["panelId"],
            current,
            contract,
            password,
            authorization_verified=True
        )

    except Exception:

        return {

            "success": False,

            "code":
                "RENEWAL_RECONCILIATION_REQUIRED",

            "dispatchState": "uncertain",

            "retryAllowed": False

        }
