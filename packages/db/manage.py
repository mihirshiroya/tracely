import json
import os
import sys
from pathlib import Path

import psycopg
from psycopg.types.json import Jsonb

with psycopg.connect(os.environ["DATABASE_URL"]) as db:
    match sys.argv[1]:
        case "migrate":
            from packages.db.migrations import migrate

            db.execute(
                "create table if not exists demo(name text primary key,payload jsonb not null)"
            )
            migrate(db)
            db.execute("revoke update,delete on snapshots from runtime")
            db.execute("revoke insert,update,delete on memberships from runtime")
            db.execute(
                "revoke update,delete on audit, reviews, runs, deletions, prompt_history from runtime"
            )
        case "seed":
            db.execute(
                "insert into demo values('refund',%s) on conflict(name) do update set payload=excluded.payload",
                (
                    Jsonb(
                        json.loads(Path("tests/fixtures/refund/demo.json").read_text())
                    ),
                ),
            )
        case "reset":
            if db.info.dbname != "tracely_test":
                sys.exit("Refusing non-test database")
            db.execute("truncate demo")
