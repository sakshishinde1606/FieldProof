"""Allow assessments to identify insufficient evidence explicitly."""

from alembic import op

revision = "0004_insufficient_data_band"
down_revision = "0003_review_history"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("ALTER TABLE assessments DROP CONSTRAINT IF EXISTS ck_assessment_band")
    op.execute(
        "ALTER TABLE assessments ADD CONSTRAINT ck_assessment_band "
        "CHECK (risk_band IN ('low','medium','high','critical','insufficient_data'))"
    )


def downgrade() -> None:
    op.execute("ALTER TABLE assessments DROP CONSTRAINT IF EXISTS ck_assessment_band")
    op.execute(
        "ALTER TABLE assessments ADD CONSTRAINT ck_assessment_band "
        "CHECK (risk_band IN ('low','medium','high','critical'))"
    )
