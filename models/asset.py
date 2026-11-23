from db import db


class AssetModel(db.Model):
    """A managed host or service endpoint that belongs to an environment."""

    __tablename__ = "assets"

    id = db.Column(db.Integer, primary_key=True)
    hostname = db.Column(db.String(255), unique=True, nullable=False)
    ip_address = db.Column(db.String(45), nullable=False)  # fits IPv6
    port = db.Column(db.Integer, nullable=False, default=22)
    os = db.Column(db.String(80))
    status = db.Column(db.String(20), nullable=False, default="unknown")
    last_checked_at = db.Column(db.DateTime(timezone=True))

    environment_id = db.Column(
        db.Integer, db.ForeignKey("environments.id"), nullable=False
    )
    environment = db.relationship("EnvironmentModel", back_populates="assets")
    labels = db.relationship(
        "LabelModel", back_populates="assets", secondary="asset_labels"
    )
    health_checks = db.relationship(
        "HealthCheckModel",
        back_populates="asset",
        lazy="dynamic",
        cascade="all, delete, delete-orphan",
        order_by="HealthCheckModel.id.desc()",
    )
