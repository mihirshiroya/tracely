#!/usr/bin/env bash
# Disposable synthetic upgrade and restore rehearsal on the local Compose DB.
set -euo pipefail
cd "$(dirname "$0")/.."
source .env
export APP_PASSWORD
suffix=$(openssl rand -hex 10)
source_db="upgrade_$suffix"
restore_db="restore_$suffix"
dbtool() { docker compose exec -T db "$@"; }
sql() { dbtool psql -X -qAt -v ON_ERROR_STOP=1 -U postgres -d "$1" "${@:2}"; }
cleanup() {
  dbtool dropdb -U postgres --if-exists "$source_db"
  dbtool dropdb -U postgres --if-exists "$restore_db"
}
dbtool createdb -U postgres "$source_db"
trap cleanup EXIT
export DATABASE_URL="postgresql://postgres:$PG_PASSWORD@127.0.0.1:55432/$source_db"
.venv/bin/python -m alembic upgrade 009_dispatch
sql "$source_db" <<'SQL'
insert into trace_registry(organization_id,project_id,trace,started)
select 'sandbox','demo',gen_random_uuid(),now() from generate_series(1,2);
insert into spans(organization_id,project_id,trace,id,revision,data)
select organization_id,project_id,trace,trace,1,'{"content":{"answer":"synthetic"},"kind":"workflow","status":"success"}'::jsonb from trace_registry;
SQL
.venv/bin/python -m alembic upgrade head
test "$(sql "$source_db" <<<"select count(*) from spans where not data ? 'content'")" = 2
dbtool createdb -U postgres "$restore_db"
start=$SECONDS
dbtool pg_dump -Fc -U postgres "$source_db" | dbtool pg_restore --exit-on-error -U postgres -d "$restore_db"
# This ledger entry is newer than the recovered snapshot.
sql "$source_db" <<'SQL'
insert into deletions(organization_id,project_id,trace) select organization_id,project_id,trace from spans limit 1;
delete from spans using deletions d where spans.project_id=d.project_id and spans.trace=d.trace;
SQL
sql "$source_db" <<<"copy deletions to stdout" | sql "$restore_db" -c 'copy deletions from stdin'
sql "$restore_db" <<'SQL'
delete from spans s using deletions d where s.project_id=d.project_id and s.trace=d.trace;
delete from payloads p using deletions d where p.project_id=d.project_id and p.trace=d.trace;
SQL
test "$(sql "$restore_db" <<<"select count(*) from spans")" = 1
test "$(sql "$restore_db" <<<"select count(*) from spans join deletions using(project_id,trace)")" = 0
echo "Verified upgrade, metadata cleanup and synthetic restore with deletion replay in $((SECONDS-start)) seconds"
