"""Calendar-aware XUI renewal calculations."""

import calendar

from datetime import datetime, timedelta
from zoneinfo import ZoneInfo


MAX_EXPIRY = 4102444800


class RenewalDateError(ValueError):
    pass


def require_epoch(value):

    if (
        type(value) is not int
        or not 1 <= value <= MAX_EXPIRY
    ):

        raise RenewalDateError(
            "INVALID_EXPIRY"
        )

    return value


def resolve_local(value, zone, preferred_fold=0):

    candidates = {}

    for fold in (0, 1):

        candidate = value.replace(
            tzinfo=zone,
            fold=fold
        )

        epoch = int(candidate.timestamp())

        roundtrip = datetime.fromtimestamp(
            epoch,
            zone
        )

        if roundtrip.replace(tzinfo=None) == value:

            candidates[fold] = epoch

    if not candidates:

        raise RenewalDateError(
            "NONEXISTENT_LOCAL_TIME"
        )

    if preferred_fold in candidates:

        return candidates[preferred_fold]

    return next(iter(candidates.values()))


def add_calendar_months(base, months):

    month_index = (
        base.year * 12
        + base.month - 1
        + months
    )

    year, month = divmod(
        month_index,
        12
    )

    month += 1

    if not 1970 <= year <= 2100:

        raise RenewalDateError(
            "INVALID_TARGET_YEAR"
        )

    day = min(
        base.day,
        calendar.monthrange(year, month)[1]
    )

    return base.replace(
        year=year,
        month=month,
        day=day
    )


def calculate_renewal(
    current_expiry,
    now,
    duration_value,
    duration_unit,
    timezone_name,
    converting_trial=False
):

    require_epoch(current_expiry)
    require_epoch(now)

    if type(converting_trial) is not bool:

        raise RenewalDateError(
            "INVALID_CONVERSION"
        )

    limits = {
        "minutes": 525600,
        "hours": 8760,
        "days": 366,
        "months": 12,
        "years": 1
    }

    if (
        not isinstance(duration_unit, str)
        or duration_unit not in limits
        or type(duration_value) is not int
        or not 1 <= duration_value <= limits[duration_unit]
    ):

        raise RenewalDateError(
            "INVALID_DURATION"
        )

    if (
        not isinstance(timezone_name, str)
        or not 1 <= len(timezone_name) <= 100
    ):

        raise RenewalDateError(
            "INVALID_TIMEZONE"
        )

    try:

        zone = ZoneInfo(timezone_name)

    except Exception:

        raise RenewalDateError(
            "INVALID_TIMEZONE"
        ) from None

    if converting_trial:

        base_epoch = now
        strategy = "trial_conversion"

    elif current_expiry > now:

        base_epoch = current_expiry
        strategy = "active_extension"

    else:

        base_epoch = now
        strategy = "expired_extension"

    base = datetime.fromtimestamp(
        base_epoch,
        zone
    )

    if duration_unit == "minutes":

        expiry = (
            base_epoch +
            duration_value * 60
        )

    elif duration_unit == "hours":

        expiry = (
            base_epoch +
            duration_value * 3600
        )

    else:

        local_base = base.replace(
            tzinfo=None
        )

        if duration_unit == "days":

            target = (
                local_base +
                timedelta(days=duration_value)
            )

        elif duration_unit == "months":

            target = add_calendar_months(
                local_base,
                duration_value
            )

        else:

            target = add_calendar_months(
                local_base,
                duration_value * 12
            )

        expiry = resolve_local(
            target,
            zone,
            preferred_fold=base.fold
        )

    require_epoch(expiry)

    if expiry <= base_epoch:

        raise RenewalDateError(
            "INVALID_NEW_EXPIRY"
        )

    if (
        converting_trial
        and expiry < current_expiry
    ):

        raise RenewalDateError(
            "CONVERSION_WOULD_SHORTEN_ACCESS"
        )

    return {

        "strategy": strategy,

        "previousExpiry": current_expiry,

        "baseExpiry": base_epoch,

        "expectedExpiry": expiry,

        "durationValue": duration_value,

        "durationUnit": duration_unit,

        "timezone": timezone_name,

        "previousLocalDate":
            datetime.fromtimestamp(
                current_expiry, zone
            ).strftime("%Y-%m-%d %H:%M:%S"),

        "newLocalDate":
            datetime.fromtimestamp(
                expiry, zone
            ).strftime("%Y-%m-%d %H:%M:%S")

    }
