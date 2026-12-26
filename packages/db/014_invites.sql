create table invitations(
 organization_id text default current_setting('app.org'),project_id text default current_setting('app.project'),
 subject text, role text check(role in ('viewer','reviewer','engineer')),
 created timestamptz default now(),expires timestamptz default now()+interval '7 days',
 primary key(project_id,subject));
create function public.pending_invites(session_hash text) returns table(project_id text,role text)
language sql stable security definer set search_path=pg_catalog as $$
 select i.project_id,i.role from public.invitations i join public.sessions s using(subject)
 where s.token=session_hash and i.expires>now() and s.expires>now()
$$;
create function public.accept_invite(session_hash text,requested text)
returns boolean language plpgsql security definer set search_path=pg_catalog as $$
declare invitation public.invitations;
begin
 delete from public.invitations i using public.sessions s
 where s.subject=i.subject and s.token=session_hash and s.expires>now() and i.expires>now() and i.project_id=requested returning i.* into invitation;
 if not found then return false; end if;
 insert into public.memberships(organization_id,project_id,subject,role) values(invitation.organization_id,requested,invitation.subject,invitation.role)
 on conflict(subject,project_id) do nothing;
 insert into public.audit(organization_id,project_id,actor,action) values(invitation.organization_id,requested,invitation.subject,'accept invitation');
 return true;
end $$;
revoke all on function public.pending_invites(text),public.accept_invite(text,text) from public;
grant execute on function public.pending_invites(text),public.accept_invite(text,text) to runtime;
