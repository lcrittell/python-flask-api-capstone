#!/usr/bin/env python3
"""
Post-deployment smoke test (standard library only).

    python scripts/smoke_test.py                 # defaults to http://localhost:5005
    python scripts/smoke_test.py http://host:port

Validates a running stack end to end: readiness, auth flow, CRUD, the
background worker (one reachable and one unreachable asset), token
revocation and the metrics endpoint. Exits non-zero on the first failure,
so it can gate a CI/CD pipeline.
"""
import json
import socket
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

BASE = (sys.argv[1] if len(sys.argv) > 1 else "http://localhost:5005").rstrip("/")


def call(method, path, body=None, token=None):
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(BASE + path, data=data, method=method)
    req.add_header("Content-Type", "application/json")
    req.add_header("X-Request-ID", f"smoke-{int(time.time())}")
    if token:
        req.add_header("Authorization", f"Bearer {token}")
    try:
        with urllib.request.urlopen(req, timeout=10) as resp:
            raw = resp.read().decode()
            status = resp.status
    except urllib.error.HTTPError as err:
        raw, status = err.read().decode(), err.code
    try:
        return status, json.loads(raw)
    except ValueError:
        return status, raw


def check(label, condition, detail=""):
    print(f"  [{'PASS' if condition else 'FAIL'}] {label}" + (f"  ({detail})" if detail and not condition else ""))
    if not condition:
        sys.exit(1)


def ensure(path, body, token, list_path, match):
    """POST, or if it already exists (409) look the record up."""
    status, data = call("POST", path, body, token)
    if status == 201:
        return data
    if status == 409:
        _, items = call("GET", list_path, token=token)
        return next(i for i in items if match(i))
    check(f"POST {path}", False, f"{status} {data}")


def wait_for_check(check_id, token, timeout=60):
    deadline = time.time() + timeout
    while time.time() < deadline:
        _, data = call("GET", f"/healthcheck/{check_id}", token=token)
        if data.get("status") in ("succeeded", "failed"):
            return data
        time.sleep(1)
    return data


def main():
    print(f"Smoke testing {BASE}")

    print("1. Operational endpoints")
    status, data = None, "no response"
    for _ in range(90):  # allow time for a sleeping free-tier instance to wake
        try:
            status, data = call("GET", "/ready")
            if status == 200:
                break
        except OSError:  # connection refused / timeout while the service starts
            pass
        time.sleep(1)
    check("GET /ready returns 200 (db + redis reachable)", status == 200, data)
    check("GET /health returns 200", call("GET", "/health")[0] == 200)

    print("2. Authentication")
    username, password = f"smoke-{int(time.time())}", "smoke-test-password"
    check("unauthenticated request rejected", call("GET", "/asset")[0] == 401)
    check("register", call("POST", "/register", {"username": username, "password": password})[0] == 201)
    status, tokens = call("POST", "/login", {"username": username, "password": password})
    check("login returns tokens", status == 200 and "access_token" in tokens, tokens)
    token = tokens["access_token"]
    check("GET /me", call("GET", "/me", token=token)[1].get("username") == username)

    print("3. Inventory CRUD")
    env = ensure("/environment", {"name": "smoke-test", "region": "local"}, token,
                 "/environment", lambda e: e["name"] == "smoke-test")
    check("environment available", bool(env.get("id")))
    # A target the worker can reach: the compose "web" service locally,
    # otherwise the API's own public host (e.g. on Render).
    url = urllib.parse.urlparse(BASE)
    if url.hostname in ("localhost", "127.0.0.1"):
        host, ip, port = "web", "127.0.0.1", 5000
    else:
        host = url.hostname
        ip = socket.gethostbyname(host)
        port = url.port or (443 if url.scheme == "https" else 80)
    good = ensure("/asset", {"hostname": host, "ip_address": ip, "port": port,
                             "environment_id": env["id"]}, token,
                  f"/asset?hostname={host}", lambda a: a["hostname"] == host)
    bad = ensure("/asset", {"hostname": "smoke-unreachable.invalid", "ip_address": "10.255.255.1",
                            "port": 9, "environment_id": env["id"]}, token,
                 "/asset?hostname=smoke-unreachable.invalid", lambda a: True)
    check("assets available", bool(good.get("id") and bad.get("id")))

    print("4. Background worker")
    status, job = call("POST", f"/asset/{good['id']}/healthcheck", token=token)
    check("health check accepted (202)", status == 202, job)
    result = wait_for_check(job["id"], token)
    check("reachable asset -> succeeded", result.get("status") == "succeeded", result)
    status, job = call("POST", f"/asset/{bad['id']}/healthcheck", token=token)
    result = wait_for_check(job["id"], token)
    check("unreachable asset -> failed", result.get("status") == "failed", result)
    asset = call("GET", f"/asset/{bad['id']}", token=token)[1]
    check("asset status updated to unhealthy", asset.get("status") == "unhealthy", asset)

    print("5. Authorization and revocation")
    check("non-admin delete forbidden (403)", call("DELETE", f"/asset/{bad['id']}", token=token)[0] == 403)
    check("logout", call("POST", "/logout", token=token)[0] == 200)
    status, data = call("GET", "/asset", token=token)
    check("revoked token rejected", status == 401 and data.get("error") == "token_revoked", data)

    print("6. Monitoring")
    status, body = call("GET", "/metrics")
    check("GET /metrics exposes inventory gauges", status == 200 and "inventory_assets" in str(body))

    print("\nAll smoke tests passed.")


if __name__ == "__main__":
    main()
