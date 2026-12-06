"""Persistent execution contract for CAT146."""

import time

from xui_trial_cat146_execute import (
    prepare_execution
)

from xui_transport import TransportError


def snapshot_from_prepared(prepared):

    fields = prepared["fields"]

    return {
        "ownerId": fields["member_id"],
        "packageId": fields["package_id"],
        "bouquets": prepared["expectedBouquets"],
        "outputs": prepared["expectedOutputs"],
        "connections": prepared["connections"],
        "expectedExpiry": prepared["expectedExpiry"],
        "timezone": prepared["timezone"]
    }


def prepare_contract(
    client,
    package_id,
    username,
    password,
    duration_seconds,
    connections,
    timezone_name,
    started_at
):

    prepared = prepare_execution(
        client,
        package_id,
        username,
        password,
        duration_seconds,
        connections,
        timezone_name,
        started_at
    )

    snapshot = snapshot_from_prepared(
        prepared
    )

    return {
        "success": True,
        "code": "CAT146_CONTRACT_PREPARED",
        "snapshot": snapshot,
        "writeEnabled": False,
        "creationVerified": False
    }


def verify_contract(
    prepared,
    persisted_snapshot
):

    if not isinstance(
        persisted_snapshot,
        dict
    ):
        raise TransportError(
            "CAT146_SNAPSHOT_REQUIRED"
        )

    current = snapshot_from_prepared(
        prepared
    )

    for key, value in current.items():

        stored = persisted_snapshot.get(key)

        if (
            type(stored) is not type(value)
            or stored != value
        ):

            raise TransportError(
                "CAT146_SNAPSHOT_MISMATCH"
            )

    expiry = current["expectedExpiry"]

    if expiry <= int(time.time()):

        raise TransportError(
            "CAT146_CONTRACT_EXPIRED"
        )

    return True
