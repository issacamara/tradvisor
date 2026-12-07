"""Contract tests for normalized analytical entities, provenance and sessions."""

from __future__ import annotations

from datetime import date, datetime, timezone

import pytest
from pydantic import ValidationError

from analysis_support import *  # noqa: F403
from analysis_support import _money
from backend.contracts.analysis import (
    AnalyticalMetric,
    NormalizedCapital,
    NormalizedDividend,
    NormalizedDividendCoverage,
    NormalizedPrice,
    NormalizedSession,
    Provenance,
    Revision,
)
from backend.contracts.scalars import Score, SignedMoney


def test_financial_records_preserve_observed_losses_and_nonpositive_equity(revision: Revision) -> None:
    from backend.contracts.analysis import NormalizedFinancial

    financial = NormalizedFinancial(
        company_id="company-nsi", fiscal_period_end=date(2025, 12, 31), report_scope="standalone", currency="XOF",
        fiscal_period_start=date(2025, 1, 1), original_scale="units",
        ordinary_owner_earnings=SignedMoney(amount="-100", currency="XOF"),
        equity=SignedMoney(amount="-50", currency="XOF"), publication_status="published", revision=revision,
    )
    assert financial.ordinary_owner_earnings is not None
    assert financial.ordinary_owner_earnings.amount == "-100.000000"


def test_every_normalized_entity_fixture_is_constructed(
    company: object,
    session: object,
    price: object,
    financial: object,
    capital: object,
    dividend: object,
    dividend_coverage: NormalizedDividendCoverage,
    rating: object,
) -> None:
    assert all((company, session, price, financial, capital, dividend, dividend_coverage, rating))


def test_provenance_requires_utc_and_records_actual_estimated_and_modeled_basis() -> None:
    for basis in ("actual", "estimated", "modeled"):
        assert Provenance(
            source_id="source-1",
            collected_at=datetime(2026, 9, 22, tzinfo=timezone.utc),
            basis=basis,
        ).basis == basis

    with pytest.raises(ValidationError):
        Provenance(source_id="source-1", collected_at=datetime(2026, 9, 22), basis="actual")


def test_null_status_reason_combinations_are_explicit() -> None:
    unavailable = AnalyticalMetric[Score](
        status="missing_inputs",
        value=None,
        unit="points",
        reason_codes=("financial_inputs_missing",),
    )
    assert unavailable.value is None

    with pytest.raises(ValidationError):
        AnalyticalMetric[Score](status="missing_inputs", value=None, unit="points")
    with pytest.raises(ValidationError):
        AnalyticalMetric[Score](
            status="assessable", value=None, unit="points"
        )
    with pytest.raises(ValidationError):
        AnalyticalMetric[Score](
            status="warming_up", value=50.0, unit="points", reason_codes=("history_incomplete",)
        )


def test_normalized_entities_retain_revision_and_require_known_non_trade_evidence(
    revision: Revision,
) -> None:
    assert getattr(revision, "revision") == 1
    with pytest.raises(ValidationError):
        NormalizedSession(
            calendar_version="calendar-1", session_id="session-1", session_date=date(2026, 9, 22),
            session_index=1, exchange_timezone="Africa/Abidjan", status="holiday", official_close_at=None,
            source_evidence=(revision.provenance,), revision=revision,
        )
    with pytest.raises(ValidationError):
        NormalizedPrice(
            symbol="NSI", session_date=date(2026, 9, 22), close=None, trade_status="unknown", basis="actual",
            original_source_date=date(2026, 9, 22), price_basis_ref="basis-1", validated_available_at=None,
            suspension_status="not_suspended", revision=revision,
        )
    with pytest.raises(ValidationError):
        NormalizedCapital(
            company_id="company-nsi", effective_date=date(2026, 9, 22), ordinary_shares=100,
            share_basis="free_float", capitalization_basis="unmatched", revision=revision,
        )
    with pytest.raises(ValidationError):
        NormalizedDividend(
            dividend_id="dividend-1", company_id="company-nsi", installment_id="installment-1", payment_date=None,
            gross_amount_per_share=None, per_share_semantics="gross", total_semantics="unknown", payment_status="paid",
            dividend_type="ordinary", revision=revision,
        )


