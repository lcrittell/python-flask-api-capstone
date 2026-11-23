"""
RQ background worker entrypoint.

    python worker.py

Runs as its own container in docker-compose. It listens on the
"healthchecks" queue in Redis and executes tasks.healthcheck.run_health_check.
The scheduler is enabled so failed jobs can be retried with back-off.

Note: RQ needs fork(), so run the worker on Linux/macOS or in Docker (not
natively on Windows).
"""
import logging

from rq import Worker

import tasks.healthcheck as healthcheck_tasks
from app import create_app

logger = logging.getLogger("worker")


def main():
    app = create_app()
    # Share one app with the forked job processes (they inherit it).
    healthcheck_tasks._worker_app = app

    # Route RQ's own logs through our JSON handler instead of its plain one.
    root_handler = logging.getLogger().handlers[0]
    rq_logger = logging.getLogger("rq.worker")
    rq_logger.addHandler(root_handler)
    rq_logger.propagate = False

    queue = app.extensions["rq_queue"]
    logger.info("worker.starting", extra={"queue": queue.name})
    Worker([queue], connection=queue.connection).work(
        with_scheduler=True, logging_level=app.config["LOG_LEVEL"]
    )


if __name__ == "__main__":
    main()
