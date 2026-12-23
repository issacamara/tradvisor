from datetime import datetime, timedelta, timezone
import io
import json
import logging

import pytest

from backend.observability import OPERATIONAL_EVENT, configure_json_stdout, is_stale


NOW = datetime(2026, 9, 26, 12, 0, tzinfo=timezone.utc)


@pytest.fixture
def stdout_logger() -> tuple[logging.Logger, io.StringIO]:
    logger = logging.Logger("test-operational-stdout")
    stream = io.StringIO()
    configure_json_stdout(logger, stream=stream)
    return logger, stream


def test_missing_and_overdue_backup_evidence_is_stale() -> None:
    assert is_stale(None, now=NOW, max_age=timedelta(hours=24))
    assert is_stale(NOW - timedelta(hours=25), now=NOW, max_age=timedelta(hours=24))
    assert not is_stale(NOW - timedelta(hours=1), now=NOW, max_age=timedelta(hours=24))


def test_configured_stdout_is_one_sanitized_json_event(
    stdout_logger: tuple[logging.Logger, io.StringIO],
) -> None:
    logger, stream = stdout_logger
    handler = logger.handlers[0]
    configure_json_stdout(logger, stream=stream)
    assert logger.handlers == [handler]
    assert not logger.propagate
    logger.info(OPERATIONAL_EVENT, extra={"tradvisor": {
        "event": "publication",
        "outcome": "success",
        "duration_ms": 12,
        "occurred_at": NOW,
        "rows": 3,
        "run_id": "run-42",
    }})

    assert json.loads(stream.getvalue()) == {
        "duration_ms": 12,
        "event": "publication",
        "occurred_at": "2026-09-26T12:00:00+00:00",
        "outcome": "success",
        "rows": 3,
        "run_id": "run-42",
    }


@pytest.mark.parametrize("attributes", [
    *[{key: "redacted"} for key in ("authorization", "token", "password", "secret", "email", "uid")],
    {"correlation_id": "Bearer secret-token"},
    {"correlation_id": "operator@example.com"},
    {"correlation_id": "user-identifier-42"},
    {"error_class": '{"provider_body":"untrusted"}'},
    {"request_body": "untrusted"},
    {"event": "x" * 65},
    {"outcome": "bad outcome"},
    {"rows": 1_000_000_001},
    {"rows": True},
    {"release_id": "x" * 129},
    {"unexpected": 1},
    {"source": "payload-body"},
    {"sources": "shares,ratings"},
    {"control_outcome": "free text identifier"},
    {"duration_ms": -1},
    {"occurred_at": datetime(2026, 9, 26, 12, 0)},
])
def test_unsafe_operational_fields_are_dropped(
    stdout_logger: tuple[logging.Logger, io.StringIO], attributes: dict[str, object],
) -> None:
    logger, stream = stdout_logger
    fields = {"event": "worker", "outcome": "failed", **attributes}
    logger.info(OPERATIONAL_EVENT, extra={"tradvisor": fields})

    payload = json.loads(stream.getvalue())
    assert payload == {
        "event": "logging.unstructured",
        "outcome": "dropped",
        "occurred_at": payload["occurred_at"],
        "duration_ms": 0,
    }


def test_configured_stdout_drops_unstructured_log_content(
    stdout_logger: tuple[logging.Logger, io.StringIO],
) -> None:
    logger, stream = stdout_logger
    try:
        raise ValueError("sentinel exception text")
    except ValueError:
        logger.exception("private response %s", "operator@example.com", stack_info=True)
        logger.exception(OPERATIONAL_EVENT, stack_info=True, extra={"tradvisor": {
            "event": "worker", "outcome": "failed", "error_class": "ValueError",
        }})

    output = stream.getvalue()
    dropped, structured = map(json.loads, output.splitlines())
    assert dropped["event"] == "logging.unstructured"
    assert dropped["outcome"] == "dropped"
    assert structured["error_class"] == "ValueError"
    assert "operator@example.com" not in output
    assert "sentinel exception text" not in output
    assert "Traceback" not in output
    assert "Stack" not in output