def test_session_calendar_identity_and_price_execution_provenance_boundaries(
    revision: Revision,
) -> None:
    first = NormalizedSession(
        calendar_version="calendar-1", session_id="session-1", session_date=date(2026, 9, 21), session_index=99,
        exchange_timezone="Africa/Abidjan", status="trading", official_close_at=datetime(2026, 9, 21, 15, 1, tzinfo=timezone.utc),
        source_evidence=(revision.provenance,), revision=revision,
    )
    second = NormalizedSession(
        calendar_version="calendar-1", session_id="session-2", session_date=date(2026, 9, 22), session_index=100,
        exchange_timezone="Africa/Abidjan", status="trading", official_close_at=datetime(2026, 9, 22, 15, 1, tzinfo=timezone.utc),
        source_evidence=(revision.provenance,), revision=revision,
    )
    assert first.session_index < second.session_index

    with pytest.raises(ValidationError):
        NormalizedSession(
            calendar_version="calendar-1", session_id="session-3", session_date=date(2026, 9, 23), session_index=101,
            exchange_timezone="Africa/Abidjan", status="trading", official_close_at=None,
            source_evidence=(revision.provenance,), revision=revision,
        )
    with pytest.raises(ValidationError):
        NormalizedPrice(
            symbol="NSI", session_date=date(2026, 9, 22), close=_money("1000"), trade_status="traded", basis="actual",
            original_source_date=date(2026, 9, 22), price_basis_ref="basis-1", validated_available_at=None,
            suspension_status="not_suspended", revision=revision,
        )
    with pytest.raises(ValidationError):
        NormalizedPrice(
            symbol="NSI", session_date=date(2026, 9, 22), close=_money("1000"), trade_status="traded", basis="actual",
            original_source_date=date(2026, 9, 22), price_basis_ref="basis-1",
            validated_available_at=datetime(2026, 9, 22, 15, 2, tzinfo=timezone.utc), actual_xof_turnover=_money("1"),
            liquidity_basis="estimated", suspension_status="not_suspended", revision=revision,
        )


def test_session_index_is_nullable_only_for_unknown_status(revision: Revision) -> None:
    base = {
        "calendar_version": "calendar-1",
        "session_id": "2026-09-22",
        "session_date": date(2026, 9, 22),
        "exchange_timezone": "Africa/Abidjan",
        "source_evidence": (revision.provenance,),
        "revision": revision,
    }
    unknown = NormalizedSession.model_validate(
        base
        | {
            "session_index": None,
            "status": "unknown",
            "official_close_at": None,
            "reason_codes": ("calendar_unavailable",),
        }
    )
    assert unknown.session_index is None

    for status in ("trading", "holiday", "suspended"):
        known = NormalizedSession.model_validate(
            base
            | {
                "session_index": 0,
                "status": status,
                "official_close_at": (
                    datetime(2026, 9, 22, 15, 1, tzinfo=timezone.utc)
                    if status == "trading"
                    else None
                ),
                "reason_codes": () if status == "trading" else (f"{status}_session",),
            }
        )
        assert known.session_index == 0

    invalid_pairs = (
        ("unknown", 0, None, ("calendar_unavailable",)),
        ("trading", None, datetime(2026, 9, 22, 15, 1, tzinfo=timezone.utc), ()),
        ("holiday", None, None, ("holiday_session",)),
        ("suspended", None, None, ("suspended_session",)),
    )
    for status, session_index, official_close_at, reason_codes in invalid_pairs:
        with pytest.raises(ValidationError, match="unknown session status requires no index"):
            NormalizedSession.model_validate(
                base
                | {
                    "session_index": session_index,
                    "status": status,
                    "official_close_at": official_close_at,
                    "reason_codes": reason_codes,
                }
            )

    with pytest.raises(ValidationError):
        NormalizedSession.model_validate(
            base
            | {
                "session_index": -1,
                "status": "holiday",
                "official_close_at": None,
                "reason_codes": ("holiday_session",),
            }
        )
