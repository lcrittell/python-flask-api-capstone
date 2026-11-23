# Infrastructure Inventory & Health-Check API

A Python REST API for keeping an inventory of infrastructure **environments**, the **assets** (hosts and service endpoints) in them, and the **labels** that group them. It runs **asynchronous health checks** against those assets on a background worker.

Built with Flask, Flask-Smorest (OpenAPI/Swagger), SQLAlchemy + Alembic, JWT auth, PostgreSQL, Redis and RQ. It ships as a Docker Compose stack with structured logging, health probes and Prometheus metrics.

## Architecture

```mermaid
flowchart LR
    client[Client / Postman / smoke test] -->|HTTPS + JWT| web
    subgraph compose[docker compose]
        web[web<br/>Flask + gunicorn] -->|SQL| db[(PostgreSQL)]
        web -->|enqueue job<br/>blocklist, rate limits| redis[(Redis)]
        worker[worker<br/>RQ] -->|dequeue| redis
        worker -->|write results| db
        worker -->|TCP probe| targets[Assets]
    end
    prom[Prometheus] -.->|scrape /metrics| web
```

| Service | Role |
|---|---|
| `web` | REST API. It runs `flask db upgrade` on start and then gunicorn. Its healthcheck calls `/health`. |
| `worker` | RQ worker. It consumes the `healthchecks` queue, probes assets and records results. |
| `db` | PostgreSQL 16, which holds the system-of-record data. |
| `redis` | Redis 7, which holds the job queue, the JWT revocation list and the rate-limit counters. |

## Domain model

```
Environment 1───* Asset *───* Label        (labels are scoped to an environment)
                  Asset 1───* HealthCheck  (queued → running → succeeded | failed)
User (is_admin)
```

## Quick start (Docker)

```bash
cp .env.example .env          # then set JWT_SECRET_KEY, POSTGRES_PASSWORD, ADMIN_PASSWORD
docker compose up --build -d
docker compose ps             # all four services should show (healthy)

docker compose exec web flask create-admin   # uses ADMIN_USERNAME / ADMIN_PASSWORD
docker compose exec web flask seed           # sample environments, assets, labels

python scripts/smoke_test.py http://localhost:5005
```

* Swagger UI: <http://localhost:5005/swagger-ui>
* Set `API_PORT` in `.env` to publish on a port other than 5005.
* For development with live reload, run `docker compose -f docker-compose.yml -f docker-compose.dev.yml up --build`.

## Local development (no Docker)

```bash
python -m venv .venv && .venv/Scripts/activate        # source .venv/bin/activate on Linux/macOS
pip install -r requirements-dev.txt
# In .env: DATABASE_URL=sqlite:///data.db and JWT_SECRET_KEY=<anything long>
flask db upgrade && flask create-admin && flask seed
flask run
pytest -q
```

The RQ worker needs `fork()`, so run it in Docker, on Linux or on macOS. The test suite runs jobs synchronously (`RQ_ASYNC=False`) and uses fakeredis, so it needs no Redis.

## Endpoints

| Method | Path | Auth | Notes |
|---|---|---|---|
| GET | `/health` | public | liveness |
| GET | `/ready` | public | readiness: DB + Redis, returns 503 if either is down |
| GET | `/metrics` | public | Prometheus metrics |
| POST | `/register`, `/login` | public | rate-limited (5/min/IP by default) |
| POST | `/refresh` | refresh token | rotates the refresh token, which is single-use |
| POST | `/logout`, `/logout/refresh` | access / refresh | revokes the token in Redis |
| GET | `/me` | user | current user and role |
| GET/POST | `/environment` | user | |
| GET / DELETE | `/environment/<id>` | user / **admin** | delete cascades to the environment's assets and labels |
| GET/POST | `/environment/<id>/label` | user | |
| GET/POST | `/asset` | user / **fresh** token | `?status=`, `?environment_id=`, `?hostname=` filters |
| GET / PUT / DELETE | `/asset/<id>` | user / user / **admin** | PUT is a partial update |
| POST/DELETE | `/asset/<id>/label/<label_id>` | user | link or unlink |
| GET / DELETE | `/label/<id>` | user / **admin** | |
| POST | `/asset/<id>/healthcheck` | user | **202 Accepted**; queues a background job |
| POST | `/environment/<id>/healthcheck` | user | fans a check out to every asset in the environment |
| GET | `/asset/<id>/healthcheck` | user | check history |
| GET | `/healthcheck/<id>` | user | poll for the result |
| GET / GET / DELETE | `/user`, `/user/<id>` | **admin** | |

## Security controls

