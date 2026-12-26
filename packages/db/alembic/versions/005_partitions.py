"""Attach the existing heap as fallback so upgrades retain every historical row."""

from alembic import op

revision = "005_partitions"
down_revision = "004_provenance"


def upgrade():
    db = op.get_bind().connection.driver_connection
    db.execute("""alter table public.spans rename to spans_history;
    alter table public.spans_history add column root_day date;
    update public.spans_history s set root_day=(r.started at time zone 'UTC')::date
    from public.trace_registry r where r.project_id=s.project_id and r.trace=s.trace;
    update public.spans_history set root_day=(created at time zone 'UTC')::date where root_day is null;
    alter table public.spans_history alter column root_day set not null;
    alter table public.spans_history alter column root_day set default (now() at time zone 'UTC')::date;
    create table public.spans (like public.spans_history including defaults,
        unique(project_id,root_day,trace,id),
        foreign key(organization_id,project_id) references public.projects(organization_id,id)) partition by range(root_day);
    alter table public.spans enable row level security;
    alter table public.spans force row level security;
    create policy tenant on public.spans using (organization_id=current_setting('app.org',true) and project_id=current_setting('app.project',true));
    create index on public.spans(project_id,trace,(data->>'parent'));
    create index on public.spans(project_id,(data->>'status'),created desc,id desc) where id=trace;
    create index on public.spans(project_id,created desc,id desc);
    alter table public.spans attach partition public.spans_history default;
    revoke all on public.spans_history from runtime;
    grant select,insert,update,delete on public.spans to runtime;
    """)
    db.execute("""create function public.prepare_days() returns void language plpgsql security definer set search_path=pg_catalog as $$
    declare
        day_start date;
        partition_name text;
    begin
        if not pg_try_advisory_xact_lock(hashtext('tracely-days')) then return; end if;
        for offset_day in -1..7 loop
            day_start:=(now() at time zone 'UTC')::date + offset_day;
            partition_name:='spans_d'||to_char(day_start,'YYYYMMDD');
            if to_regclass('public.'||partition_name) is null and not exists(select 1 from public.spans_history where root_day=day_start) then
                execute format('create table public.%I partition of public.spans for values from (%L) to (%L)',partition_name,day_start,day_start+1);
                execute format('alter table public.%I enable row level security',partition_name);
                execute format('alter table public.%I force row level security',partition_name);
            end if;
        end loop;
    end $$;
    revoke all on function public.prepare_days() from public;
    grant execute on function public.prepare_days() to runtime;
    select public.prepare_days()""")


def downgrade():
    raise RuntimeError("Repartition through a new revision to preserve history")
