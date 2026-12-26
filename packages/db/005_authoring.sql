create table snapshots(organization_id text default current_setting('app.org'),project_id text default current_setting('app.project'),
id text, author text, manifest jsonb not null, created timestamptz default now(),primary key(project_id,id));
