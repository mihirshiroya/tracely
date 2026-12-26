from datetime import UTC, datetime, timedelta
from uuid import uuid5

from apps.api.access import scoped
from apps.api.experiments import Experiment, enqueue


def due(project, now=None):
    """Coalesce missed ticks and atomically advance the cursor with each run."""
    now = now or datetime.now(UTC)
    with scoped(project) as db:
        rows = db.execute(
            """select id,config,next_run,interval_hours from schedules
            where enabled and next_run<=%s order by next_run limit 20 for update skip locked""",
            (now,),
        ).fetchall()
        for uid, config, tick, hours in rows:
            db.execute("select pg_advisory_xact_lock(7,hashtext(%s))", (project,))
            if not db.execute(
                "select 1 from snapshots where id=%s and manifest ? 'cases'",
                (config["snapshot"],),
            ).fetchone():
                db.execute("update schedules set enabled=false where id=%s", (uid,))
                continue
            interval = timedelta(hours=hours)
            trigger = uuid5(uid, tick.astimezone(UTC).isoformat())
            run = enqueue(db, Experiment.model_validate(config), trigger, schedule=uid)
            next_run = tick + interval * (1 + (now - tick) // interval)
            db.execute(
                "update schedules set next_run=%s,last_run=%s where id=%s",
                (next_run, run["id"], uid),
            )
