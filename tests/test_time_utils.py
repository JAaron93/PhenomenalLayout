"""Unit tests for the centralized UTC timestamp helper (`utils.time_utils`).

TDD contract (dry-helper-function-refactorer):
- `utc_now_iso()` is the single source of truth for the
  `datetime.now(UTC).isoformat()` idiom repeated across services, models,
  database and API layers.
- It returns an ISO-8601 string carrying an explicit UTC offset (aware).
- It delegates to `datetime.now(UTC)` so callers/tests can patch the helper's
  own module-level `datetime` without leaking mocks into consumers.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from unittest.mock import MagicMock, patch


class TestUtcNowIso:
    """Test suite for utils/time_utils.py."""

    def test_returns_aware_iso8601_string(self) -> None:
        from utils.time_utils import utc_now_iso

        result = utc_now_iso()

        assert isinstance(result, str)
        parsed = datetime.fromisoformat(result)
        assert parsed.tzinfo is not None
        assert parsed.utcoffset() == timedelta(0)

    def test_timestamp_is_close_to_now(self) -> None:
        from utils.time_utils import utc_now_iso

        before = datetime.now(UTC)
        result = utc_now_iso()
        after = datetime.now(UTC)

        parsed = datetime.fromisoformat(result)
        assert before <= parsed <= after

    def test_delegates_to_datetime_now_utc(self) -> None:
        """Pins the delegation target so mocked call sites stay predictable."""
        from utils.time_utils import utc_now_iso

        sentinel = "2026-12-11T04:01:29+00:00"
        mock_datetime = MagicMock()
        mock_datetime.now.return_value.isoformat.return_value = sentinel

        with patch("utils.time_utils.datetime", mock_datetime):
            result = utc_now_iso()

        assert result == sentinel
        mock_datetime.now.assert_called_once_with(UTC)
        mock_datetime.now.return_value.isoformat.assert_called_once_with()

    def test_usable_as_dataclass_default_factory(self) -> None:
        """The helper is a zero-arg callable, so it replaces lambda wrappers."""
        from dataclasses import dataclass, field

        from utils.time_utils import utc_now_iso

        @dataclass
        class _Record:
            created_at: str = field(default_factory=utc_now_iso)

        first = _Record()
        second = _Record()

        assert datetime.fromisoformat(first.created_at).tzinfo is not None
        assert datetime.fromisoformat(second.created_at).tzinfo is not None
