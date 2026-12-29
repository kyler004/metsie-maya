"""Bounded exponential-backoff retry helper with full jitter for outbound HTTP adapters."""

from __future__ import annotations

import random
import time
from collections.abc import Callable


def execute_with_jittered_retry[T](
    operation: Callable[[], T],
    *,
    max_attempts: int = 3,
    base_delay_seconds: float = 0.25,
    max_delay_seconds: float = 2.0,
    should_retry_result: Callable[[T], bool] | None = None,
    retryable_exceptions: tuple[type[BaseException], ...] = (),
    sleep_fn: Callable[[float], None] = time.sleep,
) -> T:
    """Execute `operation` up to `max_attempts` times using bounded jittered backoff."""
    attempts = max(1, int(max_attempts))
    for attempt in range(1, attempts + 1):
        try:
            result = operation()
        except retryable_exceptions:
            if attempt >= attempts:
                raise
        else:
            if (
                should_retry_result is None
                or not should_retry_result(result)
                or attempt >= attempts
            ):
                return result

        cap = min(max_delay_seconds, base_delay_seconds * (2 ** (attempt - 1)))
        delay = random.uniform(0.0, cap)  # noqa: S311 — backoff jitter, non-cryptographic
        sleep_fn(delay)

    raise AssertionError("Unreachable retry loop exit.")
