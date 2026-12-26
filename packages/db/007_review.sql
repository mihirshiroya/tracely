create table reviews(organization_id text default current_setting('app.org'),project_id text default current_setting('app.project'),
actor text, rubric text, decision text, created timestamptz default now());
