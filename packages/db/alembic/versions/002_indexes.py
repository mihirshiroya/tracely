"""Index trace statuses, API key expiry and event replay lookups."""

from alembic import op

revision = "002_indexes"
down_revision = "001_baseline"


def upgrade():
    op.execute(
        "create index trace_status_time on spans(project_id,(data->>'status'),created desc,id desc) where id=trace"
    )
    op.execute("create index trace_parent on spans(project_id,trace,(data->>'parent'))")
    op.execute(
        "create index key_expiry on keys(project_id,expires desc) where not revoked"
    )
    op.execute("create index job_rate on jobs(project_id,created desc)")
    op.execute("create index session_expiry on sessions(expires)")


def downgrade():
    for name in (
        "trace_status_time",
        "trace_parent",
        "key_expiry",
        "job_rate",
        "session_expiry",
    ):
        op.drop_index(name)
