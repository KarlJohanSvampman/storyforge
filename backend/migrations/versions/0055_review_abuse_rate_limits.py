"""Add persistent account-scoped rate limits for public review actions."""
from alembic import op
import sqlalchemy as sa

revision = "0055_review_abuse_rate_limits"
down_revision = "0054_showcase_moderation_audit"
branch_labels = None
depends_on = None

def upgrade() -> None:
    op.create_table(
        "review_abuse_events",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("action", sa.String(length=30), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.CheckConstraint("action IN ('review_submit', 'review_report')", name="ck_review_abuse_events_action"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_review_abuse_events_user_id", "review_abuse_events", ["user_id"])
    op.create_index("ix_review_abuse_events_user_action_created", "review_abuse_events", ["user_id", "action", "created_at"])

def downgrade() -> None:
    op.drop_index("ix_review_abuse_events_user_action_created", table_name="review_abuse_events")
    op.drop_index("ix_review_abuse_events_user_id", table_name="review_abuse_events")
    op.drop_table("review_abuse_events")