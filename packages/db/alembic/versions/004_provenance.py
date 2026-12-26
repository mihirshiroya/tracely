from alembic import op

revision = "004_provenance"
down_revision = "003_rules"


def upgrade():
    op.execute(
        """create index source_trace on snapshots(project_id,(manifest->>'trace')) where manifest ? 'trace'"""
    )
    op.execute("""create function public.invalidate_cases() returns trigger
      language plpgsql security definer set search_path=pg_catalog as $$
      begin
        update public.experiments e set state='invalidated'
          from public.snapshots s where s.project_id=new.project_id and e.project_id=s.project_id
          and e.manifest->>'snapshot'=s.id and s.manifest->>'trace'=new.trace::text;
        update public.snapshots set manifest=jsonb_build_object('source','deleted','reason','Source trace deleted')
          where project_id=new.project_id and manifest->>'trace'=new.trace::text;
        return new;
      end $$""")
    op.execute(
        """create trigger erase_cases after insert on deletions for each row execute function public.invalidate_cases()"""
    )


def downgrade():
    raise RuntimeError("Do not discard privacy invalidation on rollback")
