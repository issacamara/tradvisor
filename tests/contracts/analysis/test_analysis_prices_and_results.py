"""Contract tests for normalized price states and immutable long-term publications."""

from __future__ import annotations

from datetime import date, datetime, timezone

import pytest
from pydantic import ValidationError

from backend.contracts.analysis import (
    AnalyticalBatch,
    AnalyticalMetric,
    LongTermObjectiveState,
    LongTermResult,
    NormalizedPrice,
    Revision,
)
from backend.contracts.scalars import Score

from analysis_support import *  # noqa: F403


def test_suspension_and_unknown_price_states_require_source_evidence(revision: Revision) -> None:
    with pytest.raises(ValidationError):
        NormalizedPrice(
            symbol="NSI", session_date=date(2026, 9, 22), close=None, trade_status="unknown", basis="actual",
            original_source_date=date(2026, 9, 22), price_basis_ref="basis-1", validated_available_at=None,
            suspension_status="suspended", reason_codes=("suspension_reported",), revision=revision,
        )
    suspended = NormalizedPrice(
        symbol="NSI", session_date=date(2026, 9, 22), close=None, trade_status="unknown", basis="actual",
        original_source_date=date(2026, 9, 22), price_basis_ref="basis-1", validated_available_at=None,
        suspension_status="suspended", suspension_evidence=(revision.provenance,), reason_codes=("suspension_reported",),
        revision=revision,
    )
    assert suspended.suspension_evidence[0].source_id == "brvm-source-1"


def test_normalized_price_close_basis_is_explicit_and_backward_unknown(price: NormalizedPrice) -> None:
    assert price.close_basis == "raw"
    fields = {
        name: getattr(price, name)
        for name in NormalizedPrice.model_fields
        if name != "close_basis"
    }
    for close_basis in ("raw", "adjusted", "unknown"):
        normalized = NormalizedPrice.model_validate(fields | {"close_basis": close_basis})
        assert normalized.close_basis == close_basis
        assert "close_basis" not in normalized.model_dump()

    assert NormalizedPrice.model_validate(fields).close_basis == "unknown"
    with pytest.raises(ValidationError):
        NormalizedPrice.model_validate(fields | {"close_basis": "split_adjusted_guess"})


def test_long_term_results_keep_deferred_scores_distinct_from_missing_growth(
    revision: Revision, assessable_growth: AnalyticalMetric[Score]
) -> None:
    deferred_dividend = AnalyticalMetric[Score](
        status="deferred_scope",
        value=None,
        unit="points",
        reason_codes=("dividend_scoring_deferred_v1",),
    )
    deferred_balanced = AnalyticalMetric[Score](
        status="deferred_scope",
        value=None,
        unit="points",
        reason_codes=("balanced_scoring_deferred_v1",),
    )
    result = LongTermResult(
        company_id="company-nsi",
        growth=LongTermObjectiveState(objective="growth", overall_score=assessable_growth),
        dividend=LongTermObjectiveState(objective="dividend", overall_score=deferred_dividend),
        balanced=LongTermObjectiveState(objective="balanced", overall_score=deferred_balanced),
        revision=revision,
    )
    assert result.dividend.overall_score.value is None
    assert result.growth.overall_score.status == "assessable"

    missing_growth = assessable_growth.model_copy(
        update={"status": "missing_inputs", "value": None, "reason_codes": ("history_incomplete",)}
    )
    assert LongTermResult(
        company_id="company-nsi",
        growth=LongTermObjectiveState(objective="growth", overall_score=missing_growth),
        dividend=LongTermObjectiveState(objective="dividend", overall_score=deferred_dividend),
        balanced=LongTermObjectiveState(objective="balanced", overall_score=deferred_balanced),
        revision=revision,
    ).growth.overall_score.status == "missing_inputs"

    with pytest.raises(ValidationError):
        LongTermObjectiveState(
            objective="balanced", overall_score=deferred_dividend
        )


def test_result_and_batch_are_immutable_and_keep_distinct_company_results(
    revision: Revision, assessable_growth: AnalyticalMetric[Score]
) -> None:
    deferred_dividend = AnalyticalMetric[Score](
        status="deferred_scope", value=None, unit="points", reason_codes=("dividend_scoring_deferred_v1",)
    )
    deferred_balanced = AnalyticalMetric[Score](
        status="deferred_scope", value=None, unit="points", reason_codes=("balanced_scoring_deferred_v1",)
    )
    result = LongTermResult(
        company_id="company-nsi",
        growth=LongTermObjectiveState(objective="growth", overall_score=assessable_growth),
        dividend=LongTermObjectiveState(objective="dividend", overall_score=deferred_dividend),
        balanced=LongTermObjectiveState(objective="balanced", overall_score=deferred_balanced),
        revision=revision,
    )
    with pytest.raises(ValidationError):
        result.company_id = "company-other"

    with pytest.raises(ValidationError):
        AnalyticalBatch(
            batch_id="batch-1",
            market_session=date(2026, 9, 22),
            published_at=datetime(2026, 9, 22, tzinfo=timezone.utc),
            input_snapshot_id="snapshot-1",
            rule_version="rules-1",
            strategy_id="growth-1",
            revision=1,
            results=(result, result),
        )
