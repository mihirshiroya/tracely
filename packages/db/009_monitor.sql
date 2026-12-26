create table event_receipts(
 organization_id text default current_setting('app.org'),project_id text default current_setting('app.project'),
 trace uuid, id uuid, revision int, digest text not null, created timestamptz default now(),
 primary key(project_id,trace,id,revision));
create index receipts_expiry on event_receipts(created);
create table trace_registry(
 organization_id text default current_setting('app.org'),project_id text default current_setting('app.project'),
 trace uuid, started timestamptz not null, primary key(project_id,trace));
insert into trace_registry select organization_id,project_id,trace,min(created) from spans group by organization_id,project_id,trace;
create index root_time on trace_registry(project_id,started desc,trace desc);
create table rate_cards(
 id text primary key,model text not null, valid tstzrange not null,
 fresh numeric(24,12) not null,cached numeric(24,12) not null,output numeric(24,12) not null);
insert into rate_cards values ('fixture-v1','fixture','(,)',2,0.50,8);
grant select on rate_cards to runtime;
create index active_leases on jobs(project_id,due) where body is not null and attempts<5;
