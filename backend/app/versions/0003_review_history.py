"""Make review decisions append-only."""

from alembic import op

revision = "0003_review_history"
down_revision = "0002_assessment_history"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""CREATE TRIGGER reviews_append_only BEFORE UPDATE OR DELETE ON reviews
        FOR EACH ROW EXECUTE FUNCTION reject_history_mutation();""")


def downgrade() -> None:
    op.execute("DROP TRIGGER IF EXISTS reviews_append_only ON reviews")
