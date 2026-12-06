"""Read-only native XUI package catalogue."""

import json
import re
from decimal import Decimal, InvalidOperation

from xui_compat import XuiClient, api_status
from xui_protocols import parse_endpoint
from xui_authorization import authorize_from_policy
from xui_auto_destination import resolve_public_destination
from xui_transport import TransportError


MAX_ITEMS = 2000
MAX_BOUQUETS = 2000

ID_PATTERN = re.compile(
    r"[1-9][0-9]{0,9}"
)


def first(row, *keys):

    for key in keys:

        if key in row and row[key] is not None:
            return row[key]

    return None


def identifier(value):

    if type(value) not in (str, int):
        raise TransportError("INVALID_REMOTE_ID")

    value = str(value).strip()

    if (
        not ID_PATTERN.fullmatch(value)
        or int(value) > 2147483647
    ):

        raise TransportError("INVALID_REMOTE_ID")

    return value


def safe_name(value):

    if not isinstance(value, str):

        raise TransportError(
            "INVALID_REMOTE_NAME"
        )

    value = value.strip()

    if (
        not value
        or len(value) > 255
        or any(ord(c) < 32 for c in value)
    ):

        raise TransportError(
            "INVALID_REMOTE_NAME"
        )

    return value


def optional_number(value, integer=False):

    if value is None or value == "":
        return None

    if type(value) not in (
        str, int, float
    ):
        raise TransportError(
            "INVALID_REMOTE_NUMBER"
        )

    try:

        number = Decimal(str(value))

    except InvalidOperation:

        raise TransportError(
            "INVALID_REMOTE_NUMBER"
        ) from None

    if (
        not number.is_finite()
        or number < 0
        or number > 2147483647
    ):

        raise TransportError(
            "INVALID_REMOTE_NUMBER"
        )

    if integer:

        if number != number.to_integral_value():

            raise TransportError(
                "INVALID_REMOTE_NUMBER"
            )

        return int(number)

    return format(number, "f")


def optional_unit(value):

    if value is None or value == "":
        return None

    if not isinstance(value, str):

        raise TransportError(
            "INVALID_DURATION_UNIT"
        )

    value = value.strip().lower()

    units = {
        "minute": "minutes",
        "minutes": "minutes",
        "hour": "hours",
        "hours": "hours",
        "day": "days",
        "days": "days",
        "month": "months",
        "months": "months",
        "year": "years",
        "years": "years"
    }

    if value not in units:

        raise TransportError(
            "INVALID_DURATION_UNIT"
        )

    return units[value]


def optional_bool(value):

    if value is None or value == "":
        return None

    if value is True:
        return True

    if value is False:
        return False

    if type(value) in (str, int):

        normalized = str(value).strip().lower()

        if normalized in ("1", "true", "yes"):
            return True

        if normalized in ("0", "false", "no"):
            return False

    raise TransportError(
        "INVALID_REMOTE_BOOLEAN"
    )


def bouquet_ids(value):

    if value is None:
        return None

    if isinstance(value, str):

        if len(value) > 65536:

            raise TransportError(
                "BOUQUET_LIMIT_EXCEEDED"
            )

        try:

            value = json.loads(value)

        except (
            ValueError,
            RecursionError
        ):

            raise TransportError(
                "INVALID_BOUQUET_FORMAT"
            ) from None

    if not isinstance(value, list):

        raise TransportError(
            "INVALID_BOUQUET_FORMAT"
        )

    if len(value) > MAX_BOUQUETS:

        raise TransportError(
            "BOUQUET_LIMIT_EXCEEDED"
        )

    result = []

    for item in value:

        if isinstance(item, dict):

            item = first(
                item,
                "id",
                "bouquet_id"
            )

        item = identifier(item)

        if item not in result:
            result.append(item)

    return result


def catalogue_rows(payload, kind):

    api_status(payload)

    source = payload

    for depth in range(5):

        if isinstance(source, list):

            if len(source) > MAX_ITEMS:

                raise TransportError(
                    "CATALOGUE_LIMIT_EXCEEDED"
                )

            if any(
                not isinstance(row, dict)
                for row in source
            ):

                raise TransportError(
                    "INVALID_CATALOGUE_FORMAT"
                )

            return source

        if not isinstance(source, dict):
            break

        if (
            kind == "packages"
            and (
                "package_name" in source
                or "package_id" in source
                or "official_duration" in source
                or "trial_duration" in source
            )
        ):

            return [source]

        if (
            kind == "bouquets"
            and (
                "bouquet_name" in source
                or "bouquet_id" in source
            )
        ):

            return [source]

        wrapper = first(
            source,
            kind,
            "data",
            "results"
        )

        if isinstance(wrapper, (dict, list)):

            source = wrapper
            continue

        if source and all(
            isinstance(row, dict)
            and ID_PATTERN.fullmatch(str(key))
            for key, row in source.items()
        ):

            if len(source) > MAX_ITEMS:

                raise TransportError(
                    "CATALOGUE_LIMIT_EXCEEDED"
                )

            rows = []

            for key, row in source.items():

                row = dict(row)

                remote_id = first(
                    row,
                    "id",
                    "package_id",
                    "packageId",
                    "bouquet_id"
                )

                if remote_id is None:

                    row["id"] = key

                elif identifier(remote_id) != identifier(key):

                    raise TransportError(
                        "REMOTE_ID_MISMATCH"
                    )

                rows.append(row)

            return rows

        break

    raise TransportError(
        "INVALID_CATALOGUE_FORMAT"
    )


