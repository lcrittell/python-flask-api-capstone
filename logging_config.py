"""
Structured (JSON) logging, request correlation IDs and per-request access logs.

Every log line is a JSON object on stdout, which is what container log
collectors (docker logs, Loki, CloudWatch, ELK...) expect.
"""
import logging
import sys
import time
import uuid

from flask import g, has_request_context, request

try:  # python-json-logger >= 3
    from pythonjsonlogger.json import JsonFormatter
except ImportError:  # pragma: no cover - older versions
    from pythonjsonlogger.jsonlogger import JsonFormatter

audit_logger = logging.getLogger("audit")
request_logger = logging.getLogger("api.request")


class RequestContextFilter(logging.Filter):
    """Attach the current request id (if any) to every log record."""

    def filter(self, record):
        record.request_id = getattr(g, "request_id", None) if has_request_context() else None
        return True


def configure_logging(level="INFO"):
    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(
        JsonFormatter(
            "%(asctime)s %(levelname)s %(name)s %(message)s %(request_id)s",
            rename_fields={"asctime": "timestamp", "levelname": "level", "name": "logger"},
        )
    )
    handler.addFilter(RequestContextFilter())

    root = logging.getLogger()
    root.handlers = [handler]
    root.setLevel(level)
    # Gunicorn's own access log duplicates ours; keep werkzeug quiet too.
    logging.getLogger("werkzeug").setLevel(logging.WARNING)


def register_request_logging(app):
    @app.before_request
    def _start_request():
        g.request_id = request.headers.get("X-Request-ID") or str(uuid.uuid4())
        g.request_start = time.perf_counter()

    @app.after_request
    def _log_request(response):
        duration_ms = round((time.perf_counter() - g.get("request_start", time.perf_counter())) * 1000, 2)
        response.headers["X-Request-ID"] = g.get("request_id", "")
        if request.path != "/metrics":  # avoid noise from Prometheus scrapes
            request_logger.info(
                "request",
                extra={
                    "method": request.method,
                    "path": request.path,
                    "status": response.status_code,
                    "duration_ms": duration_ms,
                    "user_id": _current_user_id(),
                    "remote_addr": request.remote_addr,
                },
            )
        return response


def _current_user_id():
    # Populated by flask-jwt-extended once a protected endpoint verified a token.
    jwt_data = g.get("_jwt_extended_jwt") or {}
    return jwt_data.get("sub")


def audit(event, **fields):
    """Security-relevant events. Never pass passwords or tokens here."""
    audit_logger.info(event, extra={"event": event, **fields})
