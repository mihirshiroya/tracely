create table assessments(
 organization_id text default current_setting('app.org'),project_id text default current_setting('app.project'),
 trace uuid,span uuid,revision int,rubric text,result jsonb,created timestamptz default now(),
 primary key(project_id,trace,span),
 foreign key(project_id,trace,span) references payloads(project_id,trace,span) on delete cascade);
create table adjudications(
 organization_id text default current_setting('app.org'),project_id text default current_setting('app.project'),
 trace uuid,span uuid,revision int,actor text,decision text,created timestamptz default now(),
 primary key(project_id,trace,span,revision,actor),
 foreign key(project_id,trace,span) references assessments(project_id,trace,span) on delete cascade);
create table deliveries(
 organization_id text default current_setting('app.org'),project_id text default current_setting('app.project'),
 id uuid default gen_random_uuid(),observed timestamptz,state text,status text default 'pending',
 attempts int default 0,due timestamptz default now(),channel text,
 primary key(project_id,id),unique(project_id,observed,channel));
