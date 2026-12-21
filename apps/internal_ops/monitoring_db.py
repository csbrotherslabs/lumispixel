"""Bound PostgreSQL statements/locks without changing pooled session defaults."""
from contextlib import contextmanager
from functools import wraps
from django.db import connection, transaction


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
    except BaseException:
        # The enclosing atomic block rolls back transaction-local settings.
        raise
    else:
        if not connection.needs_rollback:
            with connection.cursor() as cursor:
                cursor.execute("SELECT set_config('statement_timeout', %s, true), set_config('lock_timeout', %s, true)",previous)


def bounded_transaction(*, statement_ms=5000, lock_ms=2000):
    """Apply the budget before any row lock, roll back on failure."""
    def decorate(fn):
        @wraps(fn)
        def wrapped(*args,**kwargs):
            with transaction.atomic(), database_budget(statement_ms=statement_ms,lock_ms=lock_ms):
                return fn(*args,**kwargs)
        return wrapped
    return decorate
