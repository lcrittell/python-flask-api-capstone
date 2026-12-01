#!/bin/sh
set -e

echo '{"level": "INFO", "logger": "entrypoint", "message": "applying database migrations"}'
flask db upgrade

# Optional bootstrap, useful on hosts without shell access (e.g. Render free tier).
if [ -n "$ADMIN_PASSWORD" ]; then
    flask create-admin
fi
if [ "$SEED_DATA" = "true" ]; then
    flask seed
fi

echo '{"level": "INFO", "logger": "entrypoint", "message": "starting gunicorn"}'
# One worker process keeps Prometheus metrics in a single registry; threads give concurrency.
# PORT is injected by hosting platforms such as Render; 5000 is the local default.
exec gunicorn "app:create_app()" \
    --bind "0.0.0.0:${PORT:-5000}" \
    --workers "${GUNICORN_WORKERS:-1}" \
    --threads "${GUNICORN_THREADS:-4}" \
    --timeout 30 \
    --access-logfile - \
    --error-logfile -
