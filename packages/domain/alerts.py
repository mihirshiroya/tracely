def transition(current, windows):
    if len(windows) != 2 or any(total < 50 for total, errors in windows):
        return current
    bad = [errors * 100 > 5 * total for total, errors in windows]
    if all(bad):
        return "open"
    if not any(bad):
        return "resolved"
    return current


def maintain(db):
    db.execute("delete from event_receipts where created<now()-interval '48 hours'")
    db.execute("delete from trace_registry where started<now()-interval '30 days'")
    db.execute(
        """update spans set data=jsonb_set(data,'{status}','"incomplete"') where id=trace and data->>'status'='running' and created<now()-interval '1 hour'"""
    )
    db.execute("delete from spans where created<now()-interval '30 days'")
    windows = db.execute("""select count(*),count(*) filter(where data->>'status'='error') from spans
    where created>=date_trunc('minute',now())-interval '10 minutes' and created<date_trunc('minute',now())
    and data->>'parent' is null and data->>'status' in ('success','error')
    group by created>=date_trunc('minute',now())-interval '5 minutes'""").fetchall()
    row = db.execute(
        "select state from incidents order by observed desc limit 1"
    ).fetchone()
    state = row[0] if row else "resolved"
    next_state = transition(state, windows)
    if next_state != state:
        db.execute(
            "insert into incidents(observed,state) values(date_trunc('minute',now()),%s) on conflict do nothing",
            (next_state,),
        )
