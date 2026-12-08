"""Add reporting and owner moderation for idea/trailer reviews."""

from alembic import op
import sqlalchemy as sa

revision = "0049_showcase_review_moderation"
down_revision = "0048_idea_first_showcase"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "showcase_review_reports",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("review_id", sa.Uuid(), nullable=False),
        sa.Column("reporter_user_id", sa.Uuid(), nullable=False),
        sa.Column("reason", sa.String(length=500), nullable=False),
        sa.Column("status", sa.String(length=20), server_default="open", nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.CheckConstraint("status IN ('open', 'resolved')", name="ck_showcase_review_reports_status"),
        sa.ForeignKeyConstraint(["review_id"], ["showcase_reviews.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["reporter_user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("review_id", "reporter_user_id", name="uq_showcase_review_reports_review_reporter"),
    )
    op.create_index("ix_showcase_review_reports_review_id", "showcase_review_reports", ["review_id"])
    op.create_index("ix_showcase_review_reports_reporter_user_id", "showcase_review_reports", ["reporter_user_id"])
    op.create_index("ix_showcase_review_reports_status_created", "showcase_review_reports", ["status", "created_at"])


def downgrade() -> None:
    op.drop_index("ix_showcase_review_reports_status_created", table_name="showcase_review_reports")
    op.drop_index("ix_showcase_review_reports_reporter_user_id", table_name="showcase_review_reports")
    op.drop_index("ix_showcase_review_reports_review_id", table_name="showcase_review_reports")
    op.drop_table("showcase_review_reports")
