from flask.views import MethodView
from flask_jwt_extended import jwt_required
from flask_smorest import Blueprint, abort
from sqlalchemy.exc import SQLAlchemyError

from db import db
from logging_config import audit
from models import AssetModel, EnvironmentModel, LabelModel
from resources.auth_utils import admin_required, current_user_id
from schemas import LabelAndAssetSchema, LabelSchema

blp = Blueprint("Labels", "labels", description="Labels for grouping assets")


@blp.route("/environment/<int:environment_id>/label")
class LabelsInEnvironment(MethodView):
    @jwt_required()
    @blp.response(200, LabelSchema(many=True))
    def get(self, environment_id):
        env = db.get_or_404(EnvironmentModel, environment_id)
        return env.labels.all()  # lazy="dynamic" means 'labels' is a query

    @jwt_required()
    @blp.arguments(LabelSchema)
    @blp.response(201, LabelSchema)
    def post(self, label_data, environment_id):
        db.get_or_404(EnvironmentModel, environment_id)
        if LabelModel.query.filter_by(
            environment_id=environment_id, name=label_data["name"]
        ).first():
            abort(409, message="A label with that name already exists in that environment.")

        label = LabelModel(**label_data, environment_id=environment_id)
        try:
            db.session.add(label)
            db.session.commit()
        except SQLAlchemyError:
            db.session.rollback()
            abort(500, message="An error occurred while creating the label.")
        return label


@blp.route("/asset/<int:asset_id>/label/<int:label_id>")
class LinkLabelsToAsset(MethodView):
    @jwt_required()
    @blp.response(201, LabelSchema)
    def post(self, asset_id, label_id):
        asset = db.get_or_404(AssetModel, asset_id)
        label = db.get_or_404(LabelModel, label_id)
        if label.environment_id != asset.environment_id:
            abort(400, message="Label and asset must belong to the same environment.")
        if label not in asset.labels:
            asset.labels.append(label)
        try:
            db.session.commit()
        except SQLAlchemyError:
            db.session.rollback()
            abort(500, message="An error occurred while linking the label.")
        return label

    @jwt_required()
    @blp.response(200, LabelAndAssetSchema)
    def delete(self, asset_id, label_id):
        asset = db.get_or_404(AssetModel, asset_id)
        label = db.get_or_404(LabelModel, label_id)
        if label in asset.labels:
            asset.labels.remove(label)
        try:
            db.session.commit()
        except SQLAlchemyError:
            db.session.rollback()
            abort(500, message="An error occurred while unlinking the label.")
        return {"message": "Asset removed from label", "asset": asset, "label": label}


@blp.route("/label/<int:label_id>")
class Label(MethodView):
    @jwt_required()
    @blp.response(200, LabelSchema)
    def get(self, label_id):
        return db.get_or_404(LabelModel, label_id)

    @admin_required
    @blp.response(
        202,
        description="Deletes a label if no asset carries it.",
        example={"message": "Label deleted."},
    )
    @blp.alt_response(404, description="Label not found.")
    @blp.alt_response(
        400,
        description="Returned if the label is assigned to one or more assets. The label is not deleted.",
    )
    def delete(self, label_id):
        label = db.get_or_404(LabelModel, label_id)
        if label.assets:
            abort(
                400,
                message="Could not delete label. Make sure it is not assigned to any assets, then try again.",
            )
        db.session.delete(label)
        db.session.commit()
        audit("label.deleted", user_id=current_user_id(), label_id=label_id)
        return {"message": "Label deleted."}
