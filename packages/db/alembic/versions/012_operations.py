from alembic import op

revision = "012_operations"
down_revision = "011_metadata"


def upgrade():
    op.execute("""alter table settings add column stale_minutes integer not null default 60 check(stale_minutes>0),
    add column backlog_seconds integer not null default 300 check(backlog_seconds>0),
    add column cooldown_minutes integer not null default 5 check(cooldown_minutes>=0)""")
    op.execute(
        "alter table spans add column updated_at timestamptz not null default now()"
    )
    op.execute("update spans set updated_at=created")
    op.execute("create index on deliveries(project_id,state,observed desc)")


def downgrade():
    raise RuntimeError("Preserve alert and completion history")
