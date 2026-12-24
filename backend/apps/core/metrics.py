"""Zero-dependency, thread-safe Prometheus text exposition with bounded label cardinality."""

from __future__ import annotations

from collections import defaultdict
from threading import Lock

_DURATION_BUCKETS = (0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1.0, 2.5, 5.0, 10.0)
_ALLOWED_METHODS = {"GET", "POST", "PUT", "PATCH", "DELETE", "HEAD", "OPTIONS"}

_lock = Lock()
_http_requests: dict[tuple[str, str, int], int] = defaultdict(int)
_http_duration_buckets: dict[tuple[str, str, float], int] = defaultdict(int)
_http_duration_sum: dict[tuple[str, str], float] = defaultdict(float)
_http_duration_count: dict[tuple[str, str], int] = defaultdict(int)
_readiness_checks: dict[str, int] = defaultdict(int)


def observe_http_request(*, method: str, route: str, status: int, duration_s: float) -> None:
    safe_method = method if method in _ALLOWED_METHODS else "OTHER"
    safe_route = route[:80] if route else "unmatched"
    with _lock:
        _http_requests[(safe_method, safe_route, status)] += 1
        _http_duration_sum[(safe_method, safe_route)] += duration_s
        _http_duration_count[(safe_method, safe_route)] += 1
        for bound in _DURATION_BUCKETS:
            if duration_s <= bound:
                _http_duration_buckets[(safe_method, safe_route, bound)] += 1


def record_readiness_check(outcome: str) -> None:
    safe_outcome = outcome if outcome in {"ready", "unavailable"} else "error"
    with _lock:
        _readiness_checks[safe_outcome] += 1


def reset_metrics() -> None:
    """Clear in-process metric counters (intended for unit tests)."""
    with _lock:
        _http_requests.clear()
        _http_duration_buckets.clear()
        _http_duration_sum.clear()
        _http_duration_count.clear()
        _readiness_checks.clear()


def _escape(value: str) -> str:
    return value.replace("\\", "\\\\").replace("\n", "\\n").replace('"', '\\"')


def render_prometheus() -> str:
    lines: list[str] = [
        "# HELP metsie_http_requests_total Total HTTP requests processed by route pattern.",
        "# TYPE metsie_http_requests_total counter",
    ]
    with _lock:
        for (method, route, status), count in sorted(_http_requests.items()):
            lines.append(
                f'metsie_http_requests_total{{method="{method}",route="{_escape(route)}",'
                f'status="{status}"}} {count}'
            )

        lines.extend(
            [
                "# HELP metsie_http_request_duration_seconds HTTP request latency histogram.",
                "# TYPE metsie_http_request_duration_seconds histogram",
            ]
        )
        for (method, route), total in sorted(_http_duration_sum.items()):
            escaped = _escape(route)
            for bound in _DURATION_BUCKETS:
                bcount = _http_duration_buckets.get((method, route, bound), 0)
                lines.append(
                    f'metsie_http_request_duration_seconds_bucket{{method="{method}",'
                    f'route="{escaped}",le="{bound}"}} {bcount}'
                )
            cnt = _http_duration_count[(method, route)]
            lines.append(
                f'metsie_http_request_duration_seconds_bucket{{method="{method}",'
                f'route="{escaped}",le="+Inf"}} {cnt}'
            )
            lines.append(
                f'metsie_http_request_duration_seconds_sum{{method="{method}",'
                f'route="{escaped}"}} {total:.6f}'
            )
            lines.append(
                f'metsie_http_request_duration_seconds_count{{method="{method}",'
                f'route="{escaped}"}} {cnt}'
            )

        lines.extend(
            [
                "# HELP metsie_readiness_checks_total Readiness probe outcomes.",
                "# TYPE metsie_readiness_checks_total counter",
            ]
        )
        for outcome, count in sorted(_readiness_checks.items()):
            lines.append(f'metsie_readiness_checks_total{{outcome="{outcome}"}} {count}')

    return "\n".join(lines) + "\n"
