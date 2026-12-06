"""Shared fixtures for the normalized analytical input contract tests."""

from __future__ import annotations

from datetime import date, datetime, timezone

import pytest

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
from backend.contracts.scalars import NonNegativeMoney, Score, SignedMoney


# Fixtures are star-imported by the test modules so pytest discovers them there.
__all__ = [
    "provenance",
    "revision",
    "company",
    "session",
    "price",
    "financial",
    "capital",
    "dividend",
    "dividend_coverage",
    "rating",
    "assessable_growth",
]


@pytest.fixture
def provenance() -> Provenance:
    return Provenance(
        source_id="brvm-source-1",
        collected_at=datetime(2026, 9, 22, tzinfo=timezone.utc),
        published_at=datetime(2026, 9, 22, tzinfo=timezone.utc),
        original_unit="XOF",
        basis="actual",
    )


@pytest.fixture
def revision(provenance: Provenance) -> Revision:
    return Revision(revision=1, known_at=datetime(2026, 9, 22, tzinfo=timezone.utc), provenance=provenance)


@pytest.fixture
def company(revision: Revision) -> object:
    from backend.contracts.analysis import NormalizedCompany

    return NormalizedCompany(
        company_id="company-nsi", symbol="NSI", name="Nestle CI", financial_category="non_financial", revision=revision
    )


@pytest.fixture
def session(revision: Revision) -> object:
    return NormalizedSession(
        calendar_version="calendar-2026-1",
        session_id="brvm-2026-09-22",
        session_date=date(2026, 9, 22),
        session_index=100,
        exchange_timezone="Africa/Abidjan",
        status="trading",
        official_close_at=datetime(2026, 9, 22, 15, 1, tzinfo=timezone.utc),
        source_evidence=(revision.provenance,),
        revision=revision,
    )


@pytest.fixture
def price(revision: Revision) -> NormalizedPrice:
    return NormalizedPrice(
        symbol="NSI", session_date=date(2026, 9, 22), close=_money("1000"),
        close_basis="raw",
        high=_money("1050"), low=_money("950"), volume=100,
        trade_status="traded", basis="actual", original_source_date=date(2026, 9, 22),
        price_basis_ref="price-basis-1", validated_available_at=datetime(2026, 9, 22, 15, 2, tzinfo=timezone.utc),
        actual_xof_turnover=_money("100000"), liquidity_basis="actual", suspension_status="not_suspended", revision=revision,
    )


@pytest.fixture
def financial(revision: Revision) -> object:
    from backend.contracts.analysis import NormalizedFinancial

    return NormalizedFinancial(
        company_id="company-nsi", fiscal_period_end=date(2025, 12, 31), report_scope="standalone", currency="XOF",
        fiscal_period_start=date(2025, 1, 1), original_scale="units", revenue=_money("1000000"),
        opening_equity=SignedMoney(amount="900", currency="XOF"), publication_status="published", revision=revision,
    )


@pytest.fixture
def capital(revision: Revision) -> object:
    return NormalizedCapital(
        company_id="company-nsi", effective_date=date(2026, 9, 22), ordinary_shares=1000,
        share_basis="ordinary_outstanding", capitalization_basis="matched_ordinary_claim", revision=revision,
    )


@pytest.fixture
def dividend(revision: Revision) -> object:
    return NormalizedDividend(
        dividend_id="dividend-nsi-2025", company_id="company-nsi", payment_date=date(2026, 5, 1),
        installment_id="installment-nsi-2025-1", fiscal_period_end=date(2025, 12, 31), gross_amount_per_share=_money("50"),
        net_amount_per_share=_money("45"), gross_total_amount=_money("50000"), net_total_amount=_money("45000"),
        per_share_semantics="gross", total_semantics="gross", payment_status="paid",
        dividend_type="ordinary", revision=revision,
    )


@pytest.fixture
def dividend_coverage(revision: Revision) -> NormalizedDividendCoverage:
    return NormalizedDividendCoverage(
        company_id="company-nsi", covered_interval_start=date(2025, 1, 1),
        covered_interval_end=date(2025, 12, 31), coverage_basis="fiscal_year",
        coverage_status="complete", payment_outcome="payments_recorded", revision=revision,
    )


@pytest.fixture
def rating(revision: Revision) -> object:
    from backend.contracts.analysis import NormalizedRating

    return NormalizedRating(
        rating_id="rating-nsi-2026", company_id="company-nsi", agency="Agency", scale="local", subject="issuer",
        label="A", effective_date=date(2026, 1, 1), collected_at=datetime(2026, 9, 22, tzinfo=timezone.utc), revision=revision,
    )


@pytest.fixture
def assessable_growth() -> AnalyticalMetric[Score]:
    return AnalyticalMetric[Score](
        status="assessable", value=75.0, unit="points", evidence_refs=("growth-evidence-1",),
        effective_date=date(2026, 9, 22), basis="actual",
    )


def _money(amount: str) -> NonNegativeMoney:
    return NonNegativeMoney(amount=amount, currency="XOF")
