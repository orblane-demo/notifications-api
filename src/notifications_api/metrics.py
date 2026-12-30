"""Zero-dependency Prometheus text-format metrics for notifications-api."""

from __future__ import annotations

import os
import re
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Callable
from urllib.parse import urlsplit

DURATION_BUCKETS = (0.005, 0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1.0, 2.5, 5.0)
_RELEASE_RE = re.compile(r"^[A-Za-z0-9._-]{1,64}$")
_KNOWN_METHODS = frozenset(("GET", "POST"))


def normalize_release(raw: str | None) -> str:
    if raw and _RELEASE_RE.match(raw):
        return raw
    return "dev"


def normalize_method(raw: str | None) -> str:
    if raw and raw in _KNOWN_METHODS:
        return raw
    return "OTHER"


def status_class(code: int) -> str:
    if 200 <= code < 300:
        return "2xx"
    if 300 <= code < 400:
        return "3xx"
    if 400 <= code < 500:
        return "4xx"
    if 500 <= code < 600:
        return "5xx"
    return "other"


class MetricsRegistry:
    def __init__(
        self,
        service: str,
        release: str | None = None,
        canary_provider: Callable[[], bool] | None = None,
    ) -> None:
        self.service = service
        self.release = normalize_release(release if release is not None else os.environ.get("RELEASE"))
        self._canary_provider = canary_provider
        self._lock = threading.Lock()
        self._requests: dict[tuple[str, str, str], int] = {}
        self._durations: dict[str, tuple[list[int], float, int]] = {}

    def observe(self, method: str, route: str, code: int, duration_seconds: float) -> None:
        key = (normalize_method(method), route, status_class(code))
        clamped = duration_seconds if duration_seconds >= 0 else 0.0
        with self._lock:
            self._requests[key] = self._requests.get(key, 0) + 1
            counts, total_sum, total_count = self._durations.get(
                route, ([0] * len(DURATION_BUCKETS), 0.0, 0)
            )
            for idx, bound in enumerate(DURATION_BUCKETS):
                if clamped <= bound:
                    counts[idx] += 1
            self._durations[route] = (counts, total_sum + clamped, total_count + 1)

    def render(self) -> str:
        canary_val = 1 if (self._canary_provider and self._canary_provider()) else 0
        with self._lock:
            req_items = sorted(self._requests.items())
            dur_items = sorted(
                (route, (list(counts), total_sum, total_count))
                for route, (counts, total_sum, total_count) in self._durations.items()
            )

        lines = [
            "# HELP shop_build_info Build and release metadata for this service.",
            "# TYPE shop_build_info gauge",
            f'shop_build_info{{service="{self.service}",release="{self.release}"}} 1',
            "# HELP shop_canary_degraded Whether the scheduled canary exercise is currently active (1) or inactive (0).",
            "# TYPE shop_canary_degraded gauge",
            f'shop_canary_degraded{{service="{self.service}"}} {canary_val}',
            "# HELP shop_http_requests_total Total HTTP requests by route pattern and status class.",
            "# TYPE shop_http_requests_total counter",
        ]
        for (method, route, sc), count in req_items:
            lines.append(
                f'shop_http_requests_total{{service="{self.service}",method="{method}",route="{route}",status_class="{sc}"}} {count}'
            )

        lines.extend(
            [
                "# HELP shop_http_request_duration_seconds HTTP request latency in seconds.",
                "# TYPE shop_http_request_duration_seconds histogram",
            ]
        )
        for route, (counts, total_sum, total_count) in dur_items:
            for bound, count in zip(DURATION_BUCKETS, counts):
                bound_str = f"{bound:g}"
                lines.append(
                    f'shop_http_request_duration_seconds_bucket{{service="{self.service}",route="{route}",le="{bound_str}"}} {count}'
                )
            lines.append(
                f'shop_http_request_duration_seconds_bucket{{service="{self.service}",route="{route}",le="+Inf"}} {total_count}'
            )
            lines.append(
                f'shop_http_request_duration_seconds_sum{{service="{self.service}",route="{route}"}} {total_sum:.6f}'
            )
            lines.append(
                f'shop_http_request_duration_seconds_count{{service="{self.service}",route="{route}"}} {total_count}'
            )
        return "\n".join(lines) + "\n"


def create_metrics_server(
    registry: MetricsRegistry, host: str = "0.0.0.0", port: int = 9082
) -> ThreadingHTTPServer:
    class MetricsHandler(BaseHTTPRequestHandler):
        def do_GET(self) -> None:  # noqa: N802
            if urlsplit(self.path).path == "/metrics":
                raw = registry.render().encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "text/plain; version=0.0.4; charset=utf-8")
                self.send_header("Content-Length", str(len(raw)))
                self.end_headers()
                self.wfile.write(raw)
                return
            raw = b"not found\n"
            self.send_response(404)
            self.send_header("Content-Type", "text/plain; charset=utf-8")
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)

        def log_message(self, format: str, *args: object) -> None:
            return

    return ThreadingHTTPServer((host, port), MetricsHandler)
