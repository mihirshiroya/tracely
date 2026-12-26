create table prompt_history(
 organization_id text default current_setting('app.org'),project_id text default current_setting('app.project'),
 label text, revision int, snapshot text not null,actor text not null,note text,approved_run text,
 created timestamptz default now(),primary key(project_id,label,revision),
 foreign key(project_id,snapshot) references snapshots(project_id,id),
 foreign key(project_id,approved_run) references runs(project_id,id));
