from db import db


class LabelModel(db.Model):
    """A label (e.g. 'web', 'pci', 'critical') scoped to one environment."""

    __tablename__ = "labels"
    __table_args__ = (
        db.UniqueConstraint("environment_id", "name", name="uq_label_env_name"),
    )

    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(80), nullable=False)
    environment_id = db.Column(
        db.Integer, db.ForeignKey("environments.id"), nullable=False
    )

    environment = db.relationship("EnvironmentModel", back_populates="labels")
    assets = db.relationship(
        "AssetModel", back_populates="labels", secondary="asset_labels"
    )
