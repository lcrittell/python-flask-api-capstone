from flask.views import MethodView
from flask_jwt_extended import jwt_required
from flask_smorest import Blueprint, abort
from sqlalchemy.exc import IntegrityError, SQLAlchemyError

from db import db
from logging_config import audit
from models import EnvironmentModel
from resources.auth_utils import admin_required, current_user_id
from schemas import EnvironmentSchema, MessageSchema

blp = Blueprint(
    "Environments", "environments", description="Deployment environments (prod, staging, ...)"
)


@blp.route("/environment/<int:environment_id>")
class Environment(MethodView):
    @jwt_required()
    @blp.response(200, EnvironmentSchema)
    def get(self, environment_id):
        return db.get_or_404(EnvironmentModel, environment_id)

    @admin_required
    @blp.response(200, MessageSchema)
    @blp.alt_response(403, description="Admin privilege required.")
    def delete(self, environment_id):
        env = db.get_or_404(EnvironmentModel, environment_id)
        db.session.delete(env)
        db.session.commit()
        audit("environment.deleted", user_id=current_user_id(), environment_id=environment_id)
        return {"message": "Environment deleted."}


@blp.route("/environment")
class EnvironmentList(MethodView):
    @jwt_required()
    @blp.response(200, EnvironmentSchema(many=True))
    def get(self):
        return EnvironmentModel.query.order_by(EnvironmentModel.id).all()

    @jwt_required()
    @blp.arguments(EnvironmentSchema)
    @blp.response(201, EnvironmentSchema)
    def post(self, env_data):
        env = EnvironmentModel(**env_data)
        try:
            db.session.add(env)
            db.session.commit()
        except IntegrityError:
            db.session.rollback()
            abort(409, message="An environment with that name already exists.")
        except SQLAlchemyError:
            db.session.rollback()
            abort(500, message="An error occurred creating the environment.")
        return env
