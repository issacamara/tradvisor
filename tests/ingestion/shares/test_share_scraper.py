from __future__ import annotations

import sys
from datetime import datetime, timezone
from types import ModuleType, SimpleNamespace

import pandas as pd

from share_support import scraper


def test_scraper_preserves_raw_values_collection_time_and_unknown_session(monkeypatch) -> None:
    monkeypatch.setattr(
        scraper,
        "scrape",
        lambda _url, **_: [
            {
                "symbol": "ABC",
                "name": "Example",
                "open": "1 000,25",
                "high": "1 100,50",
                "low": "900,00",
                "volume": "0",
                "close": "1 050,75",
            }
        ],
    )
    monkeypatch.setattr(scraper, "scrape_brvm_session", lambda _url, **_: (None, "unknown"))
    first = scraper.scrape_brvm_shares(
        "fixture://shares", collected_at=datetime(2026, 9, 22, 8, tzinfo=timezone.utc)
    )
    retry = scraper.scrape_brvm_shares(
        "fixture://shares", collected_at=datetime(2026, 9, 22, 8, 1, tzinfo=timezone.utc)
    )

    observation = first.iloc[0]
    assert observation["open"] == "1 000,25"
    assert observation["parsed_open"] == "1000.25"
    assert observation["session_date"] == ""
    assert observation["session_date_status"] == "unknown"
    assert observation["trade_status"] == "unknown"
    assert observation["collected_at"] == "2026-09-22T08:00:00Z"
    assert observation["observation_id"] != retry.iloc[0]["observation_id"]
    assert observation["source_revision_id"] == retry.iloc[0]["source_revision_id"]
    assert observation["source_id"] == "sikafinance-shares"
    assert observation["parser_version"] == "shares-parser-v2"
    assert observation["basis"] == "actual"
    assert observation["price_basis_ref"] == "raw-v1"


def test_scraper_archival_payload_retains_unparseable_raw_value(monkeypatch) -> None:
    monkeypatch.setattr(
        scraper,
        "scrape",
        lambda _url, **_: [
            {
                "symbol": "ABC",
                "name": "Example",
                "open": "1 000,25",
                "high": "not published",
                "low": "900,00",
                "volume": "12",
                "close": "1 050,75",
            }
        ],
    )
    monkeypatch.setattr(scraper, "scrape_brvm_session", lambda _url, **_: (None, "unknown"))
    row = scraper.scrape_brvm_shares(
        "fixture://shares", collected_at=datetime(2026, 9, 22, tzinfo=timezone.utc)
    ).iloc[0]

    assert row["high"] == "not published"
    assert row["numeric_parse_status"] == "invalid"
    assert row["numeric_parse_errors"] == "high"


def test_scraper_preserves_raw_malformed_grouping_as_invalid(monkeypatch) -> None:
    monkeypatch.setattr(
        scraper,
        "scrape",
        lambda _url, **_: [
            {
                "symbol": "ABC",
                "name": "Example",
                "open": "1.23,45",
                "high": "1 100,50",
                "low": "900,00",
                "volume": "12",
                "close": "1 050,75",
            }
        ],
    )
    monkeypatch.setattr(scraper, "scrape_brvm_session", lambda _url, **_: (None, "unknown"))
    row = scraper.scrape_brvm_shares(
        "fixture://shares", collected_at=datetime(2026, 9, 22, tzinfo=timezone.utc)
    ).iloc[0]

    assert row["open"] == "1.23,45"
    assert row["parsed_open"] == ""
    assert row["numeric_parse_status"] == "invalid"
    assert row["numeric_parse_errors"] == "open"


