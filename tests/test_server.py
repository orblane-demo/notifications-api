import http.client
import json
import threading
import unittest
import urllib.error
import urllib.request
from datetime import datetime, timezone

from notifications_api.server import canary_degraded, create_server


class NotificationsServerTest(unittest.TestCase):
    def test_canary_fails_only_in_four_minute_six_hour_window(self) -> None:
        self.assertTrue(canary_degraded(datetime(2026, 12, 30, 6, 2, tzinfo=timezone.utc)))
        self.assertFalse(canary_degraded(datetime(2026, 12, 30, 6, 4, tzinfo=timezone.utc)))
        self.assertFalse(canary_degraded(datetime(2026, 12, 30, 7, 1, tzinfo=timezone.utc)))

    def test_http_endpoints_validate_dispatch_and_report_health(self) -> None:
        server = create_server("127.0.0.1", 0)
        port = server.server_address[1]
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        base = f"http://127.0.0.1:{port}"
        try:
            with urllib.request.urlopen(f"{base}/healthz", timeout=2) as res:
                self.assertEqual(res.status, 200)
                body = json.loads(res.read().decode("utf-8"))
                self.assertEqual(body["service"], "notifications-api")

            for bad_payload in (
                b'{"orderId":"","sku":"demo-widget-1"}',
                b'{"orderId":"ord-test-1","sku":"bad sku!"}',
                b'{"orderId":"ord-test-1","sku":" demo-widget-1 "}',
            ):
                bad_req = urllib.request.Request(
                    f"{base}/v1/notifications/dispatch",
                    data=bad_payload,
                    headers={"Content-Type": "application/json"},
                    method="POST",
                )
                with self.assertRaises(urllib.error.HTTPError) as ctx:
                    urllib.request.urlopen(bad_req, timeout=2)
                self.assertEqual(ctx.exception.code, 400)

            conn = http.client.HTTPConnection("127.0.0.1", port, timeout=2)
            try:
                conn.putrequest("POST", "/v1/notifications/dispatch")
                conn.putheader("Content-Type", "application/json")
                conn.putheader("Content-Length", "not-a-number")
                conn.endheaders()
                res = conn.getresponse()
                self.assertEqual(res.status, 400)
                res.read()
            finally:
                conn.close()

            good_req = urllib.request.Request(
                f"{base}/v1/notifications/dispatch",
                data=b'{"orderId":"ord-test-1","sku":"demo-widget-1"}',
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            with urllib.request.urlopen(good_req, timeout=2) as res:
                self.assertEqual(res.status, 202)
                body = json.loads(res.read().decode("utf-8"))
                self.assertEqual(body["orderId"], "ord-test-1")
                self.assertGreaterEqual(body["dispatched"], 1)
        finally:
            server.shutdown()
            server.server_close()


if __name__ == "__main__":
    unittest.main()
