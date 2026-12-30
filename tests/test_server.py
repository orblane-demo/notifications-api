import http.client
import json
import threading
import unittest
import urllib.error
import urllib.request
from datetime import datetime, timezone

from notifications_api.metrics import MetricsRegistry, create_metrics_server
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

    def test_metrics_endpoint_exports_prometheus_text_without_raw_paths(self) -> None:
        registry = MetricsRegistry(
            "notifications-api",
            release="sha-test789",
            canary_provider=lambda: True,
        )
        server = create_server("127.0.0.1", 0, metrics=registry)
        metrics_server = create_metrics_server(registry, "127.0.0.1", 0)
        port = server.server_address[1]
        mport = metrics_server.server_address[1]
        threading.Thread(target=server.serve_forever, daemon=True).start()
        threading.Thread(target=metrics_server.serve_forever, daemon=True).start()
        try:
            # App port must not expose /metrics and unknown paths must collapse to unmatched.
            with self.assertRaises(urllib.error.HTTPError) as ctx:
                urllib.request.urlopen(f"http://127.0.0.1:{port}/metrics", timeout=2)
            self.assertEqual(ctx.exception.code, 404)

            with self.assertRaises(urllib.error.HTTPError) as ctx:
                urllib.request.urlopen(f"http://127.0.0.1:{port}/orders/ord-secret-77", timeout=2)
            self.assertEqual(ctx.exception.code, 404)

            good_req = urllib.request.Request(
                f"http://127.0.0.1:{port}/v1/notifications/dispatch",
                data=b'{"orderId":"ord-secret-77","sku":"demo-widget-1"}',
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            with urllib.request.urlopen(good_req, timeout=2) as res:
                self.assertEqual(res.status, 202)

            with urllib.request.urlopen(f"http://127.0.0.1:{mport}/metrics", timeout=2) as res:
                self.assertEqual(res.status, 200)
                self.assertIn("text/plain", res.headers.get("Content-Type", ""))
                body = res.read().decode("utf-8")

            self.assertIn('shop_build_info{service="notifications-api",release="sha-test789"} 1', body)
            self.assertIn('shop_canary_degraded{service="notifications-api"} 1', body)
            self.assertIn(
                'shop_http_requests_total{service="notifications-api",method="POST",route="/v1/notifications/dispatch",status_class="2xx"} 1',
                body,
            )
            self.assertIn(
                'shop_http_requests_total{service="notifications-api",method="GET",route="unmatched",status_class="4xx"} 2',
                body,
            )
            self.assertIn(
                'shop_http_request_duration_seconds_bucket{service="notifications-api",route="/v1/notifications/dispatch",le="+Inf"} 1',
                body,
            )
            self.assertIn(
                'shop_http_request_duration_seconds_count{service="notifications-api",route="/v1/notifications/dispatch"} 1',
                body,
            )
            self.assertNotIn("ord-secret-77", body)
            self.assertNotIn("demo-widget-1", body)
        finally:
            metrics_server.shutdown()
            metrics_server.server_close()
            server.shutdown()
            server.server_close()


if __name__ == "__main__":
    unittest.main()
