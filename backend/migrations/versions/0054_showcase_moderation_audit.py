"""Record append-only owner moderation decisions for showcase reviews."""

from alembic import op
import sqlalchemy as sa

revision = "0054_showcase_moderation_audit"
down_revision = "0053_creator_profile_visibility"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "showcase_review_moderation_events",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("review_id", sa.Uuid(), nullable=False),
        sa.Column("actor_user_id", sa.Uuid(), nullable=False),
        sa.Column("previous_status", sa.String(length=20), nullable=False),
        sa.Column("new_status", sa.String(length=20), nullable=False),
        sa.Column("reason", sa.String(length=500), server_default="", nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.CheckConstraint("previous_status IN ('visible', 'hidden')", name="ck_showcase_moderation_event_previous"),
        sa.CheckConstraint("new_status IN ('visible', 'hidden')", name="ck_showcase_moderation_event_new"),
        sa.ForeignKeyConstraint(["review_id"], ["showcase_reviews.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["actor_user_id"], ["users.id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_showcase_review_moderation_events_review_id", "showcase_review_moderation_events", ["review_id"])
    op.create_index("ix_showcase_review_moderation_events_actor_user_id", "showcase_review_moderation_events", ["actor_user_id"])
    op.create_index("ix_showcase_moderation_events_review_created", "showcase_review_moderation_events", ["review_id", "created_at"])


def downgrade() -> None:
    op.drop_index("ix_showcase_moderation_events_review_created", table_name="showcase_review_moderation_events")
    op.drop_index("ix_showcase_review_moderation_events_actor_user_id", table_name="showcase_review_moderation_events")
    op.drop_index("ix_showcase_review_moderation_events_review_id", table_name="showcase_review_moderation_events")
    op.drop_table("showcase_review_moderation_events")
