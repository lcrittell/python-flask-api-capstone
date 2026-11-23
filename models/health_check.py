from datetime import datetime, timezone

from db import db


def utcnow():
    return datetime.now(timezone.utc)


class HealthCheckModel(db.Model):
    """One background health-check run against an asset."""

    __tablename__ = "health_checks"

    id = db.Column(db.Integer, primary_key=True)
    asset_id = db.Column(db.Integer, db.ForeignKey("assets.id"), nullable=False)
    rq_job_id = db.Column(db.String(64))
    status = db.Column(db.String(20), nullable=False, default="queued")
    latency_ms = db.Column(db.Float)
    detail = db.Column(db.String(255))
    requested_by = db.Column(db.Integer, db.ForeignKey("users.id", ondelete="SET NULL"))
    created_at = db.Column(db.DateTime(timezone=True), nullable=False, default=utcnow)
    started_at = db.Column(db.DateTime(timezone=True))
    finished_at = db.Column(db.DateTime(timezone=True))

    asset = db.relationship("AssetModel", back_populates="health_checks")
