"""Allowlisted platform handlers. Only transactional database effects are supported."""
from dataclasses import dataclass
from typing import Callable


@dataclass(frozen=True)
class Definition:
    handler: Callable
    max_attempts: int = 5
    # This is a database-only execution contract, not delivery confirmation.
    completion_evidence: str = "transaction_committed"


_registry = {}


def register(kind, handler, *, max_attempts=5, completion_evidence="transaction_committed"):
    if not kind or len(kind) > 100 or kind in _registry or not 1 <= max_attempts <= 20:
        raise ValueError("Invalid or duplicate automation definition")
    if not callable(handler) or not isinstance(completion_evidence, str) or not completion_evidence.strip() or len(completion_evidence) > 100:
        raise ValueError("Invalid automation handler contract")
    _registry[kind] = Definition(handler, max_attempts, completion_evidence)


def definition(kind):
    return _registry[kind]
