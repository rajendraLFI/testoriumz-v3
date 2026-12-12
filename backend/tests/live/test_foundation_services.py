import datetime as dt
import functools

import pytest

from testoriumz.config import Settings
from testoriumz.db.session import make_engine, make_sessionmaker
from testoriumz.errors import ConflictError
from testoriumz.ids import new_id
from testoriumz.jobs.celery_app import demo_job, run_job, sweep_stuck
from testoriumz.jobs.models import SqlJobStore
from testoriumz.storage.s3 import ObjectStore

pytestmark = pytest.mark.live


def test_put_once_against_the_object_store(live_settings: Settings) -> None:
    store = ObjectStore.from_settings(live_settings)
    store.ensure_bucket()
    key = f"live-tests/{new_id()}.txt"
    store.put_once(key, b"first")
    with pytest.raises(ConflictError):
        store.put_once(key, b"second")
    assert store.get(key) == b"first" and store.exists(key)


def test_list_keys_against_the_object_store(live_settings: Settings) -> None:
    store = ObjectStore.from_settings(live_settings)
    store.ensure_bucket()
    prefix = f"live-tests/{new_id()}/"
    for name in ("b.txt", "a.txt", "sub/c.txt"):
        store.put(prefix + name, b"x")
    assert store.list_keys(prefix) == [prefix + "a.txt", prefix + "b.txt", prefix + "sub/c.txt"]


@pytest.mark.usefixtures("migrated_database")
async def test_job_round_trip_in_postgres(live_settings: Settings) -> None:
    engine = make_engine(live_settings, null_pool=True)
    store = SqlJobStore(make_sessionmaker(engine))
    try:
        now = dt.datetime.now(dt.UTC)
        ok = await store.create(
            tenant_id="t1", project_id="p1", kind="demo", created_by="u1", now=now
        )
        demo = functools.partial(demo_job, steps=2, fail=False, step_seconds=0)
        assert await run_job(store, ok.id, demo, heartbeat_every=60) == "succeeded"
        snap = await store.get_scoped(ok.id, "t1", "p1")
        assert snap is not None and snap.progress == {"step": 2, "total": 2}
        assert await store.get_scoped(ok.id, "t2", "p1") is None

        bad = await store.create(
            tenant_id="t1", project_id="p1", kind="demo", created_by="u1", now=now
        )
        failing = functools.partial(demo_job, steps=1, fail=True, step_seconds=0)
        assert await run_job(store, bad.id, failing, heartbeat_every=60) == "failed"

        stuck = await store.create(
            tenant_id="t1", project_id="p1", kind="demo", created_by="u1", now=now
        )
        await store.transition(stuck.id, "queued", "running", now=now - dt.timedelta(hours=1))
        assert await sweep_stuck(store, now=now, stale_after=dt.timedelta(minutes=10)) == [stuck.id]
    finally:
        await engine.dispose()
