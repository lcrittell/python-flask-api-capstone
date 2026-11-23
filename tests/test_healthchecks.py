"""
Background jobs run synchronously in tests (TestConfig.RQ_ASYNC = False), so
by the time the POST returns the worker logic has already executed.
"""
import pytest

import tasks.healthcheck as hc


@pytest.fixture
def probe_ok(monkeypatch):
    monkeypatch.setattr(hc, "probe", lambda host, port, timeout: 12.5)


@pytest.fixture
def probe_fail(monkeypatch):
    def _fail(host, port, timeout):
        raise TimeoutError("timed out")

    monkeypatch.setattr(hc, "probe", _fail)


def test_healthcheck_success(client, auth, asset, probe_ok):
    resp = client.post(f"/asset/{asset['id']}/healthcheck", headers=auth)
    assert resp.status_code == 202
    check = resp.get_json()
    assert check["rq_job_id"]

    result = client.get(f"/healthcheck/{check['id']}", headers=auth).get_json()
    assert result["status"] == "succeeded"
    assert result["latency_ms"] == 12.5
    assert result["finished_at"]

    updated = client.get(f"/asset/{asset['id']}", headers=auth).get_json()
    assert updated["status"] == "healthy"
    assert updated["last_checked_at"]


def test_healthcheck_failure_marks_asset_unhealthy(client, auth, asset, probe_fail):
    check = client.post(f"/asset/{asset['id']}/healthcheck", headers=auth).get_json()
    result = client.get(f"/healthcheck/{check['id']}", headers=auth).get_json()
    assert result["status"] == "failed"
    assert "timed out" in result["detail"]
    assert client.get(f"/asset/{asset['id']}", headers=auth).get_json()["status"] == "unhealthy"


def test_environment_fan_out_and_history(client, auth, asset, environment, probe_ok):
    resp = client.post(f"/environment/{environment['id']}/healthcheck", headers=auth)
    assert resp.status_code == 202
    assert len(resp.get_json()["checks"]) == 1

    client.post(f"/asset/{asset['id']}/healthcheck", headers=auth)
    history = client.get(f"/asset/{asset['id']}/healthcheck", headers=auth).get_json()
    assert len(history) == 2
    assert history[0]["id"] > history[1]["id"]  # newest first


def test_healthcheck_requires_auth(client, asset):
    assert client.post(f"/asset/{asset['id']}/healthcheck").status_code == 401
