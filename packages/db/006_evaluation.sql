create table runs(organization_id text default current_setting('app.org'),project_id text default current_setting('app.project'),
id text, snapshot text, report jsonb, created timestamptz default now(),primary key(project_id,id),
foreign key(project_id,snapshot) references snapshots(project_id,id));
