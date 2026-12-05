"""Shared UTC wall-time validation."""
from datetime import datetime, timezone as utc


def wall_time(value, zone):
    """Parse a local browser datetime, rejecting DST gaps and ambiguous folds."""
    local = datetime.fromisoformat(value)
    if local.tzinfo is not None:
        raise ValueError("Use local date and time.")
    if local.year < 1900 or local.year > 2100:
        raise ValueError("Choose a date from 1900 through 2100.")
    candidates = {local.replace(tzinfo=zone, fold=fold).astimezone(utc.utc) for fold in (0, 1)}
    valid = [item for item in candidates if item.astimezone(zone).replace(tzinfo=None) == local]
    if len(valid) != 1:
        raise ValueError("That local time is ambiguous or does not exist. Choose another time.")
    return valid[0]


