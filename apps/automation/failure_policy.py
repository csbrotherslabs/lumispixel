"""Conservative classification for database-only handlers.

Unknown exceptions retain the bounded automatic retry contract. Only explicitly
declared permanent failures or an absent allowlisted definition fail immediately.
Email transport is governed separately by its outbox.
"""


class PermanentExecutionError(Exception):
    """A known invalid execution contract; do not automatically retry."""


class UnknownAutomationDefinition(PermanentExecutionError):
    """No allowlisted platform handler is registered."""


def permanent_failure(exc):
    return isinstance(exc, PermanentExecutionError)


PERMANENT_CODES = frozenset({"PermanentExecutionError", "UnknownAutomationDefinition"})
