"""Add scene scope and target duration to production edit sequences."""

from alembic import op
import sqlalchemy as sa

revision = "0056_scene_scoped_edit_sequences"
down_revision = "0055_review_abuse_rate_limits"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("edit_sequences", sa.Column("scene_id", sa.Uuid(), nullable=True))
    op.add_column("edit_sequences", sa.Column("target_duration_ms", sa.Integer(), nullable=True))
    op.create_foreign_key(
        "fk_edit_sequences_scene_id_storyboard_scenes",
        "edit_sequences", "storyboard_scenes", ["scene_id"], ["id"], ondelete="RESTRICT",
    )
    op.create_check_constraint(
        "ck_edit_sequences_target_duration",
        "edit_sequences",
        "target_duration_ms IS NULL OR target_duration_ms > 0",
    )
    op.create_index("ix_edit_sequences_scene", "edit_sequences", ["scene_id"])


def downgrade() -> None:
    op.drop_index("ix_edit_sequences_scene", table_name="edit_sequences")
    op.drop_constraint("ck_edit_sequences_target_duration", "edit_sequences", type_="check")
    op.drop_constraint("fk_edit_sequences_scene_id_storyboard_scenes", "edit_sequences", type_="foreignkey")
    op.drop_column("edit_sequences", "target_duration_ms")
    op.drop_column("edit_sequences", "scene_id")
