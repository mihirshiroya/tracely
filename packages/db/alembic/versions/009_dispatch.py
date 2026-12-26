from alembic import op

revision = "009_dispatch"
down_revision = "008_operations"


def upgrade():
    op.execute("""alter table settings add column daily_usd numeric(24,12) check(daily_usd>0),
    add column calls_per_minute int check(calls_per_minute>0),
    add column concurrent_calls int check(concurrent_calls>0)""")
    op.execute(
        "create index dispatch_history on trials(project_id,claimed) where claimed is not null"
    )
    op.execute(
        "create index open_claims on trials(project_id,experiment) where token is not null and result is null"
    )


def downgrade():
    raise RuntimeError("Retain configured spend controls")
