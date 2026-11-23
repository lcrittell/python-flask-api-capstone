import logging
import os

import click
from flask import Flask, jsonify
from flask_jwt_extended import JWTManager
from flask_migrate import Migrate
from flask_smorest import Api
from passlib.hash import pbkdf2_sha256
from prometheus_client import CollectorRegistry
from prometheus_flask_exporter import PrometheusMetrics

import models
from blocklist import is_token_revoked
from config import Config
from db import db
from extensions import init_redis, limiter
from logging_config import configure_logging, register_request_logging
from resources.asset import blp as AssetBlueprint
from resources.environment import blp as EnvironmentBlueprint
from resources.health_check import blp as HealthCheckBlueprint
from resources.label import blp as LabelBlueprint
from resources.ops import InventoryCollector
from resources.ops import blp as OpsBlueprint
from resources.user import blp as UserBlueprint

logger = logging.getLogger("api")


def create_app(config_class=Config):
    app = Flask(__name__)
    app.config.from_object(config_class)

    configure_logging(app.config["LOG_LEVEL"])

    if not app.config.get("JWT_SECRET_KEY"):
        raise RuntimeError(
            "JWT_SECRET_KEY is not set. Copy .env.example to .env and set a strong secret."
        )

    db.init_app(app)
    Migrate(app, db)
    init_redis(app)
    limiter.init_app(app)
    register_request_logging(app)
    _register_metrics(app)
    _register_jwt(app)
    _register_error_handlers(app)
    _register_cli(app)

    api = Api(app)
    api.register_blueprint(OpsBlueprint)
    api.register_blueprint(UserBlueprint)
    api.register_blueprint(EnvironmentBlueprint)
    api.register_blueprint(AssetBlueprint)
    api.register_blueprint(LabelBlueprint)
    api.register_blueprint(HealthCheckBlueprint)

    logger.info("app.started", extra={"env": app.config["APP_ENV"]})
    return app


def _register_metrics(app):
    # Export metrics even when FLASK_DEBUG=1 (the exporter disables them by default).
    os.environ.setdefault("DEBUG_METRICS", "1")
    registry = CollectorRegistry()  # per-app registry keeps tests isolated
    metrics = PrometheusMetrics(app, registry=registry, path="/metrics", group_by="url_rule")
    metrics.info("inventory_api_info", "Inventory API build info", version=app.config["API_VERSION"])
    registry.register(InventoryCollector(app))


def _register_jwt(app):
    jwt = JWTManager(app)

    @jwt.additional_claims_loader
    def add_claims_to_jwt(identity):
        user = db.session.get(models.UserModel, int(identity))
        return {"is_admin": bool(user and user.is_admin)}

    @jwt.token_in_blocklist_loader
    def check_if_token_in_blocklist(jwt_header, jwt_payload):
        return is_token_revoked(jwt_payload)

    @jwt.expired_token_loader
    def expired_token_callback(jwt_header, jwt_payload):
        return (
            jsonify({"message": "The token has expired.", "error": "token_expired"}),
            401,
        )

    @jwt.invalid_token_loader
    def invalid_token_callback(error):
        return (
            jsonify(
                {"message": "Signature verification failed.", "error": "invalid_token"}
            ),
            401,
        )

    @jwt.unauthorized_loader
    def missing_token_callback(error):
        return (
            jsonify(
                {
                    "description": "Request does not contain an access token.",
                    "error": "authorization_required",
                }
            ),
            401,
        )

    @jwt.needs_fresh_token_loader
    def token_not_fresh_callback(jwt_header, jwt_payload):
        return (
            jsonify(
                {
                    "description": "The token is not fresh.",
                    "error": "fresh_token_required",
                }
            ),
            401,
        )

    @jwt.revoked_token_loader
    def revoked_token_callback(jwt_header, jwt_payload):
        return (
            jsonify(
                {"description": "The token has been revoked.", "error": "token_revoked"}
            ),
            401,
        )


def _register_error_handlers(app):
    @app.errorhandler(429)
    def ratelimit_handler(error):
        return (
            jsonify(
                {
                    "message": f"Rate limit exceeded: {error.description}",
                    "error": "rate_limited",
                }
            ),
            429,
        )


def _register_cli(app):
    @app.cli.command("create-admin")
    @click.option("--username", envvar="ADMIN_USERNAME", required=True)
    @click.option("--password", envvar="ADMIN_PASSWORD", required=True)
    def create_admin(username, password):
        """Create an admin user (or promote an existing one)."""
        user = models.UserModel.query.filter_by(username=username).first()
        if user:
            user.is_admin = True
            click.echo(f"Promoted existing user '{username}' to admin.")
        else:
            if len(password) < 8:
                raise click.BadParameter("Password must be at least 8 characters.")
            user = models.UserModel(
                username=username, password=pbkdf2_sha256.hash(password), is_admin=True
            )
            db.session.add(user)
            click.echo(f"Created admin user '{username}'.")
        db.session.commit()

    @app.cli.command("seed")
    def seed():
        """Load sample environments, assets and labels (idempotent)."""
        sample = {
            "platform": {
                "region": "local-docker",
                "description": "Containers in this docker-compose stack (should be healthy)",
                "assets": [
                    ("web", "127.0.0.1", 5000, "linux"),
                    ("db", "127.0.0.1", 5432, "linux"),
                    ("redis", "127.0.0.1", 6379, "linux"),
                ],
                "labels": ["core", "stateful"],
            },
            "production": {
                "region": "us-east-1",
                "description": "Production workloads (unreachable from the demo, will report unhealthy)",
                "assets": [
                    ("app-01.prod.example.internal", "10.0.1.10", 443, "ubuntu-24.04"),
                    ("app-02.prod.example.internal", "10.0.1.11", 443, "ubuntu-24.04"),
                    ("pg-01.prod.example.internal", "10.0.2.10", 5432, "rhel-9"),
                ],
                "labels": ["web", "database", "pci"],
            },
        }
        for env_name, spec in sample.items():
            env = models.EnvironmentModel.query.filter_by(name=env_name).first()
            if not env:
                env = models.EnvironmentModel(
                    name=env_name, region=spec["region"], description=spec["description"]
                )
                db.session.add(env)
                db.session.flush()
            labels = {}
            for label_name in spec["labels"]:
                label = models.LabelModel.query.filter_by(
                    environment_id=env.id, name=label_name
                ).first() or models.LabelModel(name=label_name, environment_id=env.id)
                db.session.add(label)
                labels[label_name] = label
            for hostname, ip, port, os_name in spec["assets"]:
                if models.AssetModel.query.filter_by(hostname=hostname).first():
                    continue
                asset = models.AssetModel(
                    hostname=hostname,
                    ip_address=ip,
                    port=port,
                    os=os_name,
                    environment_id=env.id,
                )
                asset.labels.append(labels[spec["labels"][0]])
                db.session.add(asset)
        db.session.commit()
        click.echo("Seed data loaded.")
