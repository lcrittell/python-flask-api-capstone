from db import db


class EnvironmentModel(db.Model):
    """A deployment environment such as production, staging or dev."""

    __tablename__ = "environments"

    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(80), unique=True, nullable=False)
    region = db.Column(db.String(80))
    description = db.Column(db.String(255))

    assets = db.relationship(
        "AssetModel",
        back_populates="environment",
        lazy="dynamic",
        cascade="all, delete, delete-orphan",
    )
    labels = db.relationship(
        "LabelModel",
        back_populates="environment",
        lazy="dynamic",
        cascade="all, delete, delete-orphan",
    )
