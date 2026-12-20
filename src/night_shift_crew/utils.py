"""Shared retry and resilience utilities for Night Shift Crew."""

from collections.abc import Callable
import logging
import time
from typing import TypeVar

import httpx

logger = logging.getLogger(__name__)
T = TypeVar("T")


def retry_with_backoff(
    func: Callable[[], T],
    retryable_exceptions: tuple[type[BaseException], ...],
    max_attempts: int = 4,
    base_delay: float = 5.0,
    backoff_factor: float = 2.0,
    on_retry: Callable[[BaseException, int, float], None] | None = None,
    should_retry: Callable[[BaseException], bool] | None = None,
) -> T:
    """Execute ``func`` with exponential backoff on retryable exceptions.

    Retries up to ``max_attempts`` total attempts, sleeping
    ``base_delay * (backoff_factor ** (attempt - 1))`` seconds between attempts.
    If ``should_retry`` is provided and returns ``False``, the exception is
    re-raised immediately without sleeping or retrying.
    """
    if max_attempts < 1:
        raise ValueError(f"max_attempts must be >= 1, got {max_attempts}")

    for attempt in range(1, max_attempts + 1):
        try:
            return func()
        except retryable_exceptions as exc:
            if should_retry is not None and not should_retry(exc):
                raise
            if attempt >= max_attempts:
                raise
            delay = base_delay * (backoff_factor ** (attempt - 1))
            logger.warning(
                "Network error (%s); retrying in %gs (attempt %d/%d)",
                exc,
                delay,
                attempt,
                max_attempts,
            )
            if on_retry is not None:
                on_retry(exc, attempt, delay)
            time.sleep(delay)

    raise RuntimeError("unreachable")  # pragma: no cover


def is_retryable_http_error(exc: BaseException) -> bool:
    """Return True for transient httpx transport errors and 5xx HTTP responses."""
    if isinstance(exc, httpx.HTTPStatusError):
        return exc.response.status_code >= 500
    return isinstance(exc, httpx.TransportError)
