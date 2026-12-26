from alembic import op

revision = "010_environments"
down_revision = "009_dispatch"


def upgrade():
    db = op.get_bind().connection.driver_connection
    db.execute("""alter table projects add column environment text not null default 'development'
    check(environment in ('development','staging','production')),
    add column parent_project text,
    add column created timestamptz default now(),
    add foreign key(organization_id,parent_project) references projects(organization_id,id),
    add unique(parent_project,environment);
    update projects set created=null;
    create function public.provision_environment(session_hash text,source_id text,new_id text,stage text)
    returns boolean language plpgsql security definer set search_path=pg_catalog as $$
    begin
      if stage not in ('staging','production') or not exists(select 1 from public.projects p where p.id=source_id and p.parent_project is null)
      then return false; end if;
      if not public.create_project(session_hash,source_id,new_id) then return false; end if;
      update public.projects set environment=stage,parent_project=source_id where id=new_id;
      insert into public.audit(organization_id,project_id,actor,action)
        select p.organization_id,p.id,s.subject,'provision '||stage from public.projects p,public.sessions s where p.id=new_id and s.token=session_hash;
      return true;
    end $$;
    revoke all on function public.provision_environment(text,text,text,text) from public;
    grant execute on function public.provision_environment(text,text,text,text) to runtime;
    create index on jobs(project_id,created) where body is not null;
    create index on spans(project_id,trace,id);
    """)


def downgrade():
    raise RuntimeError("Do not merge isolated environments")
