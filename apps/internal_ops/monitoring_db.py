"""Bound PostgreSQL statements/locks without changing pooled session defaults."""
from contextlib import contextmanager
from django.db import connection


@contextmanager
def database_budget(*, statement_ms, lock_ms=1500):
    if not connection.in_atomic_block:
        raise RuntimeError("Monitoring database budget requires a transaction")
    if connection.vendor != "postgresql":
        yield
        return
    with connection.cursor() as cursor:
        cursor.execute("SELECT current_setting('statement_timeout'), current_setting('lock_timeout')")
        previous = cursor.fetchone()
        cursor.execute("SELECT set_config('statement_timeout', %s, true), set_config('lock_timeout', %s, true)",
                       [str(statement_ms)+"ms",str(lock_ms)+"ms"])
    try:
        yield
    finally:
        # The atomic block will roll back transaction-local settings on failure.
        if not connection.needs_rollback:
            with connection.cursor() as cursor:
                cursor.execute("SELECT set_config('statement_timeout', %s, true), set_config('lock_timeout', %s, true)",previous)
