create table settings(
 organization_id text default current_setting('app.org'),project_id text default current_setting('app.project') primary key,
 capture boolean not null default false,judging boolean not null default false,
 content_days int not null default 7,metadata_days int not null default 30,quota int not null default 300,
 sample_percent int not null default 0, error_percent int not null default 5, min_requests int not null default 50);
create table payloads(
 organization_id text default current_setting('app.org'),project_id text default current_setting('app.project'),
 trace uuid,span uuid,revision int,ciphertext bytea not null,expires timestamptz not null,
 primary key(project_id,trace,span));
create index purge_payloads on payloads(expires);
