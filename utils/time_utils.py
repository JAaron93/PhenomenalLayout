"""Centralized UTC timestamp utilities.

Provides the single source of truth for the ``datetime.now(UTC).isoformat()``
idiom repeated across the models, database, services, and API layers. Routing
all persisted timestamps through one zero-argument callable keeps the wire
format consistent and lets ``field(default_factory=...)`` declarations drop
their inline lambdas.

Traceability: DRY helper consolidation (dry-helper-function-refactorer)
"""

from __future__ import annotations

from datetime import UTC, datetime

__all__ = ["utc_now_iso"]


def utc_now_iso() -> str:
    """Return the current UTC time as an ISO-8601 string with an explicit offset.

    Equivalent to ``datetime.now(UTC).isoformat()``, e.g.
    ``"2026-12-11T04:01:29+00:00"``. The result is timezone-aware, which is the
    invariant required for newly persisted rows (AGENTS.md §6.11); legacy naive
    rows must still be normalized by ``_ensure_utc_aware`` before arithmetic.
    """
    return datetime.now(UTC).isoformat()
