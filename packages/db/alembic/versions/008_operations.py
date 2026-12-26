from alembic import op

revision = "008_operations"
down_revision = "007_schedules"


def upgrade():
    db = op.get_bind().connection.driver_connection
    for name, fields, rights in [
        (
            "project_rates",
            """id uuid default gen_random_uuid(),model text not null,effective timestamptz not null,
        fresh numeric(24,12) not null check(fresh>=0), cached numeric(24,12) not null check(cached>=0),
        output numeric(24,12) not null check(output>=0),actor text not null,created timestamptz default now(),
        primary key(project_id,id),unique(project_id,model,effective)""",
            "select,insert",
        ),
        (
            "minute_metrics",
            "bucket timestamptz not null, observations jsonb, primary key(project_id,bucket)",
            "select,insert,update,delete",
        ),
        (
            "publication_rules",
            "label text not null,config jsonb not null,primary key(project_id,label)",
            "select,insert,update,delete",
        ),
        (
            "publication_requests",
            "operation text,request_id uuid,digest text not null,primary key(project_id,operation,request_id)",
            "select,insert",
        ),
        (
            "settlements",
            "token uuid,actor text not null,decision text not null,reference text not null,created timestamptz default now(),primary key(project_id,token)",
            "select,insert",
        ),
    ]:
        db.execute(f"""create table {name}(
        organization_id text not null default current_setting('app.org'),
        project_id text not null default current_setting('app.project'),{fields},
        foreign key(organization_id,project_id) references projects(organization_id,id));
        alter table {name} enable row level security;
        alter table {name} force row level security;
        create policy tenant on {name} using (organization_id=current_setting('app.org',true)
        and project_id=current_setting('app.project',true));
        grant {rights} on {name} to runtime""")
    db.execute("""insert into minute_metrics(organization_id,project_id,bucket)
        select distinct organization_id,project_id,date_trunc('minute',started) from trace_registry;
        create index dirty_minutes on minute_metrics(project_id,bucket) where observations is null;
        create function mark_dirty() returns trigger language plpgsql as $$
        declare stamp timestamptz;
        begin
          if tg_table_name='trace_registry' then stamp:=old.started;
          else select started into stamp from trace_registry where trace=coalesce(new.trace,old.trace) and project_id=coalesce(new.project_id,old.project_id);
          end if;
          if stamp is not null then
          insert into minute_metrics(organization_id,project_id,bucket) values(coalesce(new.organization_id,old.organization_id),coalesce(new.project_id,old.project_id),date_trunc('minute',stamp))
          on conflict(project_id,bucket) do update set observations=null;
          end if;
          return null;
        end $$;
        create trigger span_dirty after insert or update or delete on spans for each row execute function mark_dirty();
        create trigger registry_dirty after delete on trace_registry for each row execute function mark_dirty();
        grant delete on invitations to runtime;
        grant update(role),delete on memberships to runtime;
        create table organizations(id text primary key, created timestamptz default now());
        insert into organizations(id) select distinct organization_id from projects;
        create function public.found_organization(session_hash text,org text,initial text)
        returns boolean language plpgsql security definer set search_path=pg_catalog as $$
        declare founder text;
        begin
          select s.subject into founder from public.sessions s where s.token=session_hash and s.expires>now()
          and exists(select 1 from public.memberships m where m.subject=s.subject and m.role='admin');
          if founder is null then return false; end if;
          insert into public.organizations(id) values(org);
          insert into public.projects values(org,initial);
          insert into public.memberships(organization_id,project_id,subject,role) values(org,initial,founder,'admin');
          insert into public.audit(organization_id,project_id,actor,action) values(org,initial,founder,'create organization');
          return true;
        end $$;
        revoke all on function public.found_organization(text,text,text) from public;
        grant execute on function public.found_organization(text,text,text) to runtime;
        """)


def downgrade():
    raise RuntimeError("Preserve project and reconciliation history")
