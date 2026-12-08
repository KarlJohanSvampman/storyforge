"""Allow approved AI-generated video to be used as an editorial clip source."""
from alembic import op
import sqlalchemy as sa

revision = "0041_editorial_ai_video_sources"
down_revision = "0040_ai_production_outputs"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.alter_column("edit_sequence_items", "take_id", existing_type=sa.Uuid(), nullable=True)
    op.alter_column("edit_sequence_items", "scene_id", existing_type=sa.Uuid(), nullable=True)
    op.add_column("edit_sequence_items", sa.Column("ai_production_job_id", sa.Uuid(), nullable=True))
    op.create_foreign_key(
        "fk_edit_sequence_items_ai_production_job_id",
        "edit_sequence_items", "ai_production_jobs", ["ai_production_job_id"], ["id"],
        ondelete="RESTRICT",
    )
    op.create_index("ix_edit_sequence_items_ai_production_job_id", "edit_sequence_items", ["ai_production_job_id"])
    op.create_check_constraint(
        "ck_edit_sequence_items_exactly_one_source",
        "edit_sequence_items",
        "(take_id IS NOT NULL AND ai_production_job_id IS NULL) OR (take_id IS NULL AND ai_production_job_id IS NOT NULL)",
    )


def downgrade() -> None:
    op.drop_constraint("ck_edit_sequence_items_exactly_one_source", "edit_sequence_items", type_="check")
    op.drop_index("ix_edit_sequence_items_ai_production_job_id", table_name="edit_sequence_items")
    op.drop_constraint("fk_edit_sequence_items_ai_production_job_id", "edit_sequence_items", type_="foreignkey")
    op.drop_column("edit_sequence_items", "ai_production_job_id")
    op.alter_column("edit_sequence_items", "scene_id", existing_type=sa.Uuid(), nullable=False)
    op.alter_column("edit_sequence_items", "take_id", existing_type=sa.Uuid(), nullable=False)
