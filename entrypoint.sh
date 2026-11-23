#!/bin/sh
set -e

echo '{"level": "INFO", "logger": "entrypoint", "message": "applying database migrations"}'
flask db upgrade

echo '{"level": "INFO", "logger": "entrypoint", "message": "starting gunicorn"}'
# One worker process keeps Prometheus metrics in a single registry; threads give concurrency.
exec gunicorn "app:create_app()" \
    --bind 0.0.0.0:5000 \
    --workers "${GUNICORN_WORKERS:-1}" \
    --threads "${GUNICORN_THREADS:-4}" \
    --timeout 30 \
    --access-logfile - \
    --error-logfile -
