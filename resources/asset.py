from flask.views import MethodView
from flask_jwt_extended import jwt_required
from flask_smorest import Blueprint, abort
from sqlalchemy.exc import IntegrityError, SQLAlchemyError

from db import db
from logging_config import audit
from models import AssetModel, EnvironmentModel
from resources.auth_utils import admin_required, current_user_id
from schemas import AssetQuerySchema, AssetSchema, AssetUpdateSchema, MessageSchema

blp = Blueprint("Assets", "assets", description="Managed hosts and service endpoints")


def _commit_or_abort(action):
    try:
        db.session.commit()
    except IntegrityError:
        db.session.rollback()
        abort(409, message="An asset with that hostname already exists.")
    except SQLAlchemyError:
        db.session.rollback()
        abort(500, message=f"An error occurred while {action} the asset.")


@blp.route("/asset/<int:asset_id>")
class Asset(MethodView):
    @jwt_required()
    @blp.response(200, AssetSchema)
    def get(self, asset_id):
        return db.get_or_404(AssetModel, asset_id)

    @jwt_required()
    @blp.arguments(AssetUpdateSchema)
    @blp.response(200, AssetSchema)
    def put(self, asset_data, asset_id):
        """Partially update an asset. Only the fields sent are changed."""
        asset = db.get_or_404(AssetModel, asset_id)
        if "environment_id" in asset_data:
            db.get_or_404(EnvironmentModel, asset_data["environment_id"])
        for field, value in asset_data.items():
            setattr(asset, field, value)
        _commit_or_abort("updating")
        return asset

    @admin_required
    @blp.response(200, MessageSchema)
    @blp.alt_response(403, description="Admin privilege required.")
    def delete(self, asset_id):
        asset = db.get_or_404(AssetModel, asset_id)
        db.session.delete(asset)
        db.session.commit()
        audit("asset.deleted", user_id=current_user_id(), asset_id=asset_id)
        return {"message": "Asset deleted."}


@blp.route("/asset")
class AssetList(MethodView):
    @jwt_required()
    @blp.arguments(AssetQuerySchema, location="query")
    @blp.response(200, AssetSchema(many=True))
    def get(self, filters):
        """List assets, optionally filtered by status, environment or hostname."""
        query = AssetModel.query
        for field, value in filters.items():
            query = query.filter(getattr(AssetModel, field) == value)
        return query.order_by(AssetModel.id).all()

    @jwt_required(fresh=True)
    @blp.arguments(AssetSchema)
    @blp.response(201, AssetSchema)
    def post(self, asset_data):
        """Register a new asset. Requires a *fresh* token (straight from /login)."""
        db.get_or_404(EnvironmentModel, asset_data["environment_id"])
        asset = AssetModel(**asset_data)
        db.session.add(asset)
        _commit_or_abort("creating")
        return asset
