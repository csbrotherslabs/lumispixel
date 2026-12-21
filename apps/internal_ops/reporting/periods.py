"""Bounded closed UTC reporting windows. Calendar scheduling is deferred."""
from datetime import timedelta
from django.core.exceptions import ValidationError
from ..intelligence_contracts import Period, require_elapsed_period
from ..intelligence_history import days

MAX_DAYS = 92
HISTORY_CHUNK = 91

def window(period):
    if not isinstance(period, Period):
        raise ValidationError("Invalid report period.")
    require_elapsed_period(period)
    days(period, maximum=MAX_DAYS)
    return period

def comparison(period):
    return window(window(period).previous())

def bucket_chunks(period):
    buckets = days(window(period), maximum=MAX_DAYS)
    return tuple(buckets[i:i+HISTORY_CHUNK] for i in range(0, len(buckets), HISTORY_CHUNK))
