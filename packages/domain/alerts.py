def transition(current, windows, minimum=50, threshold=5):
    if len(windows) != 2 or any(total < minimum for total, errors in windows):
        return current
    bad = [errors * 100 > threshold * total for total, errors in windows]
    if all(bad):
        return "open"
    if not any(bad):
        return "resolved"
    return current


def maintain(db):
    db.execute("delete from event_receipts where created<now()-interval '48 hours'")
    db.execute("delete from payloads where expires<=now()")
    days, minimum, threshold, stale, backlog = db.execute(
        "select metadata_days,min_requests,error_percent,stale_minutes,backlog_seconds from settings"
    ).fetchone() or (30, 50, 5, 60, 300)
    db.execute(
        "delete from spans using trace_registry r where spans.trace=r.trace and r.started<now()-%s*interval '1 day'",
        (days,),
    )
    db.execute(
        "delete from trace_registry where started<now()-%s*interval '1 day'", (days,)
    )
    db.execute(
        """update spans set updated_at=now(), data=jsonb_set(data,'{status}','"incomplete"') where id=trace and data->>'status'='running' and updated_at<now()-%s*interval '1 minute'""",
        (stale,),
    )
    db.execute("delete from spans where created<now()-interval '30 days'")
    db.execute("set local enable_nestloop=off")
    windows = db.execute("""select count(*),count(*) filter(where data->>'status'='error') from spans join trace_registry using(trace,project_id)
    where started>=date_trunc('minute',now())-interval '10 minutes' and started<date_trunc('minute',now())
    and id=trace and root_day>=(now() at time zone 'UTC')::date-1 and data->>'status' in ('success','error')
    group by started>=date_trunc('minute',now())-interval '5 minutes'""").fetchall()
    db.execute("set local enable_nestloop=default")
    evaluate_rules(db, minimum)
    backlog_state = db.execute(
        """select case when exists(select 1 from jobs where body is not null and created<now()-%s*interval '1 second')
    then 'open' else 'resolved' end""",
        (backlog,),
    ).fetchone()[0]
    previous = db.execute(
        "select state from incidents where signal='queue_age' order by observed desc limit 1"
    ).fetchone()
    if (
        backlog_state != (previous[0] if previous else "resolved")
        and db.execute(
            "insert into incidents(signal,state,observed) values('queue_age',%s,date_trunc('minute',now())) on conflict do nothing returning state",
            (backlog_state,),
        ).fetchone()
    ):
        enqueue(db, "queue_age " + backlog_state)
    row = db.execute(
        "select state from incidents where signal='error_rate' order by observed desc limit 1"
    ).fetchone()
    state = row[0] if row else "resolved"
    next_state = transition(state, windows, minimum, threshold)
    if next_state != state:
        db.execute(
            "insert into incidents(observed,state) values(date_trunc('minute',now()),%s) on conflict do nothing",
            (next_state,),
        )
        enqueue(db, next_state)


def enqueue(db, state):
    import os

    project = db.execute("select current_setting('app.project')").fetchone()[0]
    if (
        state != "test"
        and db.execute(
            """select 1 from deliveries where state=%s and observed>now()-
        coalesce((select cooldown_minutes from settings),5)*interval '1 minute' limit 1""",
            (state,),
        ).fetchone()
    ):
        return
    channels = ["local"]
    if os.getenv("ALERT_PROJECT") == project:
        if os.getenv("ALERT_WEBHOOK"):
            channels.append("webhook")
        if os.getenv("SMTP_HOST"):
            channels.append("email")
    for channel in channels:
        db.execute(
            """insert into deliveries(observed,state,channel) values(date_trunc('minute',now()),%s,%s)
          on conflict do nothing""",
            (state, channel),
        )


def evaluate_rules(db, minimum):
    from decimal import Decimal
    from math import ceil

    from packages.domain.metrics import prices_at, rate_history, reconcile

    limits = db.execute(
        "select latency_ms,tool_error_percent,cost_usd from settings"
    ).fetchone()
    if not limits or all(v is None for v in limits):
        return
    cards = rate_history(db)
    windows = [[], []]
    rows = db.execute("""select r.started, r.started>=date_trunc('minute',now())-interval '5 minutes',root.data,
        jsonb_agg(s.data) filter (where s.id<>s.trace) from trace_registry r
        join spans root on r.trace=root.id and root.id=root.trace join spans s on s.trace=r.trace
        where r.started>=date_trunc('minute',now())-interval '10 minutes' and r.started<date_trunc('minute',now())
        and root.data->>'status' in ('success','error') group by r.trace,r.started,root.data""")
    for started, latest, root, children in rows:
        rates = prices_at(cards, started)
        windows[int(latest)].append(reconcile({**root, "spans": children or []}, rates))

    def observe(window, name):
        if name == "tool_failures":
            tools = [
                s
                for r in window
                for s in r["spans"]
                if s["kind"] == "tool"
                and s["status"] in ("success", "timeout", "error")
            ]
            if len(tools) < minimum:
                return None
            return Decimal(sum(t["status"] != "success" for t in tools) * 100) / len(
                tools
            )
        if len(window) < minimum:
            return None
        if name == "p95":
            elapsed = sorted(
                s["duration_ms"] for s in window if s.get("duration_ms") is not None
            )
            return (
                elapsed[ceil(0.95 * len(elapsed)) - 1]
                if len(elapsed) >= minimum
                else None
            )
        if any(root["usd"] is None for root in window):
            return None
        return sum(Decimal(root["usd"]) for root in window)

    for name, limit in zip(("p95", "tool_failures", "cost"), limits, strict=True):
        if limit is None:
            continue
        values = [observe(window, name) for window in windows]
        if None in values:
            continue
        row = db.execute(
            "select state from incidents where signal=%s order by observed desc limit 1",
            (name,),
        ).fetchone()
        current = row[0] if row else "resolved"
        if all(value > limit for value in values):
            new = "open"
        elif all(value <= limit for value in values):
            new = "resolved"
        else:
            continue
        if current != new:
            db.execute(
                "insert into incidents(signal,state,observed) values(%s,%s,date_trunc('minute',now())) on conflict do nothing",
                (name, new),
            )
            enqueue(db, name + " " + new)
