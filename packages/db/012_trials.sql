create function public.scoped_key(lookup text,requested text) returns table(digest text,project_id text)
language sql stable security definer set search_path=pg_catalog
as $$
 select k.digest,k.project_id from public.keys k
 where k.prefix=lookup and k.scope=requested and not k.revoked and k.expires>now()
$$;
revoke all on function public.scoped_key(text,text) from public;
grant execute on function public.scoped_key(text,text) to runtime;

create table experiments(
 organization_id text default current_setting('app.org'),project_id text default current_setting('app.project'),
 id uuid default gen_random_uuid(),trigger_id uuid not null,manifest jsonb not null,state text default 'queued',
 total int not null,spent numeric(24,12) default 0,reserved numeric(24,12) default 0,
 created timestamptz default now(),primary key(project_id,id),unique(project_id,trigger_id));
create table trials(
 organization_id text default current_setting('app.org'),project_id text default current_setting('app.project'),
 experiment uuid,case_id int,variant text,repetition int,token uuid,claimed timestamptz,result jsonb,
 primary key(project_id,experiment,case_id,variant,repetition),unique(project_id,token),
 foreign key(project_id,experiment) references experiments(project_id,id));
create index ready_trials on trials(project_id,experiment,case_id) where token is null;
