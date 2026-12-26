import os
import statistics
import time

import psycopg

with psycopg.connect(os.environ["DATABASE_URL"], autocommit=True) as db:
    db.execute("create table spike_sample(id serial primary key, span jsonb)")
    try:

        def sizes():
            return db.execute(
                "select pg_table_size('spike_sample'),pg_indexes_size('spike_sample'),pg_current_wal_insert_lsn()-'0/0'::pg_lsn"
            ).fetchone()

        start = sizes()
        lag = []
        t = time.monotonic()
        for i in range(250):
            target = t + i / 50
            time.sleep(max(0, target - time.monotonic()))
            db.execute(
                "insert into spike_sample(span) select payload->'spans'->1 from demo where name='refund' returning id"
            ).fetchone()
            lag.append((time.monotonic() - target) * 1000)
        heap, index, wal = [int(b - a) for a, b in zip(start, sizes())]
        print(
            f"250 inserts at 50/s, {heap / 250} bytes/row, {index} index bytes, {wal} WAL bytes (cluster), p95 scheduled-to-commit {statistics.quantiles(lag, n=100)[94]:.2f} ms"
        )
    finally:
        db.execute("drop table spike_sample")
