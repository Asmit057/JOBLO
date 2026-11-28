"""Background scheduler: due-ness, pause, duplicate protection, failure isolation, daily-summary timing."""

import asyncio
import uuid
from datetime import UTC, datetime, timedelta

from httpx import AsyncClient
from sqlalchemy import select, update

from app.database.models import SchedulerState
from app.scheduler import service as sched
from tests.conftest import API, register_and_login

# 10:00 in India
NOON_IST = datetime(2026, 11, 28, 4, 30, tzinfo=UTC)


def fake_funcs(log: list, fail_for: set | None = None, delay: float = 0) -> dict:
    """Stand-ins for the real tasks: record (user, task), optionally fail or take time."""
    return {t: _fn(log, t, fail_for, delay) for t in sched.TASKS}


def _fn(log, task, fail_for, delay):  # noqa: ANN001, ANN202
    async def fn(session_factory, user_id):  # noqa: ANN001
        if delay:
            await asyncio.sleep(delay)
        if fail_for and (user_id, task) in fail_for:
            raise RuntimeError("boom")
        log.append((user_id, task))
        return f"{task} ok"
    return fn


async def me(client: AsyncClient, headers: dict[str, str]) -> uuid.UUID:
    return uuid.UUID((await client.get(f"{API}/users/me", headers=headers)).json()["id"])


async def test_tick_runs_due_tasks_once(client: AsyncClient, auth_headers: dict[str, str], session_factory) -> None:  # noqa: ANN001
    uid = await me(client, auth_headers)
    log: list = []
    ran = await sched.tick(session_factory, now=NOON_IST, funcs=fake_funcs(log))
    assert {t for _, t in log} == {"discovery", "apply", "daily_summary"}  # no inbox connected -> no inbox scan
    assert all(r["status"] == "OK" for r in ran)
    log.clear()
    await sched.tick(session_factory, now=NOON_IST + timedelta(minutes=5), funcs=fake_funcs(log))
    assert log == []  # nothing is due again yet
    await sched.tick(session_factory, now=NOON_IST + timedelta(hours=3), funcs=fake_funcs(log))
    assert sorted(t for _, t in log) == ["apply", "discovery"]  # summary already sent today
    assert all(u == uid for u, _ in log)


async def test_pause_and_daily_summary_timing(client: AsyncClient, auth_headers: dict[str, str],
                                              session_factory) -> None:  # noqa: ANN001
    await client.post(f"{API}/settings/automation/pause", headers=auth_headers)
    early = datetime(2026, 11, 28, 1, 0, tzinfo=UTC)  # 06:30 in India: before the 08:00 summary
    log: list = []
    await sched.tick(session_factory, now=early, funcs=fake_funcs(log))
    assert log == []
    await sched.tick(session_factory, now=NOON_IST, funcs=fake_funcs(log))
    assert [t for _, t in log] == ["daily_summary"]  # discovery/apply wait while paused

    overview = (await client.get(f"{API}/automation/schedule", headers=auth_headers)).json()
    states = {o["task"]: o for o in overview}
    assert states["discovery"]["state"] == "automation paused" and states["inbox"]["state"] == "no inbox connected"
    assert states["daily_summary"]["last_status"] == "OK"


async def test_claims_prevent_duplicates_and_failures_are_isolated(client: AsyncClient, auth_headers: dict[str, str],
                                                                   session_factory) -> None:  # noqa: ANN001
    alice = await me(client, auth_headers)
    bob_headers = await register_and_login(client, email="bob@example.com", full_name="Bob")
    bob = await me(client, bob_headers)

    log: list = []
    slow = fake_funcs(log, delay=0.3)
    a, b = await asyncio.gather(sched.run_task(session_factory, alice, "discovery", funcs=slow),
                                sched.run_task(session_factory, alice, "discovery", funcs=slow))
    assert sorted([a["status"], b["status"]]) == ["OK", "SKIPPED"] and len(log) == 1

    log.clear()
    ran = await sched.tick(session_factory, now=NOON_IST + timedelta(days=1),
                           funcs=fake_funcs(log, fail_for={(alice, "apply")}))
    failed = [r for r in ran if r["status"] == "FAILED"]
    assert len(failed) == 1 and failed[0]["user_id"] == str(alice) and "boom" in failed[0]["message"]
    assert (bob, "apply") in log  # Bob's tasks still ran

    # A crashed run's claim goes stale and can be taken over.
    async with session_factory() as s:
        await s.execute(update(SchedulerState).where(SchedulerState.user_id == alice,
                                                     SchedulerState.task == "inbox")
                        .values(running_since=datetime.now(UTC) - timedelta(hours=3)))
        await s.commit()
        if await s.scalar(select(SchedulerState).where(SchedulerState.user_id == alice,
                                                       SchedulerState.task == "inbox")) is None:
            s.add(SchedulerState(user_id=alice, task="inbox", running_since=datetime.now(UTC) - timedelta(hours=3)))
            await s.commit()
    r = await sched.run_task(session_factory, alice, "inbox", funcs=fake_funcs(log))
    assert r["status"] == "OK"


async def test_run_now_endpoint(client: AsyncClient, auth_headers: dict[str, str]) -> None:
    r = await client.post(f"{API}/automation/schedule/daily_summary/run-now", headers=auth_headers)
    assert r.status_code == 200 and r.json()["status"] == "OK" and r.json()["message"] == "summary created"
    assert (await client.post(f"{API}/automation/schedule/bogus/run-now", headers=auth_headers)).status_code == 404


def test_celery_tasks_survive_consecutive_event_loops() -> None:
    """Each Celery task runs in its own event loop; the second one must not reuse the first loop's connections."""
    from sqlalchemy import text

    from app.tasks.celery_app import run_async

    async def ping(factory):  # noqa: ANN001, ANN202
        async with factory() as db:
            return (await db.execute(text("SELECT 1"))).scalar()

    assert run_async(ping) == 1
    assert run_async(ping) == 1
