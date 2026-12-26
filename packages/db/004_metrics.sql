create table incidents(
 organization_id text default current_setting('app.org'),project_id text default current_setting('app.project'),
 observed timestamptz, state text, notification text default 'local',
 primary key(project_id,observed));
create table deletions(
 organization_id text default current_setting('app.org'),project_id text default current_setting('app.project'),
 trace uuid, deleted_at timestamptz default now(), primary key(project_id,trace));
