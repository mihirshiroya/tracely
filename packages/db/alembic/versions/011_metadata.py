from alembic import op

revision = "011_metadata"
down_revision = "010_environments"


def upgrade():
    # Approved content belongs only in encrypted payloads.
    op.execute("""update spans set data=data-'content' where data ? 'content'""")
    op.execute("""update jobs set body=(select jsonb_agg(item-'content' order by n) from jsonb_array_elements(body) with ordinality as e(item,n))
    where body is not null""")
    op.execute(
        "alter table spans add constraint metadata_only check(not (data ? 'content'))"
    )


def downgrade():
    raise RuntimeError("Never restore plaintext content")
