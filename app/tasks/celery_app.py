"""Celery worker + beat (Docker / production). Beat triggers one scheduler tick per minute.

    celery -A app.tasks.celery_app worker -l info --concurrency 1      (Windows: add --pool=solo)
    celery -A app.tasks.celery_app beat -l info

A Redis lock makes sure only one tick runs at a time, even with several workers; per-task claims in the database
prevent duplicate per-user runs.
"""

import asyncio
import logging
from collections.abc import Awaitable, Callable

from celery import Celery
from celery.signals import after_setup_logger

from app.core.config import get_settings

settings = get_settings()
celery = Celery("joblo", broker=settings.REDIS_URL, backend=settings.REDIS_URL)
celery.conf.update(
    task_acks_late=True, worker_prefetch_multiplier=1, task_time_limit=60 * 60, timezone="UTC",
    beat_schedule={"scheduler-tick": {"task": "joblo.tick", "schedule": 60.0, "options": {"expires": 55}}},
)


@after_setup_logger.connect
def _quiet_http_logs(*_args: object, **_kwargs: object) -> None:
    # One line per HTTP request drowns out the task results.
    logging.getLogger("httpx").setLevel(logging.WARNING)


def run_async[T](work: Callable[..., Awaitable[T]]) -> T:
    """Run async work in a fresh event loop with its own engine.

    Each Celery task gets a new event loop (asyncio.run). Pooled asyncpg connections are bound to the loop that
    opened them, so sharing the app's cached engine across tasks would break from the second task on. A per-task
    engine without pooling, disposed inside the same loop, avoids that.
    """
    from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
    from sqlalchemy.pool import NullPool

    async def _main() -> T:
        engine = create_async_engine(settings.DATABASE_URL, poolclass=NullPool)
        try:
            return await work(async_sessionmaker(engine, expire_on_commit=False))
        finally:
            await engine.dispose()

    return asyncio.run(_main())


@celery.task(name="joblo.tick")
def tick_task() -> int:
    import redis

    from app.scheduler.service import tick

    client = redis.Redis.from_url(settings.REDIS_URL)
    lock = client.lock("joblo:scheduler-tick", timeout=60 * 60, blocking=False)
    if not lock.acquire(blocking=False):
        return 0  # previous tick still running
    try:
        return len(run_async(tick))
    finally:
        try:
            lock.release()
        except Exception:  # noqa: BLE001 - lock expired
            pass


@celery.task(name="joblo.run_user_task")
def run_user_task(user_id: str, task: str) -> dict:
    import uuid

    from app.scheduler.service import run_task

    return run_async(lambda factory: run_task(factory, uuid.UUID(user_id), task))
