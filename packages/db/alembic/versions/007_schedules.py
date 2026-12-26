from alembic import op

revision = "007_schedules"
down_revision = "006_budget"


def upgrade():
    op.execute("""create table schedules(
        organization_id text not null default current_setting('app.org'),
        project_id text not null default current_setting('app.project'),
        id uuid not null default gen_random_uuid(),config jsonb not null,
        next_run timestamptz not null, interval_hours int not null check(interval_hours between 1 and 8760),
        enabled boolean not null default true, last_run uuid,
        primary key(project_id,id),
        foreign key(organization_id,project_id) references projects(organization_id,id),
        foreign key(project_id,last_run) references experiments(project_id,id))""")
    op.execute("alter table schedules enable row level security")
    op.execute("alter table schedules force row level security")
    op.execute("""create policy tenant on schedules using (organization_id=current_setting('app.org',true)
        and project_id=current_setting('app.project',true))""")
    op.execute(
        "create index next_schedule on schedules(project_id,next_run) where enabled"
    )
    op.execute("grant select,insert,update on schedules to runtime")


def downgrade():
    raise RuntimeError("Preserve schedule history")