def test_official_closed_weekday_session_is_attached_to_sika_observations(monkeypatch) -> None:
    monkeypatch.setattr(
        scraper,
        "scrape",
        lambda _url, **_: [
            {
                "symbol": "ABC",
                "name": "Example",
                "open": "1 000",
                "high": "1 100",
                "low": "900",
                "volume": "12",
                "close": "1 050",
            }
        ],
    )
    monkeypatch.setattr(
        scraper,
        "scrape_brvm_session",
        lambda _url, **_: (datetime(2026, 10, 2, tzinfo=timezone.utc).date(), "verified"),
    )

    row = scraper.scrape_brvm_shares(
        "fixture://shares", collected_at=datetime(2026, 10, 2, 20, tzinfo=timezone.utc)
    ).iloc[0]

    assert row["session_date"] == "2026-10-02"
    assert row["original_source_date"] == "2026-10-02"
    assert row["session_date_status"] == "verified"


def test_brvm_session_resolver_requires_closed_non_holiday_weekday() -> None:
    closed_weekday = "Vendredi, 2 octobre, 2026 - 15:17\nSeance fermee\n01/01/2026"
    assert scraper.resolve_brvm_session(closed_weekday) == (
        datetime(2026, 10, 2, tzinfo=timezone.utc).date(),
        "verified",
    )

    holiday = "Vendredi, 25 decembre, 2026 - 15:17\nSeance fermee\n25/12/2026"
    assert scraper.resolve_brvm_session(holiday) == (None, "unknown")

    open_weekday = "Vendredi, 2 octobre, 2026 - 10:17\nSeance ouverte\n01/01/2026"
    assert scraper.resolve_brvm_session(open_weekday) == (None, "unknown")


def test_same_day_scrapes_preserve_each_raw_gcs_evidence_object(monkeypatch) -> None:
    stored = {}

    class PreconditionFailed(Exception):
        pass

    class Blob:
        def __init__(self, name):
            self.name = name

        def upload_from_string(self, payload, **kwargs):
            assert kwargs == {"content_type": "text/csv", "if_generation_match": 0}
            if self.name in stored:
                raise PreconditionFailed()
            stored[self.name] = payload

    class Bucket:
        name = "data-123"

        def blob(self, name):
            return Blob(name)

    google = ModuleType("google")
    google_auth = ModuleType("google.auth")
    google_auth.default = lambda: ("credentials", "project")
    google_cloud = ModuleType("google.cloud")
    google_storage = ModuleType("google.cloud.storage")
    google_storage.Client = lambda: SimpleNamespace(bucket=lambda _name: Bucket())
    google_api_core = ModuleType("google.api_core")
    google_exceptions = ModuleType("google.api_core.exceptions")
    google_exceptions.PreconditionFailed = PreconditionFailed
    google.auth = google_auth
    google.cloud = google_cloud
    google_cloud.storage = google_storage
    google.api_core = google_api_core
    google_api_core.exceptions = google_exceptions
    helper = ModuleType("helper")
    helper.get_project_number = lambda _project: "123"
    monkeypatch.setitem(sys.modules, "google", google)
    monkeypatch.setitem(sys.modules, "google.auth", google_auth)
    monkeypatch.setitem(sys.modules, "google.cloud", google_cloud)
    monkeypatch.setitem(sys.modules, "google.cloud.storage", google_storage)
    monkeypatch.setitem(sys.modules, "google.api_core", google_api_core)
    monkeypatch.setitem(sys.modules, "google.api_core.exceptions", google_exceptions)
    monkeypatch.setitem(sys.modules, "helper", helper)
    monkeypatch.setenv("K_SERVICE", "share-scraper")
    monkeypatch.setenv("FUNCTION_TARGET", "entry_point")
    collected_at = datetime(2026, 9, 22, 8, tzinfo=timezone.utc)

    first_result = scraper._save_raw_observations(
        pd.DataFrame([{"symbol": "ABC", "close": "1 050,75"}]), collected_at
    )
    second_result = scraper._save_raw_observations(
        pd.DataFrame([{"symbol": "ABC", "close": "1 051,00"}]), collected_at
    )
    assert first_result != second_result
    assert sorted(stored) == [
        "shares-2026-09-22-1.csv",
        "shares-2026-09-22.csv",
    ]
    assert any("1 050,75" in content for content in stored.values())
    assert any("1 051,00" in content for content in stored.values())
