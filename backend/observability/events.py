"""Minimal operational events with an explicit no-secrets boundary."""

from __future__ import annotations

from datetime import datetime, timezone
import json
import logging
import re
import sys
from typing import Mapping, TextIO


_MAX_EVENT_NAME_LENGTH = 64
_MAX_TEXT_VALUE_LENGTH = 128
_MAX_COUNT = 1_000_000_000
_MAX_DURATION_MS = 86_400_000
_EVENT_NAME = re.compile(r"[a-z][a-z0-9_.-]*\Z")
_SAFE_IDENTIFIER = re.compile(r"[A-Za-z0-9_.:-]+\Z")
_SAFE_ERROR_CLASS = re.compile(r"[A-Za-z][A-Za-z0-9_.]*\Z")
_SENSITIVE_VALUE = re.compile(r"authorization|bearer|token|password|secret|api[_-]?key|email|uid|identifier|body", re.IGNORECASE)
_COUNT_ATTRIBUTES = frozenset({"count", "rows", "records", "attempt", "retry_count"})
_CORRELATION_ATTRIBUTES = frozenset({"batch_id", "correlation_id", "release_id", "run_id"})
_ALLOWED_ATTRIBUTES = _COUNT_ATTRIBUTES | _CORRELATION_ATTRIBUTES | frozenset({"error_class"})
_PUBLICATION_ATTRIBUTES = frozenset({"source", "sources", "control_outcome"})
_ALLOWED_ATTRIBUTES |= _PUBLICATION_ATTRIBUTES
_PUBLICATION_SOURCE = re.compile(r"(?:shares|financials|ratings)\Z")
_PUBLICATION_SOURCES = re.compile(r"(?:financials,shares|financials|shares)\Z")
_PUBLICATION_OUTCOME = re.compile(
    r"(?:eligible_completion|ignored_completion|import_failed_no_request|coalescing|"
    r"unchanged_input_no_op|invocation_started|published|analytical_failed|"
    r"retry_exhausted|missing_dispatch_outcome|duplicate_not_collapsed)\Z"
)


OPERATIONAL_LOGGER = "tradvisor.operational"
OPERATIONAL_EVENT = "tradvisor_operational_event"

_TEXT_ATTRIBUTES = {
    **dict.fromkeys(_CORRELATION_ATTRIBUTES, _SAFE_IDENTIFIER),
    "error_class": _SAFE_ERROR_CLASS,
    "source": _PUBLICATION_SOURCE,
    "sources": _PUBLICATION_SOURCES,
    "control_outcome": _PUBLICATION_OUTCOME,
}


def _bounded_int(value: object, maximum: int) -> bool:
    return isinstance(value, int) and not isinstance(value, bool) and 0 <= value <= maximum


def _safe_text(value: object, pattern: re.Pattern[str], limit: int) -> bool:
    return (
        isinstance(value, str)
        and len(value) <= limit
        and pattern.fullmatch(value) is not None
        and _SENSITIVE_VALUE.search(value) is None
    )


def _event_fields(
    extra: Mapping[str, object], recorded_at: datetime,
) -> dict[str, object] | None:
    attributes = dict(extra)
    name = attributes.pop("event", None)
    outcome = attributes.pop("outcome", None)
    occurred_at = attributes.pop("occurred_at", recorded_at)
    duration_ms = attributes.pop("duration_ms", 0)
    if (
        not _safe_text(name, _EVENT_NAME, _MAX_EVENT_NAME_LENGTH)
        or not _safe_text(outcome, _EVENT_NAME, _MAX_EVENT_NAME_LENGTH)
        or not isinstance(occurred_at, datetime)
        or occurred_at.utcoffset() != timezone.utc.utcoffset(occurred_at)
        or not _bounded_int(duration_ms, _MAX_DURATION_MS)
        or attributes.keys() - _ALLOWED_ATTRIBUTES
    ):
        return None

    for key, value in attributes.items():
        if key in _COUNT_ATTRIBUTES:
            if not _bounded_int(value, _MAX_COUNT):
                return None
        elif not _safe_text(value, _TEXT_ATTRIBUTES[key], _MAX_TEXT_VALUE_LENGTH):
            return None

    return {
        "event": name,
        "outcome": outcome,
        "occurred_at": occurred_at.astimezone(timezone.utc).isoformat(),
        "duration_ms": duration_ms,
        **attributes,
    }


def _sanitize_stdout(record: logging.LogRecord) -> bool:
    recorded_at = datetime.fromtimestamp(record.created, timezone.utc)
    extra = getattr(record, "tradvisor", None)
    fields = (
        _event_fields(extra, recorded_at)
        if record.msg == OPERATIONAL_EVENT and not record.args and isinstance(extra, dict)
        else None
    )
    if fields is None:
        fields = {
            "event": "logging.unstructured",
            "outcome": "dropped",
            "occurred_at": recorded_at.isoformat(),
            "duration_ms": 0,
        }

    # The standard formatter appends exception and stack details if present.
    record.msg = json.dumps(fields, separators=(",", ":"), sort_keys=True, allow_nan=False)
    record.args = ()
    record.exc_info = None
    record.exc_text = None
    record.stack_info = None
    return True


def configure_json_stdout(
    logger: logging.Logger | None = None, *, stream: TextIO | None = None,
) -> None:
    """Set up the isolated operational stdout handler at process startup."""
    if logger is None:
        logger = logging.getLogger(OPERATIONAL_LOGGER)
    stdout = stream if stream is not None else sys.stdout
    if any(
        _sanitize_stdout in handler.filters and getattr(handler, "stream", None) is stdout
        for handler in logger.handlers
    ):
        return

    handler = logging.StreamHandler(stdout)
    handler.addFilter(_sanitize_stdout)
    logger.handlers.clear()
    logger.addHandler(handler)
    logger.setLevel(logging.INFO)
    logger.propagate = False
