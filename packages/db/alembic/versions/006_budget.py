from alembic import op

revision = "006_budget"
down_revision = "005_partitions"


def upgrade():
    op.execute("alter table experiments add column budget_override numeric(24,12)")


def downgrade():
    raise RuntimeError("Preserve budget approvals")
