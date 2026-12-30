"""Order notification HTTP service for the Brightwave demo shop."""

from __future__ import annotations

import json
import os
import threading
import time
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlsplit

from pydantic import BaseModel, Field, ValidationError

from notifications_api.metrics import MetricsRegistry, create_metrics_server

_lock = threading.Lock()
_dispatched = 0


class NotificationDispatch(BaseModel):
    orderId: str = Field(min_length=1, max_length=64)
    sku: str = Field(pattern=r"^[A-Za-z0-9._-]{1,64}$")


def canary_degraded(now: datetime | None = None) -> bool:
    """Return True during the 4-minute canary exercise window every 6 hours."""
    current = now or datetime.now(timezone.utc)
    return current.hour % 6 == 0 and current.minute < 4


def _make_handler(metrics: MetricsRegistry) -> type[BaseHTTPRequestHandler]:
    class NotificationsHandler(BaseHTTPRequestHandler):
        def _send(self, status: int, body: dict[str, object], route: str, started: float) -> None:
            raw = json.dumps(body).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)
            metrics.observe(self.command, route, status, time.monotonic() - started)

        def do_GET(self) -> None:  # noqa: N802
            started = time.monotonic()
            path = urlsplit(self.path).path
            now = datetime.now(timezone.utc)
            iso = now.isoformat().replace("+00:00", "Z")
            if path == "/healthz":
                with _lock:
                    count = _dispatched
                self._send(
                    200,
                    {"service": "notifications-api", "status": "ok", "dispatched": count, "recordedAt": iso},
                    "/healthz",
                    started,
                )
                return
            if path == "/canary":
                if canary_degraded(now):
                    self._send(
                        503,
                        {"service": "notifications-api", "canary": "scheduled-exercise", "recordedAt": iso},
                        "/canary",
                        started,
                    )
                else:
                    self._send(
                        200,
                        {"service": "notifications-api", "canary": "ok", "recordedAt": iso},
                        "/canary",
                        started,
                    )
                return
            self._send(404, {"error": "not_found"}, "unmatched", started)

        def do_POST(self) -> None:  # noqa: N802
            global _dispatched
            started = time.monotonic()
            path = urlsplit(self.path).path
            if path == "/v1/notifications/dispatch":
                try:
                    length = int(self.headers.get("Content-Length", "0"))
                except ValueError:
                    self._send(400, {"error": "invalid_payload"}, "/v1/notifications/dispatch", started)
                    return
                if length <= 0 or length > 4096:
                    self._send(400, {"error": "invalid_payload"}, "/v1/notifications/dispatch", started)
                    return
                raw = self.rfile.read(length)
                try:
                    data = json.loads(raw.decode("utf-8"))
                    dispatch = NotificationDispatch.model_validate(data)
                except (UnicodeDecodeError, json.JSONDecodeError, ValidationError):
                    self._send(400, {"error": "invalid_payload"}, "/v1/notifications/dispatch", started)
                    return
                with _lock:
                    _dispatched += 1
                    count = _dispatched
                iso = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
                self._send(
                    202,
                    {
                        "service": "notifications-api",
                        "orderId": dispatch.orderId,
                        "dispatched": count,
                        "recordedAt": iso,
                    },
                    "/v1/notifications/dispatch",
                    started,
                )
                return
            self._send(404, {"error": "not_found"}, "unmatched", started)

        def log_message(self, format: str, *args: object) -> None:
            return

    return NotificationsHandler


def create_server(
    host: str = "0.0.0.0",
    port: int = 8082,
    metrics: MetricsRegistry | None = None,
) -> ThreadingHTTPServer:
    registry = metrics or MetricsRegistry("notifications-api", canary_provider=canary_degraded)
    return ThreadingHTTPServer((host, port), _make_handler(registry))


def main() -> None:
    port = int(os.environ.get("PORT", "8082"))
    metrics_port = int(os.environ.get("METRICS_PORT", "9082"))
    registry = MetricsRegistry(
        "notifications-api",
        release=os.environ.get("RELEASE"),
        canary_provider=canary_degraded,
    )
    metrics_server = create_metrics_server(registry, port=metrics_port)
    threading.Thread(target=metrics_server.serve_forever, daemon=True).start()
    create_server(port=port, metrics=registry).serve_forever()


if __name__ == "__main__":
    main()
