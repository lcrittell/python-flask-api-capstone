"""
Shared extension objects: Redis connection, RQ job queue and rate limiter.

Redis backs three things in this service:
  * the JWT revocation blocklist (survives restarts, shared across processes)
  * the RQ background job queue
  * Flask-Limiter counters for the auth endpoints
"""
from flask import current_app
from flask_limiter import Limiter
from flask_limiter.util import get_remote_address
from redis import Redis
from rq import Queue

limiter = Limiter(key_func=get_remote_address)


def init_redis(app):
    url = app.config["REDIS_URL"]
    if url.startswith("fakeredis://"):
        import fakeredis

        conn = fakeredis.FakeRedis()
    else:
        conn = Redis.from_url(url)

    app.extensions["redis"] = conn
    app.extensions["rq_queue"] = Queue(
        app.config["RQ_QUEUE_NAME"],
        connection=conn,
        is_async=app.config["RQ_ASYNC"],
    )


def get_redis():
    return current_app.extensions["redis"]


def get_queue():
    return current_app.extensions["rq_queue"]
