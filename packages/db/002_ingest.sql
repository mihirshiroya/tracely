create table jobs(
 organization_id text default current_setting('app.org'), project_id text default current_setting('app.project'),
 batch uuid, digest text not null, receipt uuid default gen_random_uuid(), body jsonb,
 created timestamptz default now(), due timestamptz default now(), attempts int default 0, lease uuid,
 primary key(project_id,batch));
create index pending on jobs(due) where body is not null;
create table spans(
 organization_id text default current_setting('app.org'), project_id text default current_setting('app.project'),
 trace uuid, id uuid, revision int, data jsonb, created timestamptz default now(), primary key(project_id,trace,id));
create index recent on spans(project_id,created desc,id desc);
