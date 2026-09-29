"""Store scoring configuration hashes and enforce immutable history."""

from alembic import op

revision = "0002_assessment_history"
down_revision = "0001_initial"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("ALTER TABLE assessments DROP CONSTRAINT IF EXISTS uq_assessment_replay")
    op.execute(
        "ALTER TABLE assessments ADD COLUMN IF NOT EXISTS config_hash VARCHAR(64) NOT NULL DEFAULT 'legacy-unavailable'"
    )
    op.alter_column("assessments", "config_hash", server_default=None)
    op.execute("""CREATE FUNCTION reject_history_mutation() RETURNS trigger AS $$
        BEGIN
            RAISE EXCEPTION 'history rows are append-only';
        END;
        $$ LANGUAGE plpgsql;
        """)
    op.execute("""CREATE TRIGGER assessments_append_only BEFORE UPDATE OR DELETE ON assessments
        FOR EACH ROW EXECUTE FUNCTION reject_history_mutation();
        """)
    op.execute("""CREATE TRIGGER audit_events_append_only BEFORE UPDATE OR DELETE ON audit_events
        FOR EACH ROW EXECUTE FUNCTION reject_history_mutation();
        """)


def downgrade() -> None:
    op.execute("DROP TRIGGER IF EXISTS audit_events_append_only ON audit_events")
    op.execute("DROP TRIGGER IF EXISTS assessments_append_only ON assessments")
    op.execute("DROP FUNCTION IF EXISTS reject_history_mutation()")
    op.drop_column("assessments", "config_hash")
    op.create_unique_constraint("uq_assessment_replay", "assessments", ["claim_id", "input_hash", "scoring_version"])
