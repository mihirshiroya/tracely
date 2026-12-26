"""Adopt existing numbered SQL installations without replaying their migrations."""

from alembic import op

from packages.db.migrations import migrate

revision = "001_baseline"
down_revision = None


def upgrade():
    db = op.get_bind().connection.driver_connection
    db.execute(
        "create table if not exists demo(name text primary key,payload jsonb not null)"
    )
    migrate(db)
    db.execute("revoke update,delete on snapshots from runtime")
    db.execute("revoke insert,update,delete on memberships from runtime")
    db.execute(
        "revoke update,delete on audit, reviews, runs, deletions, prompt_history from runtime"
    )


def downgrade():
    raise RuntimeError("Baseline has no destructive downgrade")