def normalize_package(row):

    package_id = identifier(
        first(
            row,
            "id",
            "package_id",
            "packageId"
        )
    )

    name = safe_name(
        first(
            row,
            "package_name",
            "name",
            "title"
        )
    )

    return {

        "id": package_id,

        "name": name,

        "isTrial": optional_bool(
            first(
                row,
                "is_trial",
                "trial"
            )
        ),

        "officialCredits": optional_number(
            first(
                row,
                "official_credits",
                "credits",
                "cost_credits"
            )
        ),

        "officialDuration": optional_number(
            first(
                row,
                "official_duration",
                "duration"
            ),
            integer=True
        ),

        "officialDurationUnit": optional_unit(
            first(
                row,
                "official_duration_in",
                "duration_in"
            )
        ),

        "trialCredits": optional_number(
            first(
                row,
                "trial_credits"
            )
        ),

        "trialDuration": optional_number(
            first(
                row,
                "trial_duration"
            ),
            integer=True
        ),

        "trialDurationUnit": optional_unit(
            first(
                row,
                "trial_duration_in"
            )
        ),

        "maxConnections": optional_number(
            first(
                row,
                "max_connections"
            ),
            integer=True
        ),

        "bouquetIds": bouquet_ids(
            first(
                row,
                "bouquets",
                "bouquet",
                "bouquets_selected"
            )
        )

    }


def normalize_bouquet(row):

    return {

        "id": identifier(
            first(
                row,
                "id",
                "bouquet_id"
            )
        ),

        "name": safe_name(
            first(
                row,
                "bouquet_name",
                "name",
                "title"
            )
        ),

        # Adult classification is not inferred
        # from bouquet names.
        "adultContent": None

    }


def normalized_catalogue(payload, kind):

    rows = catalogue_rows(
        payload,
        kind
    )

    normalizer = (
        normalize_package
        if kind == "packages"
        else normalize_bouquet
    )

    result = {}

    for row in rows:

        record = normalizer(row)

        remote_id = record["id"]

        if (
            remote_id in result
            and result[remote_id] != record
        ):

            raise TransportError(
                "DUPLICATE_REMOTE_ID"
            )

        result[remote_id] = record

    return sorted(
        result.values(),
        key=lambda row: int(row["id"])
    )


def read_catalogue(
    endpoint,
    api_key,
    allow_http,
    operation,
    package_id=None
):

    if operation not in (
        "packages",
        "bouquets",
        "package",
        "package_trial"
    ):

        raise TransportError(
            "OPERATION_NOT_ALLOWED"
        )

    if type(allow_http) is not bool:

        raise TransportError(
            "INVALID_REQUEST"
        )

    parsed = parse_endpoint(endpoint)

    if parsed["path"] == "/":

        raise TransportError(
            "ACCESS_CODE_REQUIRED"
        )

    policy = resolve_public_destination(
        parsed["endpoint"],
        allow_http=allow_http
    )

    destination = authorize_from_policy(
        parsed["endpoint"],
        policy,
        consent=allow_http
    )

    client = XuiClient(
        parsed["endpoint"],
        api_key,
        destination,
        allow_http=allow_http
    )

    actions = {
        "packages": "get_packages",
        "bouquets": "get_bouquets",
        "package": "get_package",
        "package_trial": "get_package_trial"
    }

    params = {}

    if operation in (
        "package",
        "package_trial"
    ):

        params["id"] = int(
            identifier(package_id)
        )

    elif package_id is not None:

        raise TransportError(
            "INVALID_PARAMETERS"
        )

    payload = client.request(
        actions[operation],
        params
    )

    kind = (
        "bouquets"
        if operation == "bouquets"
        else "packages"
    )

    records = normalized_catalogue(
        payload,
        kind
    )

    if operation in (
        "package",
        "package_trial"
    ):

        if (
            len(records) != 1
            or records[0]["id"] != str(params["id"])
        ):

            raise TransportError(
                "REMOTE_ID_MISMATCH"
            )

    return {

        "success": True,

        "code": "XUI_CATALOGUE_OK",

        "operation": operation,

        "count": len(records),

        "records": records

    }
