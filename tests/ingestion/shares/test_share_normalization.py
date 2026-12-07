from __future__ import annotations

from datetime import datetime

import pandas as pd
import pytest

from share_support import _row, loader


def test_missing_or_runtime_only_dates_never_reach_normalized_load() -> None:
    rows = pd.DataFrame(
        [
            _row(session_date="", session_date_status="unknown"),
            _row(session_date="2026-09-22", session_date_status="unknown"),
            _row(session_date="not-a-date", session_date_status="verified"),
        ]
    )

    normalized, evidence = loader.prepare_normalized_rows(rows)

    assert normalized.empty
    assert evidence["missing_session_evidence"] == 3


def test_zero_volume_unknown_status_is_withheld_even_with_verified_date() -> None:
    normalized, evidence = loader.prepare_normalized_rows(
        pd.DataFrame([_row(volume="0", trade_status="unknown")])
    )

    assert normalized.empty
    assert evidence["unknown_trade_status"] == 1


def test_unique_verified_traded_observation_normalizes_exactly() -> None:
    normalized, evidence = loader.prepare_normalized_rows(pd.DataFrame([_row()]))

    assert evidence["loadable"] == 1
    assert normalized.loc[0, "session_date"].isoformat() == "2026-09-21"
    assert str(normalized.loc[0, "high"]) == "1100.50"
    assert normalized.loc[0, "volume"] == 12
    assert normalized.loc[0, "source_observation_id"] == "observation-1"
    assert tuple(normalized.columns) == loader.NORMALIZED_COLUMNS


def test_verified_rows_project_to_the_canonical_lowercase_market_schema() -> None:
    raw = pd.DataFrame([_row(name="Example issuer")])
    normalized, _ = loader.prepare_normalized_rows(raw)

    market_rows = loader.project_market_rows(raw, normalized)

    assert loader.MARKET_TABLE == "shares"
    assert loader.MARKET_KEYS == ("symbol", "date")
    assert tuple(market_rows.columns) == loader.MARKET_COLUMNS
    assert market_rows.to_dict("records") == [
        {
            "symbol": "ABC",
            "name": "Example issuer",
            "open": 1000.25,
            "high": 1100.5,
            "low": 900.0,
            "close": 1050.75,
            "volume": 12.0,
            "date": datetime(2026, 9, 21).date(),
        }
    ]


@pytest.mark.parametrize(
    "field",
    ["source_id", "source_revision_id", "known_at", "basis", "price_basis_ref"],
)
def test_missing_contract_evidence_withholds_normalized_row(field: str) -> None:
    normalized, evidence = loader.prepare_normalized_rows(
        pd.DataFrame([_row(**{field: ""}, original_source_date="")])
    )

    assert normalized.empty
    assert evidence["missing_contract_evidence"] == 1


def test_exact_retry_is_collapsed_and_changed_correction_projects_one_canonical_row() -> None:
    rows = pd.DataFrame(
        [
            _row(observation_id="revision-a", source_revision_id="source-a"),
            _row(observation_id="revision-a", source_revision_id="source-a"),
            _row(close="1 051,00", observation_id="revision-b", source_revision_id="source-b"),
        ]
    )

    normalized, evidence = loader.prepare_normalized_rows(rows)

    assert evidence["loadable"] == 2
    assert evidence["exact_retry_duplicates"] == 1
    assert evidence["duplicate_or_revision_unknown"] == 0
    assert normalized[["symbol", "session_date"]].drop_duplicates().shape[0] == 1
    assert set(normalized["source_revision_id"]) == {"source-a", "source-b"}
    assert {str(value) for value in normalized["close"]} == {"1050.75", "1051.00"}
    canonical = loader.project_market_rows(rows, normalized)
    assert canonical.to_dict("records") == [
        {
            "symbol": "ABC",
            "name": "",
            "open": 1000.25,
            "high": 1100.5,
            "low": 900.0,
            "close": 1051.0,
            "volume": 12.0,
            "date": datetime(2026, 9, 21).date(),
        }
    ]


def test_untraceable_revision_is_withheld_without_inventing_evidence() -> None:
    normalized, evidence = loader.prepare_normalized_rows(
        pd.DataFrame([_row(observation_id="", source_revision_id="")])
    )

    assert normalized.empty
    assert evidence["duplicate_or_revision_unknown"] == 1


def test_invalid_numeric_values_are_withheld_from_normalized_load() -> None:
    normalized, evidence = loader.prepare_normalized_rows(
        pd.DataFrame([_row(high="unavailable", numeric_parse_status="invalid")])
    )

    assert normalized.empty
    assert evidence["invalid_numeric_observation"] == 1


def test_invalid_traded_volume_is_withheld_instead_of_aborting_file() -> None:
    normalized, evidence = loader.prepare_normalized_rows(
        pd.DataFrame([_row(volume="not published", numeric_parse_status="invalid")])
    )

    assert normalized.empty
    assert evidence["invalid_numeric_observation"] == 1


def test_unsupported_price_precision_is_not_rounded_into_contract() -> None:
    normalized, evidence = loader.prepare_normalized_rows(
        pd.DataFrame([_row(close="1 050,1234567")])
    )

    assert normalized.empty
    assert evidence["invalid_numeric_observation"] == 1


@pytest.mark.parametrize(
    "updates",
    [
        {"close": "0"},
        {"open": "0"},
        {"high": "0"},
        {"low": "0"},
        {"close": "1 200,00"},
        {"high": "850,00"},
        {"low": "1 200,00"},
        {"open": "1 200,00"},
        {"high": "", "low": "900,00"},
        {"high": "1 100,50", "low": "", "open": ""},
    ],
)
def test_nonpositive_or_impossible_ohlc_is_withheld(updates) -> None:
    normalized, evidence = loader.prepare_normalized_rows(pd.DataFrame([_row(**updates)]))

    assert normalized.empty
    assert evidence["invalid_numeric_observation"] == 1


def test_close_only_observation_keeps_permitted_missing_candle_fields() -> None:
    normalized, evidence = loader.prepare_normalized_rows(
        pd.DataFrame([_row(open="", high="", low="")])
    )

    assert evidence["loadable"] == 1
    assert pd.isna(normalized.loc[0, "high"])
    assert pd.isna(normalized.loc[0, "low"])


def test_load_requires_explicit_session_and_source_columns() -> None:
    normalized, evidence = loader.prepare_normalized_rows(pd.DataFrame([{"symbol": "ABC"}]))

    assert normalized.empty
    assert evidence["missing_session_evidence"] == 1
