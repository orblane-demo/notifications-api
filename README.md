# notifications-api

Order notification HTTP API for the Brightwave demo shop.
Validates incoming dispatch requests with `pydantic` on `POST /v1/notifications/dispatch`, serves liveness on `GET /healthz`, and exposes `GET /canary`, which returns HTTP `503` for the first 4 minutes after `00:00`, `06:00`, `12:00`, and `18:00` UTC to exercise health-check recovery.

## Run locally

```bash
uv sync --frozen --no-install-project
PYTHONPATH=src uv run --frozen --no-sync python -m notifications_api.server
```

## Example

```bash
curl -sS -X POST http://127.0.0.1:8082/v1/notifications/dispatch \
  -H 'content-type: application/json' \
  -d '{"orderId":"ord-demo-1","sku":"demo-widget-1"}'
```
