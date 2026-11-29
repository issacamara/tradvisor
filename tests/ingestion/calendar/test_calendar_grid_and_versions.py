from __future__ import annotations

from datetime import date, datetime, time, timedelta, timezone

import pytest

from calendar_support import build, calendar, period, schedule, source


@pytest.mark.parametrize(
    ("officialization", "expected_cutoff"),
    [
        (time(15), datetime(2026, 9, 23, 15, 1, tzinfo=timezone.utc)),
        (time(12), datetime(2026, 9, 23, 12, 1, tzinfo=timezone.utc)),
    ],
)
def test_normal_and_exceptional_cutoff_microsecond_boundaries(
    officialization: time, expected_cutoff: datetime
) -> None:
    day = date(2026, 9, 23)
    entry = build(day, schedules=(schedule(day, officialization),)).for_date(day)
    cutoff = expected_cutoff

    assert entry.scheduled_officialization == cutoff - timedelta(minutes=1)
    assert entry.completion_cutoff == cutoff
    assert not calendar.is_session_complete(entry, cutoff - timedelta(microseconds=1))
    assert calendar.is_session_complete(entry, cutoff)
    assert calendar.is_session_complete(entry, cutoff + timedelta(microseconds=1))
    assert calendar.price_available_by_deadline(cutoff - timedelta(microseconds=1), cutoff)
    assert calendar.price_available_by_deadline(cutoff, cutoff)
    assert not calendar.price_available_by_deadline(cutoff + timedelta(microseconds=1), cutoff)


def test_grid_has_no_weekday_or_holiday_eve_inference() -> None:
    monday = date(2026, 9, 21)
    tuesday = monday + timedelta(days=1)
    grid = calendar.build_calendar_version(
        version="v1",
        start_date=monday,
        end_date=tuesday,
        schedules=(schedule(monday),),
        holidays=(),
        coverage=(period(monday, tuesday),),
    )

    assert grid.for_date(monday).status is calendar.SessionStatus.OPEN
    assert grid.for_date(tuesday).status is calendar.SessionStatus.UNKNOWN
    assert grid.for_date(tuesday).verification is calendar.VerificationStatus.UNVERIFIED


def test_mixed_known_and_unknown_entries_index_only_verified_known_states() -> None:
    first = date(2026, 9, 21)
    unknown = first + timedelta(days=1)
    holiday = first + timedelta(days=2)
    provisional = first + timedelta(days=3)
    grid = calendar.build_calendar_version(
        version="mixed-v1",
        start_date=first,
        end_date=provisional,
        schedules=(
            schedule(first),
            schedule(provisional, state=calendar.VerificationStatus.PROVISIONAL),
        ),
        holidays=(calendar.HolidayEvidence(holiday, source("verified-holiday")),),
        coverage=(period(first, provisional),),
    )

    assert [entry.session_id for entry in grid.entries] == [
        day.isoformat() for day in (first, unknown, holiday, provisional)
    ]
    assert [entry.status for entry in grid.entries] == [
        calendar.SessionStatus.OPEN,
        calendar.SessionStatus.UNKNOWN,
        calendar.SessionStatus.CLOSED,
        calendar.SessionStatus.UNKNOWN,
    ]
    assert [entry.session_index for entry in grid.entries] == [0, None, 1, None]


def test_correction_publishes_new_version_without_mutating_retained_version() -> None:
    day = date(2026, 9, 23)
    initial = build(day, schedules=(schedule(day),), version="v1")
    original_entry = initial.for_date(day)
    notice = calendar.CalendarException(
        day,
        True,
        time(12),
        source("corrected-notice"),
        datetime(2026, 9, 23, 11, tzinfo=timezone.utc),
        "calendar-operator",
    )
    corrected = build(
        day,
        schedules=(schedule(day),),
        exceptions=(notice,),
        version="v2",
        parent="v1",
    )

    assert corrected.parent_version == initial.version
    assert corrected.version != initial.version
    assert corrected.for_date(day).session_id == initial.for_date(day).session_id
    assert corrected.for_date(day).session_id == day.isoformat()
    assert corrected.for_date(day).session_index == initial.for_date(day).session_index == 0
    assert corrected.content_sha256 != initial.content_sha256
    assert corrected.for_date(day).completion_cutoff == datetime(
        2026, 9, 23, 12, 1, tzinfo=timezone.utc
    )
    assert initial.for_date(day) == original_entry
    assert initial.for_date(day).completion_cutoff == datetime(
        2026, 9, 23, 15, 1, tzinfo=timezone.utc
    )


def test_holiday_eve_has_no_implicit_early_close() -> None:
    day = date(2026, 12, 24)
    entry = build(day, schedules=(schedule(day),)).for_date(day)
    assert entry.scheduled_officialization == datetime(2026, 12, 24, 15, tzinfo=timezone.utc)
