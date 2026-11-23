"""
Background health-check jobs, executed by the RQ worker (see worker.py).

The API only *enqueues* work and returns 202 Accepted; the worker process
performs the (potentially slow) network probe and records the result.
"""
import logging
import socket
import time
from datetime import datetime, timezone

from flask import current_app, has_app_context
from rq import Retry

from db import db
from extensions import get_queue

logger = logging.getLogger("worker.healthcheck")

_worker_app = None


def _get_app():
    """The worker runs outside Flask, so lazily build one app per process."""
    global _worker_app
    if _worker_app is None:
        from app import create_app

        _worker_app = create_app()
    return _worker_app


def probe(host, port, timeout):
    """TCP connect probe. Returns latency in ms or raises OSError."""
    start = time.perf_counter()
    with socket.create_connection((host, port), timeout=timeout):
        pass
    return round((time.perf_counter() - start) * 1000, 2)


def _resolve_target(asset):
    """Prefer the DNS hostname; fall back to the recorded IP if it doesn't resolve."""
    try:
        socket.getaddrinfo(asset.hostname, asset.port)
        return asset.hostname
    except socket.gaierror:
        return asset.ip_address


def run_health_check(check_id):
    """RQ job entrypoint."""
    if has_app_context():  # synchronous mode (tests) already has a context
        return _run(check_id)
    with _get_app().app_context():
        return _run(check_id)


def _run(check_id):
    from models import HealthCheckModel

    now = lambda: datetime.now(timezone.utc)  # noqa: E731
    check = db.session.get(HealthCheckModel, check_id)
    if check is None:
        logger.warning("healthcheck.missing", extra={"check_id": check_id})
        return None

    asset = check.asset
    check.status = "running"
    check.started_at = now()
    db.session.commit()
    logger.info(
        "healthcheck.started",
        extra={"check_id": check.id, "asset_id": asset.id, "hostname": asset.hostname},
    )

    target = _resolve_target(asset)
    timeout = current_app.config["HEALTHCHECK_TIMEOUT_SECONDS"]
    try:
        check.latency_ms = probe(target, asset.port, timeout)
        check.status = "succeeded"
        check.detail = f"TCP connect to {target}:{asset.port} OK"
        asset.status = "healthy"
    except OSError as exc:
        check.status = "failed"
        check.detail = f"TCP connect to {target}:{asset.port} failed: {exc}"[:255]
        asset.status = "unhealthy"

    check.finished_at = now()
    asset.last_checked_at = check.finished_at
    db.session.commit()

    logger.info(
        "healthcheck.finished",
        extra={
            "check_id": check.id,
            "asset_id": asset.id,
            "status": check.status,
            "latency_ms": check.latency_ms,
            "target": f"{target}:{asset.port}",
        },
    )
    return {"check_id": check.id, "status": check.status, "latency_ms": check.latency_ms}


def enqueue_health_check(asset, requested_by=None):
    """Create a HealthCheck row and push a job onto the queue."""
    from models import HealthCheckModel

    check = HealthCheckModel(asset_id=asset.id, status="queued", requested_by=requested_by)
    db.session.add(check)
    db.session.commit()

    job = get_queue().enqueue(
        run_health_check,
        check.id,
        job_timeout=60,
        result_ttl=3600,
        failure_ttl=86400,
        retry=Retry(max=2, interval=[5, 15]),
        description=f"healthcheck asset={asset.id} check={check.id}",
    )
    # In sync mode the job already ran and committed; refresh before writing.
    db.session.refresh(check)
    check.rq_job_id = job.id
    db.session.commit()
    logger.info(
        "healthcheck.enqueued",
        extra={"check_id": check.id, "asset_id": asset.id, "job_id": job.id},
    )
    return check
