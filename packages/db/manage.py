import json
import os
import sys
from pathlib import Path

import psycopg
from psycopg.types.json import Jsonb

with psycopg.connect(os.environ["DATABASE_URL"]) as db:
    match sys.argv[1]:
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
        case "bootstrap":
            import re

            subject = os.environ.get("ADMIN_SUBJECT", "")
            if not re.fullmatch(r"oidc:[0-9a-f]{64}", subject):
                sys.exit("Set ADMIN_SUBJECT to an authenticated OIDC account ID")
            db.execute(
                "insert into organizations(id,owner_subject) values('primary',%s) on conflict(id) do update set owner_subject=coalesce(organizations.owner_subject,excluded.owner_subject)",
                (subject,),
            )
            db.execute(
                "insert into projects(organization_id,id) values('primary','workspace') on conflict do nothing"
            )
            db.execute(
                "insert into memberships(organization_id,project_id,subject,role) values('primary','workspace',%s,'admin') on conflict do nothing",
                (subject,),
            )
            db.execute(
                "insert into audit(organization_id,project_id,actor,action) values('primary','workspace',%s,'bootstrap admin')",
                (subject,),
            )
        case _:
            sys.exit("Unsupported command")
