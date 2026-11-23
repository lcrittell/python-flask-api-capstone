"""
Operational endpoints used by Docker, load balancers and monitoring.

  /health  liveness  - the process is up (never touches dependencies)
  /ready   readiness - database and Redis are reachable
  /metrics Prometheus metrics (registered in app.py via prometheus-flask-exporter)
"""
import logging

from flask.views import MethodView
from flask_smorest import Blueprint
from prometheus_client.core import GaugeMetricFamily
from sqlalchemy import func, text

from db import db
from extensions import get_queue, get_redis

blp = Blueprint("Operations", "operations", description="Health, readiness and monitoring")
logger = logging.getLogger("api.ops")


@blp.route("/health")
class Health(MethodView):
    @blp.doc(security=[])
    def get(self):
        return {"status": "ok"}, 200


@blp.route("/ready")
class Ready(MethodView):
    @blp.doc(security=[])
    def get(self):
        checks = {}
        try:
            db.session.execute(text("SELECT 1"))
            checks["database"] = "ok"
        except Exception as exc:  # noqa: BLE001 - report any failure
            db.session.rollback()
            checks["database"] = "error"
            logger.error("readiness.database_failed", extra={"error": str(exc)})
        try:
            get_redis().ping()
            checks["redis"] = "ok"
        except Exception as exc:  # noqa: BLE001
            checks["redis"] = "error"
            logger.error("readiness.redis_failed", extra={"error": str(exc)})

        ready = all(v == "ok" for v in checks.values())
        return {"status": "ready" if ready else "not_ready", "checks": checks}, (
            200 if ready else 503
        )


class InventoryCollector:
    """Custom Prometheus collector evaluated at scrape time."""

    def __init__(self, app):
        self.app = app

    def collect(self):
        from models import AssetModel

        assets = GaugeMetricFamily(
            "inventory_assets", "Number of assets by health status", labels=["status"]
        )
        queue_depth = GaugeMetricFamily(
            "healthcheck_queue_depth", "Jobs waiting in the health-check queue"
        )
        with self.app.app_context():
            try:
                rows = (
                    db.session.query(AssetModel.status, func.count(AssetModel.id))
                    .group_by(AssetModel.status)
                    .all()
                )
                for status, count in rows:
                    assets.add_metric([status], count)
            except Exception:  # noqa: BLE001 - never break a scrape
                db.session.rollback()
            try:
                queue_depth.add_metric([], len(get_queue()))
            except Exception:  # noqa: BLE001
                pass
        yield assets
        yield queue_depth
