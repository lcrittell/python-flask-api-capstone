from redis.exceptions import ConnectionError as RedisConnectionError


def test_health(client):
    resp = client.get("/health")
    assert resp.status_code == 200
    assert resp.get_json() == {"status": "ok"}


def test_ready(client):
    resp = client.get("/ready")
    assert resp.status_code == 200
    assert resp.get_json()["checks"] == {"database": "ok", "redis": "ok"}


def test_ready_reports_redis_down(app, client, monkeypatch):
    def _down():
        raise RedisConnectionError("down")

    monkeypatch.setattr(app.extensions["redis"], "ping", _down)
    resp = client.get("/ready")
    assert resp.status_code == 503
    assert resp.get_json()["checks"]["redis"] == "error"


def test_request_id_is_echoed(client):
    resp = client.get("/health", headers={"X-Request-ID": "abc-123"})
    assert resp.headers["X-Request-ID"] == "abc-123"
    assert client.get("/health").headers["X-Request-ID"]


def test_metrics(client, auth, asset):
    client.get("/asset", headers=auth)
    body = client.get("/metrics").get_data(as_text=True)
    assert "flask_http_request_total" in body
    assert 'inventory_assets{status="unknown"} 1.0' in body
    assert "healthcheck_queue_depth" in body
