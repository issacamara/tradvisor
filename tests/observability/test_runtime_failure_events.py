from __future__ import annotations

import asyncio
import importlib.util
import io
import json
import logging
import runpy
from pathlib import Path

from fastapi.testclient import TestClient
import pytest

import backend.jobs.daily as daily
from backend.app import create_app
from backend.auth.identity import current_admission_check
from backend.commands import admission, recovery
from backend.jobs import runtime
from backend.observability import configure_json_stdout


def test_daily_failure_event_contains_only_error_class(monkeypatch: pytest.MonkeyPatch) -> None:
    stream = io.StringIO()
    logger = logging.Logger("test-daily-events")
    configure_json_stdout(logger, stream=stream)
    monkeypatch.setattr(daily, "LOGGER", logger)

    class Factory:
        def build(self, *, run_id: str):
            raise RuntimeError("Bearer sentinel-token")

    with pytest.raises(RuntimeError, match="daily batch build failed"):
        daily.run_daily(run_id="run-1", factory=Factory(), publisher=object())

    output = stream.getvalue()
    payload = json.loads(output)
    assert payload["event"] == "daily.build"
    assert payload["outcome"] == "failed"
    assert payload["error_class"] == "RuntimeError"
    assert "sentinel-token" not in output



def test_api_and_auth_failure_events_use_one_startup_handler(capsys: pytest.CaptureFixture[str]) -> None:
    class UnavailableAdmissions:
        async def is_admitted(self, uid: str, email: str) -> bool:
            raise RuntimeError("fixture private admission text")

    create_app()
    app = create_app()

    @app.get("/_fixture_failure")
    def fail_request() -> None:
        raise RuntimeError("fixture private request text")

    client = TestClient(app, raise_server_exceptions=False)
    assert client.get("/_fixture_failure").status_code == 500
    assert not asyncio.run(current_admission_check("fixture-user", "fixture@example.com", UnavailableAdmissions()))
    output = capsys.readouterr().out
    api, auth = map(json.loads, output.splitlines())
    assert (api["event"], api["outcome"], api["error_class"]) == ("api.request", "failed", "RuntimeError")
    assert (auth["event"], auth["outcome"], auth["error_class"]) == (
        "auth.admission_check", "failed", "RuntimeError",
    )
    assert "fixture private" not in output
    assert "fixture@example.com" not in output


def test_admin_failure_events_use_the_stdout_logger(capsys: pytest.CaptureFixture[str]) -> None:
    args = [
        "--operation-id", "op-1", "--operator", "operator-1", "--sequence", "0",
        "--generation", "gen-1", "--created-at", "2026-09-26T12:00:00Z",
    ]
    assert admission.main([*args, "--subject", "user-1", "--email", "fixture@example.com", "--action", "grant"]) == 1
    assert recovery.main(args) == 1
    output = capsys.readouterr().out
    events = [json.loads(line) for line in output.splitlines()]
    assert [(event["event"], event["outcome"], event["error_class"]) for event in events] == [
        ("command.admission", "failed", "ValueError"),
        ("command.recovery", "failed", "ValueError"),
    ]
    assert "fixture@example.com" not in output


def test_daily_job_entrypoint_configures_stdout(
    capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch,
) -> None:
    def fail_job() -> None:
        raise RuntimeError("fixture private job text")

    monkeypatch.setattr(runtime, "run_from_environment", fail_job)
    with pytest.raises(RuntimeError, match="fixture private job text"):
        runpy.run_module("backend.commands.daily_publication", run_name="__main__")

    output = capsys.readouterr().out
    event = json.loads(output)
    assert (event["event"], event["outcome"], event["error_class"]) == (
        "command.daily_publication", "failed", "RuntimeError",
    )
    assert "fixture private" not in output


def test_packaged_entrypoint_formatter_redacts_exception_text(capsys: pytest.CaptureFixture[str]) -> None:
    path = Path(__file__).parents[2] / "functions" / "ingestion" / "ingestion_observability.py"
    spec = importlib.util.spec_from_file_location("packaged_ingestion_observability", path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)

    @module.observed_entrypoint("ingestion.test")
    def failing_entrypoint():
        raise ValueError("provider body Bearer sentinel-token")

    with pytest.raises(ValueError):
        failing_entrypoint()

    output = capsys.readouterr().out
    payload = json.loads(output)
    assert payload["event"] == "ingestion.test"
    assert payload["error_class"] == "ValueError"
    assert "sentinel-token" not in output


def test_generic_formatter_remains_available_without_fi1_event_builders(
    capsys: pytest.CaptureFixture[str],
) -> None:
    path = Path(__file__).parents[2] / "functions" / "ingestion" / "ingestion_observability.py"
    spec = importlib.util.spec_from_file_location("generic_ingestion_observability", path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)

    module.emit_event("ingestion.other", "succeeded", count=2)

    payload = json.loads(capsys.readouterr().out)
    assert payload["event"] == "ingestion.other"
    assert payload["count"] == 2
    assert not hasattr(module, "emit_fi1_symbol_outcome")
    assert not hasattr(module, "emit_fi1_commit_counts")
    assert not hasattr(module, "emit_fi1_stage_failure")
