import logging
import random
import time
from datetime import UTC, datetime, timedelta
from threading import Thread

import psycopg
from psycopg.types.json import Jsonb

from apps.api.access import connect, scoped
from apps.api.accounting import observations
from apps.api.privacy import sample
from apps.worker.delivery import dispatch
from apps.worker.schedule import due
from packages.domain.alerts import maintain

logger = logging.getLogger(__name__)


def process(project):
    with scoped(project) as db:
        job = db.execute("""update jobs set lease=gen_random_uuid(), due=now()+(30+random()*5)*interval '1 second', attempts=attempts+1
        where batch=(select batch from jobs where body is not null and due<=now() and attempts<5 order by due for update skip locked limit 1)
        returning batch,lease""").fetchone()
    if not job:
        return False
    with scoped(project) as db:
        row = db.execute(
            "select body from jobs where batch=%s and lease=%s and due>now() for update",
            job,
        ).fetchone()
        if not row:
            return False
        events = sorted(row[0], key=lambda x: (x["trace"], x["id"]))
        traces = sorted({e["trace"] for e in events})
        db.execute(
            "select pg_advisory_xact_lock(hashtext(t)) from unnest(%s::text[]) t order by t",
            (traces,),
        )
        deleted = {
            str(r[0])
            for r in db.execute(
                "select trace from deletions where trace=any(%s::uuid[])", (traces,)
            )
        }
        with db.cursor() as cur:
            cur.executemany(
                """insert into spans(trace,id,revision,data,root_day)
            select trace,%s,%s,%s,(started at time zone 'UTC')::date from trace_registry where trace=%s
            on conflict(project_id,root_day,trace,id) do update set revision=excluded.revision,data=excluded.data,updated_at=now()
            where spans.revision<excluded.revision and (spans.data->>'status'='running' or excluded.data->>'status'<>'running')""",
                [
                    (
                        e["id"],
                        e["revision"],
                        Jsonb({k: v for k, v in e.items() if k != "content"}),
                        e["trace"],
                    )
                    for e in events
                    if e["trace"] not in deleted
                ],
            )
        db.execute(
            "update jobs set body=null,lease=null where batch=%s and lease=%s", job
        )
    return True


def housekeeping():
    while True:
        start = time.monotonic()
        try:
            with connect() as db:
                db.execute("select prepare_days()")
                projects = db.execute("select id from projects").fetchall()
            for (project,) in projects:
                try:
                    due(project)
                    with scoped(project) as db:
                        db.execute("set local statement_timeout='10s'")
                        maintain(db)
                    with scoped(project) as db:
                        db.execute("set local statement_timeout='10s'")
                        now = datetime.now(UTC)
                        observations(
                            db,
                            now - timedelta(days=62),
                            now.replace(second=0, microsecond=0),
                            60,
                        )
                    with scoped(project) as db:
                        sample(db, project)
                        db.execute(
                            "delete from jobs where body is null and created<now()-interval '48 hours'"
                        )
                except Exception as exc:  # noqa: BLE001 - isolate each tenant without logging content
                    logger.error("Project maintenance failed (%s)", type(exc).__name__)
        except psycopg.Error:
            logger.error("Maintenance database unavailable")
        time.sleep(max(1, 60 - (time.monotonic() - start)))


if __name__ == "__main__":
    Thread(target=housekeeping, daemon=True).start()
    while True:
        try:
            with connect() as db:
                projects = db.execute("select id from projects").fetchall()
            busy = False
            for (project,) in projects:
                for _ in range(10):
                    if not process(project):
                        break
                    busy = True
                dispatch(project)
            if not busy:
                time.sleep(0.1)
        except psycopg.Error:
            time.sleep(random.uniform(1, 3))
