import os
from pathlib import Path

from psycopg import sql


def migrate(db):
    if not db.execute("select 1 from pg_roles where rolname='runtime'").fetchone():
        db.execute(
            sql.SQL("create role runtime login password {}").format(
                sql.Literal(os.environ["APP_PASSWORD"])
            )
        )
    db.execute("grant select on demo to runtime")
    db.execute("create table if not exists migrations(name text primary key)")
    for file in sorted(Path("packages/db").glob("*.sql")):
        if file.name > "016_advisory.sql":
            raise RuntimeError("Put new upgrades in Alembic versions")
        if db.execute(
            "insert into migrations values(%s) on conflict do nothing returning name",
            (file.name,),
        ).fetchone():
            db.execute(file.read_text())
    for (table,) in db.execute(
        "select table_name from information_schema.columns where table_schema='public' and column_name='project_id'"
    ).fetchall():
        ident = sql.Identifier(table)
        if not db.execute(
            "select 1 from pg_policies where tablename=%s and policyname='tenant'",
            (table,),
        ).fetchone():
            db.execute(
                sql.SQL("""alter table {0} add foreign key(organization_id,project_id) references projects(organization_id,id);
            alter table {0} alter organization_id set not null, alter project_id set not null;
            alter table {0} enable row level security;
            alter table {0} force row level security;
            create policy tenant on {0} using (organization_id=current_setting('app.org',true) and project_id=current_setting('app.project',true));
            grant select,insert,update,delete on {0} to runtime""").format(ident)
            )
