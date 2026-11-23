from db import db


class AssetLabelModel(db.Model):
    """Association table linking assets and labels (many-to-many)."""

    __tablename__ = "asset_labels"

    id = db.Column(db.Integer, primary_key=True)
    asset_id = db.Column(db.Integer, db.ForeignKey("assets.id", ondelete="CASCADE"))
    label_id = db.Column(db.Integer, db.ForeignKey("labels.id", ondelete="CASCADE"))
