"""Order notification HTTP service for the Brightwave demo shop."""

from __future__ import annotations

import json
import os
import threading
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from pydantic import BaseModel, Field, ValidationError

_lock = threading.Lock()
_dispatched = 0


class NotificationDispatch(BaseModel):
    orderId: str = Field(min_length=1, max_length=64)
    sku: str = Field(pattern=r"^[A-Za-z0-9._-]{1,64}$")


def canary_degraded(now: datetime | None = None) -> bool:
    """Return True during the 4-minute canary exercise window every 6 hours."""
    current = now or datetime.now(timezone.utc)
    return current.hour % 6 == 0 and current.minute < 4


class NotificationsHandler(BaseHTTPRequestHandler):
    def _send(self, status: int, body: dict[str, object]) -> None:
        raw = json.dumps(body).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def do_GET(self) -> None:  # noqa: N802
        now = datetime.now(timezone.utc)
        iso = now.isoformat().replace("+00:00", "Z")
        if self.path == "/healthz":
            with _lock:
                count = _dispatched
            self._send(200, {"service": "notifications-api", "status": "ok", "dispatched": count, "recordedAt": iso})
            return
        if self.path == "/canary":
            if canary_degraded(now):
                self._send(503, {"service": "notifications-api", "canary": "scheduled-exercise", "recordedAt": iso})
            else:
                self._send(200, {"service": "notifications-api", "canary": "ok", "recordedAt": iso})
            return
        self._send(404, {"error": "not_found"})

    def do_POST(self) -> None:  # noqa: N802
        global _dispatched
        if self.path == "/v1/notifications/dispatch":
            try:
                length = int(self.headers.get("Content-Length", "0"))
            except ValueError:
                self._send(400, {"error": "invalid_payload"})
                return
            if length <= 0 or length > 4096:
                self._send(400, {"error": "invalid_payload"})
                return
            raw = self.rfile.read(length)
            try:
                data = json.loads(raw.decode("utf-8"))
                dispatch = NotificationDispatch.model_validate(data)
            except (UnicodeDecodeError, json.JSONDecodeError, ValidationError):
                self._send(400, {"error": "invalid_payload"})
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
            )
            return
        self._send(404, {"error": "not_found"})

    def log_message(self, format: str, *args: object) -> None:
        return


def create_server(host: str = "0.0.0.0", port: int = 8082) -> ThreadingHTTPServer:
    return ThreadingHTTPServer((host, port), NotificationsHandler)


def main() -> None:
    port = int(os.environ.get("PORT", "8082"))
    create_server(port=port).serve_forever()


if __name__ == "__main__":
    main()
