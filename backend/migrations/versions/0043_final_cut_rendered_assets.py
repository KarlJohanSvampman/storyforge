"""Allow rendered scene video assets as final-cut sources."""
from alembic import op
import sqlalchemy as sa

revision = "0043_final_cut_rendered_assets"
down_revision = "0042_final_cut_sequence_type"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.drop_constraint(
        "ck_edit_sequence_items_exactly_one_source",
        "edit_sequence_items",
        type_="check",
    )
    op.add_column(
        "edit_sequence_items",
        sa.Column("production_video_asset_id", sa.Uuid(), nullable=True),
    )
    op.create_foreign_key(
        "fk_edit_sequence_items_production_video_asset_id",
        "edit_sequence_items", "production_video_assets",
        ["production_video_asset_id"], ["id"],
        ondelete="RESTRICT",
    )
    op.create_index(
        "ix_edit_sequence_items_production_video_asset_id",
        "edit_sequence_items", ["production_video_asset_id"],
    )
    op.create_check_constraint(
        "ck_edit_sequence_items_exactly_one_source",
        "edit_sequence_items",
        "(take_id IS NOT NULL AND ai_production_job_id IS NULL AND production_video_asset_id IS NULL) OR "
        "(take_id IS NULL AND ai_production_job_id IS NOT NULL AND production_video_asset_id IS NULL) OR "
        "(take_id IS NULL AND ai_production_job_id IS NULL AND production_video_asset_id IS NOT NULL)",
    )


def downgrade() -> None:
    op.drop_constraint("ck_edit_sequence_items_exactly_one_source", "edit_sequence_items", type_="check")
    op.drop_index("ix_edit_sequence_items_production_video_asset_id", table_name="edit_sequence_items")
    op.drop_constraint("fk_edit_sequence_items_production_video_asset_id", "edit_sequence_items", type_="foreignkey")
    op.drop_column("edit_sequence_items", "production_video_asset_id")
    op.create_check_constraint(
        "ck_edit_sequence_items_exactly_one_source",
        "edit_sequence_items",
        "(take_id IS NOT NULL AND ai_production_job_id IS NULL) OR "
        "(take_id IS NULL AND ai_production_job_id IS NOT NULL)",
    )
