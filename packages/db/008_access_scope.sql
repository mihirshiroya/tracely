alter table keys add column organization_id text;
alter table memberships add column organization_id text;
update keys k set organization_id=p.organization_id from projects p where k.project_id=p.id;
update memberships m set organization_id=p.organization_id from projects p where m.project_id=p.id;
alter table keys alter organization_id set default current_setting('app.org');
alter table memberships alter organization_id set default current_setting('app.org');

-- Bootstrap only the exact active key or membership before tenant context exists.
create function public.active_ingest(lookup text) returns table(digest text,project_id text)
language sql stable security definer set search_path=pg_catalog
as $$
 select k.digest,k.project_id from public.keys k
 where k.prefix=lookup and k.scope='ingest' and not k.revoked and k.expires>now()
$$;
create function public.authorized_member(session_hash text,requested text) returns table(subject text,role text)
language sql stable security definer set search_path=pg_catalog
as $$
 select s.subject,m.role from public.sessions s join public.memberships m using(subject)
 where s.token=session_hash and s.expires>now() and m.project_id=requested
$$;
revoke all on function public.active_ingest(text),public.authorized_member(text,text) from public;
grant execute on function public.active_ingest(text),public.authorized_member(text,text) to runtime;
