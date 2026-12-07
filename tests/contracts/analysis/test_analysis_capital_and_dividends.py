"""Contract tests for normalized capital and dividend coverage."""

from __future__ import annotations

from datetime import date, datetime, timezone

import pytest
from pydantic import ValidationError

from analysis_support import *  # noqa: F403
from analysis_support import _money
from backend.contracts.analysis import NormalizedCapital, NormalizedDividendCoverage, Revision


def test_dividend_and_capital_preserve_matching_basis_and_payment_semantics(
    capital: object, dividend: object, financial: object, price: object
) -> None:
    assert getattr(capital, "capitalization_basis") == "matched_ordinary_claim"
    assert getattr(dividend, "installment_id") == "installment-nsi-2025-1"
    assert getattr(dividend, "gross_amount_per_share").amount == "50.000000"
    assert getattr(dividend, "net_total_amount").amount == "45000.000000"
    assert getattr(financial, "opening_equity").amount == "900.000000"
    assert getattr(financial, "original_scale") == "units"
    assert getattr(price, "actual_xof_turnover").amount == "100000.000000"
    assert getattr(price, "validated_available_at") == datetime(2026, 9, 22, 15, 2, tzinfo=timezone.utc)


def test_capital_accepts_exactly_one_verified_ordinary_claim_basis(revision: Revision) -> None:
    base = {
        "company_id": "company-nsi", "effective_date": date(2026, 9, 22), "revision": revision,
    }
    single_class = NormalizedCapital.model_validate(base | {
        "ordinary_shares": 1, "share_basis": "ordinary_outstanding",
        "capitalization_basis": "matched_ordinary_claim",
    })
    assert single_class.ordinary_shares == 1

    aggregate = NormalizedCapital.model_validate(base | {
        "ordinary_shares": None, "share_basis": None,
        "aggregate_ordinary_market_cap": _money("1000000.000001"),
        "capitalization_basis": "verified_aggregate_ordinary_claim",
    })
    assert aggregate.aggregate_ordinary_market_cap is not None
    assert aggregate.aggregate_ordinary_market_cap.amount == "1000000.000001"
    assert aggregate.model_dump(mode="json")["aggregate_ordinary_market_cap"] == {
        "amount": "1000000.000001", "currency": "XOF",
    }
    largest_supported = NormalizedCapital.model_validate(base | {
        "ordinary_shares": None, "share_basis": None,
        "aggregate_ordinary_market_cap": _money("9223372036854.775807"),
        "capitalization_basis": "verified_aggregate_ordinary_claim",
    })
    assert largest_supported.aggregate_ordinary_market_cap is not None
    assert largest_supported.aggregate_ordinary_market_cap.micros == 2**63 - 1
    with pytest.raises(ValidationError):
        NormalizedCapital.model_validate(base | {
            "ordinary_shares": None, "share_basis": None,
            "aggregate_ordinary_market_cap": {"amount": "9223372036854.775808", "currency": "XOF"},
            "capitalization_basis": "verified_aggregate_ordinary_claim",
        })

    invalid = (
        {"ordinary_shares": None, "share_basis": None, "capitalization_basis": "matched_ordinary_claim"},
        {"ordinary_shares": 1, "share_basis": "ordinary_outstanding", "capitalization_basis": "matched_ordinary_claim",
         "aggregate_ordinary_market_cap": _money("100")},
        {"ordinary_shares": None, "share_basis": None, "capitalization_basis": "verified_aggregate_ordinary_claim"},
        {"ordinary_shares": None, "share_basis": None, "capitalization_basis": "verified_aggregate_ordinary_claim",
         "aggregate_ordinary_market_cap": _money("0")},
        {"ordinary_shares": 1, "share_basis": "ordinary_outstanding", "capitalization_basis": "verified_aggregate_ordinary_claim",
         "aggregate_ordinary_market_cap": _money("100")},
        {"ordinary_shares": None, "share_basis": None, "capitalization_basis": "unmatched",
         "aggregate_ordinary_market_cap": _money("100"), "reason_codes": ("claim_unmatched",)},
        {"ordinary_shares": 1, "share_basis": "free_float", "capitalization_basis": "matched_ordinary_claim"},
    )
    for fields in invalid:
        with pytest.raises(ValidationError):
            NormalizedCapital.model_validate(base | fields)

    with pytest.raises(ValidationError):
        NormalizedCapital.model_validate(base | {
            "ordinary_shares": None, "share_basis": None,
            "aggregate_ordinary_market_cap": _money("100"),
            "capitalization_basis": "verified_aggregate_ordinary_claim",
            "revision": Revision(
                revision=2, known_at=revision.known_at,
                provenance=revision.provenance.model_copy(update={"basis": "estimated"}),
            ),
        })

    unavailable = NormalizedCapital.model_validate(base | {
        "ordinary_shares": 1, "share_basis": "free_float", "capitalization_basis": "unmatched",
        "reason_codes": ("ordinary_count_missing",),
    })
    assert unavailable.capitalization_basis == "unmatched"


def test_dividend_coverage_can_confirm_no_payment_without_a_payment_event(revision: Revision) -> None:
    base = {
        "company_id": "company-nsi", "covered_interval_start": date(2025, 1, 1),
        "covered_interval_end": date(2025, 12, 31), "coverage_basis": "fiscal_year",
        "coverage_status": "complete", "revision": revision,
    }
    no_payment = NormalizedDividendCoverage.model_validate(base | {"payment_outcome": "confirmed_no_payment"})
    assert no_payment.payment_outcome == "confirmed_no_payment"
    assert no_payment.revision.provenance.source_id == "brvm-source-1"
    assert no_payment.model_dump(mode="json")["covered_interval_end"] == "2025-12-31"

    with pytest.raises(ValidationError):
        NormalizedDividendCoverage.model_validate(
            base | {"covered_interval_end": date(2024, 12, 31), "payment_outcome": "confirmed_no_payment"}
        )
    with pytest.raises(ValidationError):
        NormalizedDividendCoverage.model_validate(base | {
            "coverage_status": "partial", "reason_codes": ("source_window_partial",),
            "payment_outcome": "confirmed_no_payment",
        })
    with pytest.raises(ValidationError):
        NormalizedDividendCoverage.model_validate(base | {
            "coverage_basis": "unknown", "payment_outcome": "confirmed_no_payment",
        })
    with pytest.raises(ValidationError):
        NormalizedDividendCoverage.model_validate(base | {
            "revision": Revision(
                revision=2, known_at=revision.known_at,
                provenance=revision.provenance.model_copy(update={"basis": "estimated"}),
            ),
            "payment_outcome": "confirmed_no_payment",
        })

    partial = NormalizedDividendCoverage.model_validate(base | {
        "coverage_status": "partial", "reason_codes": ("source_window_partial",),
        "payment_outcome": "unresolved",
    })
    assert partial.payment_outcome == "unresolved"
    with pytest.raises(ValidationError):
        NormalizedDividendCoverage.model_validate(base | {
            "coverage_status": "partial", "payment_outcome": "unresolved",
        })