* **JWT access and refresh tokens.** Access tokens last 15 minutes and refresh tokens 7 days. Refresh tokens rotate on use.
* **Fresh-token requirement** for registering assets. A token from `/refresh` is not fresh.
* **Role-based authorization.** The `is_admin` claim comes from the database and gates deletes and user administration.
* **Revocation list in Redis** with a TTL matching each token's expiry. It is shared by all workers and survives restarts.
* **Rate limiting** on `/login` and `/register`, backed by Redis.
* **Input validation** with marshmallow: IP address format, port range, name lengths and a minimum password length. Invalid input returns 422 with field errors.
* Passwords are hashed with PBKDF2-SHA256.
* Secrets come only from the environment: no hard-coded keys, and `.env` is git-ignored. The app refuses to start without `JWT_SECRET_KEY`.
* The container runs as a non-root user. Audit logs never contain passwords or tokens.

## Logging and monitoring

* **Structured JSON logs** go to stdout from both `web` and `worker` (`docker compose logs -f web worker`).
* Every request gets an **`X-Request-ID`**, either taken from the incoming header or generated. It is echoed in the response and attached to every log line.
* **Access log entry** per request: method, path, status, duration_ms, user_id.
* **Audit events** (logger `audit`): login success and failure, register, logout, refresh, authorization denials, admin deletes and health-check requests.
* **Worker lifecycle logs**: `healthcheck.enqueued`, `healthcheck.started` and `healthcheck.finished`, with latency and target.
* **Prometheus `/metrics`**: `flask_http_request_total` and `flask_http_request_duration_seconds` by endpoint and status. Two custom gauges are evaluated at scrape time: `inventory_assets{status=...}` and `healthcheck_queue_depth`.
* **Probes**: `/health` for liveness (also the Docker `HEALTHCHECK`) and `/ready` for readiness. The worker's container healthcheck verifies that it is registered with Redis.

## Database migrations

Migrations live in `migrations/versions/` and are managed by Flask-Migrate (Alembic):

| Revision | Change |
|---|---|
| `0001_initial` | users, environments, assets, labels, asset_labels |
| `0002_health_checks` | `health_checks` table and `assets.last_checked_at` |

```bash
flask db history                 # show the chain
flask db current                 # show the applied revision
flask db downgrade               # roll back one revision
flask db upgrade                 # apply pending revisions (also done by the web container on start)
flask db migrate -m "message"    # autogenerate a new revision after changing models
```

## Capstone demo script

| Requirement | What to show |
|---|---|
| **Functional REST API** | Swagger UI at `/swagger-ui`. Use the Postman collection in `postman/` to create an environment, assets and labels, link a label, filter `/asset?status=unhealthy`, and show validation errors (bad IP or port gives 422). |
| **Secure authentication and authorization** | `/register` → `/login`. Call `/asset` without a token (401). Refresh, then try to create an asset with the non-fresh token (401 `fresh_token_required`). Try a DELETE as a normal user (403), then as the admin (200). Call `/logout` and reuse the token (401 `token_revoked`), then run `docker compose restart web` and show the token is still revoked. Hit `/login` more than 5 times in a minute (429). |
| **Database integration and migrations** | `docker compose exec web flask db history`, then `flask db downgrade` and `flask db upgrade`. Show `docker compose logs web` applying the migrations at start-up. Run `flask seed`. Use `docker compose exec db psql -U inventory -c '\dt'`. |
| **Background worker** | `POST /environment/<id>/healthcheck` returns 202 immediately. Show `docker compose logs -f worker` processing the jobs. Poll `GET /healthcheck/<id>`: the `platform` assets come back healthy and the `production` (unreachable) assets come back unhealthy. Stop the worker and queue a job: it stays `queued` and `healthcheck_queue_depth` rises. Start the worker again and the job drains. |
| **Deployment and operational validation** | Run `docker compose up --build -d` and `docker compose ps`, where all four services are healthy. Then `python scripts/smoke_test.py` runs readiness, auth, CRUD, worker, revocation and metrics checks and exits non-zero on failure, so it is ready to use as a CI gate. Run `pytest -q` for the unit and integration suite. |
| **Logging and monitoring** | `docker compose logs web` shows JSON lines with matching `request_id`s and the audit events. `curl /metrics` shows the request counters and inventory gauges. Run `docker compose stop redis` and `/ready` returns 503 with `"redis": "error"`. |

## Project layout

```
app.py               application factory, JWT callbacks, CLI (seed, create-admin), metrics
config.py            environment-driven configuration (Config, TestConfig)
extensions.py        Redis connection, RQ queue, rate limiter
logging_config.py    JSON logging, request IDs, access and audit logs
blocklist.py         Redis-backed JWT revocation
worker.py            RQ worker entrypoint
tasks/healthcheck.py background job: TCP probe, result recording, enqueue helper
models/              SQLAlchemy models
resources/           Flask-Smorest blueprints (environment, asset, label, health_check, user, ops)
schemas.py           marshmallow request and response schemas
migrations/          Alembic migrations
tests/               pytest suite
scripts/smoke_test.py post-deployment validation
```
