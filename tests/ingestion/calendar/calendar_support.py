"""Shared calendar module loader and evidence builders for the calendar tests."""

from __future__ import annotations

import importlib.util
import sys
from datetime import date, time
from pathlib import Path


SCRIPT = (
    Path(__file__).resolve().parents[3]
    / "functions"
    / "ingestion"
    / "calendar.py"
)
SPEC = importlib.util.spec_from_file_location("exchange_calendar", SCRIPT)
assert SPEC is not None and SPEC.loader is not None
calendar = importlib.util.module_from_spec(SPEC)
sys.modules[SPEC.name] = calendar
SPEC.loader.exec_module(calendar)


def source(source_id: str = "brvm-schedule") -> object:
    return calendar.SourceReference(
        source_id=source_id,
        source_url=f"https://example.test/{source_id}",
        source_date=date(2026, 1, 1),
        evidence_sha256="a" * 64,
    )


def period(start: date, end: date, state: object = None) -> object:
    return calendar.CoveragePeriod(
        start,
        end,
        state or calendar.VerificationStatus.VERIFIED,
        source("coverage"),
    )


def schedule(day: date, officialization: time = time(15), state: object = None) -> object:
    return calendar.DatedScheduleEvidence(
        day,
        True,
        officialization,
        source(),
        state or calendar.VerificationStatus.VERIFIED,
    )


def build(
    day: date,
    *,
    schedules: tuple = (),
    holidays: tuple = (),
    exceptions: tuple = (),
    cover: bool = True,
    version: str = "v1",
    parent: str | None = None,
) -> object:
    return calendar.build_calendar_version(
        version=version,
        parent_version=parent,
        start_date=day,
        end_date=day,
        schedules=schedules,
        holidays=holidays,
        coverage=(period(day, day),) if cover else (),
        exceptions=exceptions,
    )


def row_source(**updates: object) -> dict[str, object]:
    return {
        "source_id": "official-calendar",
        "source_url": "https://example.test/calendar",
        "source_date": "2026-01-01",
        "evidence_sha256": "a" * 64,
        **updates,
    }
