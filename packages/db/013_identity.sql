create table login_states(token text primary key, data jsonb not null,expires timestamptz default now()+interval '5 minutes');
grant select,insert,delete on login_states to runtime;

create function public.user_projects(session_hash text)
returns table(id text,organization_id text,role text)
language sql stable security definer set search_path=pg_catalog as $$
 select p.id,p.organization_id,m.role from public.sessions s join public.memberships m using(subject)
 join public.projects p on p.id=m.project_id
 where s.token=session_hash and s.expires>now() order by p.id
$$;
create function public.create_project(session_hash text,source_id text,new_id text)
returns boolean language plpgsql security definer set search_path=pg_catalog as $$
declare
 founder text;
 org text;
begin
 select s.subject,m.organization_id into founder,org from public.sessions s join public.memberships m using(subject)
 where s.token=session_hash and s.expires>now() and m.project_id=source_id and m.role='admin';
 if founder is null then return false; end if;
 insert into public.projects(organization_id,id) values(org,new_id);
 insert into public.memberships(subject,project_id,role,organization_id) values(founder,new_id,'admin',org);
 insert into public.audit(organization_id,project_id,actor,action) values(org,new_id,founder,'create project');
 return true;
end $$;
revoke all on function public.user_projects(text),public.create_project(text,text,text) from public;
grant execute on function public.user_projects(text),public.create_project(text,text,text) to runtime;
