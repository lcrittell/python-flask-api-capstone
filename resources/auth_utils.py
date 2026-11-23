"""Authorization helpers shared by the resource modules."""
from functools import wraps

from flask_jwt_extended import get_jwt, get_jwt_identity, verify_jwt_in_request
from flask_smorest import abort

from logging_config import audit


def admin_required(fn):
    """Require a valid access token whose `is_admin` claim is true."""

    @wraps(fn)
    def wrapper(*args, **kwargs):
        verify_jwt_in_request()
        if not get_jwt().get("is_admin"):
            audit("authz.denied", user_id=get_jwt_identity(), reason="admin_required")
            abort(403, message="Admin privilege required.")
        return fn(*args, **kwargs)

    return wrapper


def current_user_id():
    identity = get_jwt_identity()
    return int(identity) if identity is not None else None
