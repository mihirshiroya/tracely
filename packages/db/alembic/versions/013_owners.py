"""Keep organization ownership separate from delegated project administration."""

from alembic import op

revision = "013_owners"
down_revision = "012_operations"


def upgrade():
    db = op.get_bind().connection.driver_connection
    db.execute("""alter table organizations add column owner_subject text;
    update organizations set owner_subject='dev-admin' where id='sandbox';
    update organizations o set owner_subject=(select a.actor from audit a join memberships m
        on m.organization_id=a.organization_id and m.project_id=a.project_id and m.subject=a.actor
        where a.organization_id=o.id and a.action in ('create organization','bootstrap admin')
        and m.role='admin' order by a.created limit 1) where owner_subject is null;
    create function public.owns_project_org(session_hash text,requested text) returns boolean
    language sql stable security definer set search_path=pg_catalog as $$
      select exists(select 1 from public.sessions s join public.organizations o on o.owner_subject=s.subject
      join public.projects p on p.organization_id=o.id where p.id=requested and s.token=session_hash and s.expires>now())
    $$;
    revoke all on function public.owns_project_org(text,text) from public;
    grant execute on function public.owns_project_org(text,text) to runtime;
    create or replace function public.found_organization(session_hash text,org text,initial text)
    returns boolean language plpgsql security definer set search_path=pg_catalog as $$
    declare founder text;
    begin
      select s.subject into founder from public.sessions s where s.token=session_hash and s.expires>now()
      and exists(select 1 from public.memberships m where m.subject=s.subject and m.role='admin');
      if founder is null then return false; end if;
      insert into public.organizations(id,owner_subject) values(org,founder);
      insert into public.projects(organization_id,id) values(org,initial);
      insert into public.memberships(organization_id,project_id,subject,role) values(org,initial,founder,'admin');
      insert into public.audit(organization_id,project_id,actor,action) values(org,initial,founder,'create organization');
      return true;
    end $$;
    create or replace function public.create_project(session_hash text,source_id text,new_id text)
    returns boolean language plpgsql security definer set search_path=pg_catalog as $$
    declare founder text; org text;
    begin
      select s.subject,m.organization_id into founder,org from public.sessions s join public.memberships m using(subject)
      where s.token=session_hash and s.expires>now() and m.project_id=source_id and m.role='admin';
      if founder is null or not public.owns_project_org(session_hash,source_id) then return false; end if;
      insert into public.projects(organization_id,id) values(org,new_id);
      insert into public.memberships(subject,project_id,role,organization_id) values(founder,new_id,'admin',org);
      insert into public.audit(organization_id,project_id,actor,action) values(org,new_id,founder,'create project');
      return true;
    end $$;
    alter table adjudications add column supported boolean;
    create unique index project_receipts on jobs(project_id,receipt);
    """)


def downgrade():
    raise RuntimeError("Retain owner and review records")
