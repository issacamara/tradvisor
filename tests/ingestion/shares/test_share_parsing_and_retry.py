from __future__ import annotations

import pytest

from share_support import scraper


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ("1 234,5600", "1234.5600"),
        ("1.234,56", "1234.56"),
        ("1,234.56", "1234.56"),
        ("0,000001", "0.000001"),
    ],
)
def test_localized_decimal_preserves_supported_precision(value: str, expected: str) -> None:
    assert format(scraper.parse_localized_decimal(value), "f") == expected


def test_invalid_or_negative_decimal_is_not_silently_rewritten() -> None:
    with pytest.raises(ValueError):
        scraper.parse_localized_decimal("12,3,4")
    with pytest.raises(ValueError):
        scraper.parse_localized_decimal("-1,25")


@pytest.mark.parametrize("value", ["1.23,45", "12,34.56", "1,23,456", "1 23,45"])
def test_malformed_separator_grouping_is_rejected(value: str) -> None:
    with pytest.raises(ValueError):
        scraper.parse_localized_decimal(value)


class _SourceResponse:
    def __init__(self, status_code: int, *, retry_after: str | None = None) -> None:
        self.status_code = status_code
        self.headers = {} if retry_after is None else {"Retry-After": retry_after}

    def raise_for_status(self) -> None:
        if self.status_code >= 400:
            raise RuntimeError(f"http {self.status_code}")


def test_source_request_retries_429_after_retry_after_header() -> None:
    clock = [0.0]
    sleeps: list[float] = []
    responses = iter([_SourceResponse(429, retry_after="7"), _SourceResponse(200)])

    def sleep(delay: float) -> None:
        sleeps.append(delay)
        clock[0] += delay

    result = scraper._request_with_retry(
        lambda _timeout: next(responses),
        deadline=120,
        monotonic=lambda: clock[0],
        sleep=sleep,
        uniform=lambda _low, _high: pytest.fail("Retry-After should take precedence"),
    )

    assert result.status_code == 200
    assert sleeps == [7]


def test_source_request_retries_429_with_jitter_when_retry_after_is_absent() -> None:
    clock = [0.0]
    sleeps: list[float] = []
    responses = iter([_SourceResponse(429), _SourceResponse(200)])

    def sleep(delay: float) -> None:
        sleeps.append(delay)
        clock[0] += delay

    result = scraper._request_with_retry(
        lambda _timeout: next(responses),
        deadline=120,
        monotonic=lambda: clock[0],
        sleep=sleep,
        uniform=lambda low, high: (low + high) / 2,
    )

    assert result.status_code == 200
    assert sleeps == [1.5]


def test_source_request_fails_safely_after_retry_budget_exhaustion() -> None:
    attempts = 0

    def request(_timeout: float):
        nonlocal attempts
        attempts += 1
        return _SourceResponse(429, retry_after="0")

    with pytest.raises(scraper.SourceRequestRetryExhausted, match="retry budget exhausted"):
        scraper._request_with_retry(
            request,
            deadline=120,
            monotonic=lambda: 0,
            sleep=lambda _delay: None,
            uniform=lambda _low, _high: 0,
        )

    assert attempts == scraper.MAX_RETRY_ATTEMPTS


def test_source_request_does_not_retry_non_retriable_http_status() -> None:
    attempts = 0

    def request(_timeout: float):
        nonlocal attempts
        attempts += 1
        return _SourceResponse(403)

    with pytest.raises(RuntimeError, match="http 403"):
        scraper._request_with_retry(
            request,
            deadline=120,
            monotonic=lambda: 0,
            sleep=lambda _delay: pytest.fail("non-retriable response must not sleep"),
            uniform=lambda _low, _high: pytest.fail("non-retriable response must not retry"),
        )

    assert attempts == 1
