"""Store assessment browser indicators without media."""
from alembic import op
import sqlalchemy as sa

revision = "f328ba109cd2"
down_revision = "d9e130028df3"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "proctoring_events",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("submission_id", sa.Integer(), sa.ForeignKey(
            "assessment_submissions.id", ondelete="CASCADE"), nullable=False),
        sa.Column("event_id", sa.String(36), nullable=False),
        sa.Column("event_type", sa.String(32), nullable=False),
        sa.Column("received_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("submission_id", "event_id", name="uq_proctoring_submission_event"),
    )
    op.create_index("ix_proctoring_submission_time", "proctoring_events",
                    ["submission_id", "received_at"])


def downgrade():
    op.drop_table("proctoring_events")
