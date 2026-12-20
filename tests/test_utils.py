"""Unit tests for shared retry utilities."""

import logging

import pytest

from night_shift_crew.utils import retry_with_backoff


def test_retry_with_backoff_succeeds_after_transient_failures(
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    sleeps: list[float] = []
    callbacks: list[tuple[str, int, float]] = []
    attempts = 0

    monkeypatch.setattr("night_shift_crew.utils.time.sleep", sleeps.append)

    def flaky() -> str:
        nonlocal attempts
        attempts += 1
        if attempts < 3:
            raise ConnectionError(f"drop #{attempts}")
        return "ok"

    with caplog.at_level(logging.WARNING, logger="night_shift_crew.utils"):
        result = retry_with_backoff(
            flaky,
            retryable_exceptions=(ConnectionError,),
            max_attempts=4,
            base_delay=5.0,
            backoff_factor=2.0,
            on_retry=lambda exc, attempt, delay: callbacks.append((str(exc), attempt, delay)),
        )

    assert result == "ok"
    assert attempts == 3
    assert sleeps == [5.0, 10.0]
    assert callbacks == [("drop #1", 1, 5.0), ("drop #2", 2, 10.0)]
    assert "Network error (drop #1); retrying in 5s (attempt 1/4)" in caplog.text
    assert "Network error (drop #2); retrying in 10s (attempt 2/4)" in caplog.text


def test_retry_with_backoff_exhausts_max_attempts_and_reraises(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    sleeps: list[float] = []
    attempts = 0

    monkeypatch.setattr("night_shift_crew.utils.time.sleep", sleeps.append)

    def always_fail() -> None:
        nonlocal attempts
        attempts += 1
        raise TimeoutError("timed out")

    with pytest.raises(TimeoutError, match="timed out"):
        retry_with_backoff(
            always_fail,
            retryable_exceptions=(TimeoutError,),
            max_attempts=3,
            base_delay=2.0,
            backoff_factor=3.0,
        )

    assert attempts == 3
    assert sleeps == [2.0, 6.0]


def test_retry_with_backoff_does_not_retry_when_should_retry_false(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    sleeps: list[float] = []
    attempts = 0

    monkeypatch.setattr("night_shift_crew.utils.time.sleep", sleeps.append)

    def fail_fast() -> None:
        nonlocal attempts
        attempts += 1
        raise RuntimeError("auth error")

    with pytest.raises(RuntimeError, match="auth error"):
        retry_with_backoff(
            fail_fast,
            retryable_exceptions=(RuntimeError,),
            max_attempts=4,
            should_retry=lambda _exc: False,
        )

    assert attempts == 1
    assert sleeps == []


def test_retry_with_backoff_rejects_invalid_max_attempts() -> None:
    with pytest.raises(ValueError, match="max_attempts"):
        retry_with_backoff(lambda: None, retryable_exceptions=(RuntimeError,), max_attempts=0)
