from flask.views import MethodView
from flask_jwt_extended import jwt_required
from flask_smorest import Blueprint, abort
from redis.exceptions import RedisError

from db import db
from logging_config import audit
from models import AssetModel, EnvironmentModel, HealthCheckModel
from resources.auth_utils import current_user_id
from schemas import HealthCheckBatchSchema, HealthCheckSchema, PlainHealthCheckSchema
from tasks.healthcheck import enqueue_health_check

blp = Blueprint(
    "HealthChecks",
    "healthchecks",
    description="Asynchronous asset health checks processed by the background worker",
)


def _enqueue(asset):
    try:
        return enqueue_health_check(asset, requested_by=current_user_id())
    except RedisError:
        db.session.rollback()
        abort(503, message="Job queue unavailable. Try again later.")


@blp.route("/asset/<int:asset_id>/healthcheck")
class AssetHealthCheck(MethodView):
    @jwt_required()
    @blp.response(202, HealthCheckSchema)
    def post(self, asset_id):
        """Queue a health check for one asset. Poll GET /healthcheck/<id> for the result."""
        asset = db.get_or_404(AssetModel, asset_id)
        check = _enqueue(asset)
        audit("healthcheck.requested", user_id=current_user_id(), asset_id=asset_id, check_id=check.id)
        return check

    @jwt_required()
    @blp.response(200, PlainHealthCheckSchema(many=True))
    def get(self, asset_id):
        """Health-check history for an asset (newest first, max 50)."""
        asset = db.get_or_404(AssetModel, asset_id)
        return asset.health_checks.limit(50).all()


@blp.route("/environment/<int:environment_id>/healthcheck")
class EnvironmentHealthCheck(MethodView):
    @jwt_required()
    @blp.response(202, HealthCheckBatchSchema)
    def post(self, environment_id):
        """Fan out a health check to every asset in an environment."""
        env = db.get_or_404(EnvironmentModel, environment_id)
        checks = [_enqueue(asset) for asset in env.assets.all()]
        audit(
            "healthcheck.requested",
            user_id=current_user_id(),
            environment_id=environment_id,
            count=len(checks),
        )
        return {"message": f"Queued {len(checks)} health check(s).", "checks": checks}


@blp.route("/healthcheck/<int:check_id>")
class HealthCheck(MethodView):
    @jwt_required()
    @blp.response(200, HealthCheckSchema)
    def get(self, check_id):
        return db.get_or_404(HealthCheckModel, check_id)
