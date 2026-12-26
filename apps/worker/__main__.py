import random
import time
from datetime import UTC, datetime, timedelta

import psycopg
from psycopg.types.json import Jsonb

from apps.api.access import connect, scoped
from apps.api.accounting import observations
from apps.api.privacy import sample
from apps.worker.delivery import dispatch
from apps.worker.schedule import due
from packages.domain.alerts import maintain


def process(project):
    with scoped(project) as db:
        job = db.execute("""update jobs set lease=gen_random_uuid(), due=now()+interval '30 seconds', attempts=attempts+1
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
        for event in sorted(row[0], key=lambda x: (x["trace"], x["id"])):
            db.execute("select pg_advisory_xact_lock(hashtext(%s))", (event["trace"],))
            if db.execute(
                "select 1 from deletions where trace=%s", (event["trace"],)
            ).fetchone():
                continue
            db.execute(
                """insert into spans(trace,id,revision,data,root_day)
            select trace,%s,%s,%s,(started at time zone 'UTC')::date from trace_registry where trace=%s
            on conflict(project_id,root_day,trace,id) do update set revision=excluded.revision,data=excluded.data
            where spans.revision<excluded.revision and (spans.data->>'status'='running' or excluded.data->>'status'<>'running')""",
                (event["id"], event["revision"], Jsonb(event), event["trace"]),
            )
        db.execute(
            "update jobs set body=null,lease=null where batch=%s and lease=%s", job
        )
    return True


if __name__ == "__main__":
    last = 0.0
    while True:
        try:
            maintenance = time.monotonic() - last >= 60
            with connect() as db:
                if maintenance:
                    db.execute("select prepare_days()")
                projects = db.execute("select id from projects").fetchall()
            busy = False
            for (project,) in projects:
                if maintenance:
                    due(project)
                    with scoped(project) as db:
                        maintain(db)
                    with scoped(project) as db:
                        now = datetime.now(UTC)
                        observations(db, now - timedelta(days=62), now, 60)
                        sample(db, project)
                        db.execute(
                            "delete from jobs where body is null and created<now()-interval '48 hours'"
                        )
                for _ in range(10):
                    if not process(project):
                        break
                    busy = True
                dispatch(project)
            if maintenance:
                last = time.monotonic()
            if not busy:
                time.sleep(0.5)
        except psycopg.Error:
            time.sleep(random.uniform(1, 3))
