from flask import current_app
from flask.views import MethodView
from flask_jwt_extended import (
    create_access_token,
    create_refresh_token,
    get_jwt,
    get_jwt_identity,
    jwt_required,
)
from flask_smorest import Blueprint, abort
from passlib.hash import pbkdf2_sha256

from blocklist import revoke_token
from db import db
from extensions import limiter
from logging_config import audit
from models import UserModel
from resources.auth_utils import admin_required, current_user_id
from schemas import LoginSchema, MessageSchema, TokenSchema, UserSchema

blp = Blueprint("Users", "users", description="Authentication and user management")


def _auth_rate_limit():
    return current_app.config["AUTH_RATE_LIMIT"]


@blp.route("/register")
class UserRegister(MethodView):
    decorators = [limiter.limit(_auth_rate_limit)]

    @blp.arguments(UserSchema)
    @blp.response(201, MessageSchema)
    @blp.alt_response(409, description="Username already taken.")
    def post(self, user_data):
        if UserModel.query.filter(UserModel.username == user_data["username"]).first():
            abort(409, message="A user with that username already exists.")

        user = UserModel(
            username=user_data["username"],
            password=pbkdf2_sha256.hash(user_data["password"]),
        )
        db.session.add(user)
        db.session.commit()
        audit("auth.register", user_id=user.id, username=user.username)
        return {"message": "User created successfully."}


@blp.route("/login")
class UserLogin(MethodView):
    decorators = [limiter.limit(_auth_rate_limit)]

    @blp.arguments(LoginSchema)
    @blp.response(200, TokenSchema)
    @blp.alt_response(401, description="Invalid credentials.")
    def post(self, user_data):
        user = UserModel.query.filter(
            UserModel.username == user_data["username"]
        ).first()

        if user and pbkdf2_sha256.verify(user_data["password"], user.password):
            audit("auth.login.success", user_id=user.id, username=user.username)
            return {
                "access_token": create_access_token(identity=str(user.id), fresh=True),
                "refresh_token": create_refresh_token(identity=str(user.id)),
            }

        audit("auth.login.failure", username=user_data["username"])
        abort(401, message="Invalid credentials.")


@blp.route("/logout")
class UserLogout(MethodView):
    @jwt_required()
    @blp.response(200, MessageSchema)
    def post(self):
        """Revoke the current access token."""
        revoke_token(get_jwt())
        audit("auth.logout", user_id=current_user_id(), token_type="access")
        return {"message": "Successfully logged out."}


@blp.route("/logout/refresh")
class UserLogoutRefresh(MethodView):
    @jwt_required(refresh=True)
    @blp.response(200, MessageSchema)
    def post(self):
        """Revoke a refresh token (send the refresh token as the Bearer token)."""
        revoke_token(get_jwt())
        audit("auth.logout", user_id=current_user_id(), token_type="refresh")
        return {"message": "Refresh token revoked."}


@blp.route("/refresh")
class TokenRefresh(MethodView):
    @jwt_required(refresh=True)
    @blp.response(200, TokenSchema)
    def post(self):
        """Exchange a refresh token for a new (non-fresh) access token.

        Refresh tokens are single-use: the presented token is revoked and a new
        one is returned (refresh-token rotation).
        """
        identity = get_jwt_identity()
        revoke_token(get_jwt())
        audit("auth.refresh", user_id=identity)
        return {
            "access_token": create_access_token(identity=identity, fresh=False),
            "refresh_token": create_refresh_token(identity=identity),
        }


@blp.route("/me")
class Me(MethodView):
    @jwt_required()
    @blp.response(200, UserSchema)
    def get(self):
        """Return the user that owns the presented token."""
        return db.get_or_404(UserModel, current_user_id())


@blp.route("/user")
class UserList(MethodView):
    @admin_required
    @blp.response(200, UserSchema(many=True))
    def get(self):
        return UserModel.query.order_by(UserModel.id).all()


@blp.route("/user/<int:user_id>")
class User(MethodView):
    """User administration. Admin only."""

    @admin_required
    @blp.response(200, UserSchema)
    def get(self, user_id):
        return db.get_or_404(UserModel, user_id)

    @admin_required
    @blp.response(200, MessageSchema)
    def delete(self, user_id):
        if user_id == current_user_id():
            abort(400, message="Admins cannot delete their own account.")
        user = db.get_or_404(UserModel, user_id)
        db.session.delete(user)
        db.session.commit()
        audit("user.deleted", user_id=current_user_id(), target_user_id=user_id)
        return {"message": "User deleted."}
