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
    days, minimum, threshold = db.execute(
        "select metadata_days,min_requests,error_percent from settings"
    ).fetchone() or (30, 50, 5)
    db.execute(
        "delete from spans using trace_registry r where spans.trace=r.trace and r.started<now()-%s*interval '1 day'",
        (days,),
    )
    db.execute(
        "delete from trace_registry where started<now()-%s*interval '1 day'", (days,)
    )
    db.execute(
        """update spans set data=jsonb_set(data,'{status}','"incomplete"') where id=trace and data->>'status'='running' and created<now()-interval '1 hour'"""
    )
    db.execute("delete from spans where created<now()-interval '30 days'")
    windows = db.execute("""select count(*),count(*) filter(where data->>'status'='error') from spans join trace_registry using(trace,project_id)
    where started>=date_trunc('minute',now())-interval '10 minutes' and started<date_trunc('minute',now())
    and data->>'parent' is null and data->>'status' in ('success','error')
    group by started>=date_trunc('minute',now())-interval '5 minutes'""").fetchall()
    row = db.execute(
        "select state from incidents order by observed desc limit 1"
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
