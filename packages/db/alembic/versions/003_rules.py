from alembic import op

revision = "003_rules"
down_revision = "002_indexes"


def upgrade():
    op.execute(
        "alter table settings add column latency_ms integer,add column tool_error_percent integer,add column cost_usd numeric(24,12)"
    )
    op.execute(
        "alter table incidents add column signal text not null default 'error_rate'"
    )
    op.execute(
        "alter table incidents drop constraint incidents_pkey,add primary key(project_id,observed,signal)"
    )
    op.execute(
        "alter table deliveries drop constraint deliveries_project_id_observed_channel_key,add unique(project_id,observed,channel,state)"
    )


def downgrade():
    raise RuntimeError("Keep incident history during rollback")
