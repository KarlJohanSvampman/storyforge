"""Allow Final Cut items to reference completed scene masters only."""
from alembic import op
import sqlalchemy as sa

revision = "0061_final_cut_scene_master_eligibility"
down_revision = "0060_scene_rendered_assets"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("edit_sequence_items", sa.Column("scene_rendered_asset_id", sa.Uuid(), nullable=True))
    op.drop_constraint("ck_edit_sequence_items_exactly_one_source", "edit_sequence_items", type_="check")
    op.create_check_constraint(
        "ck_edit_sequence_items_exactly_one_source",
        "edit_sequence_items",
        "(take_id IS NOT NULL AND ai_production_job_id IS NULL AND production_video_asset_id IS NULL AND scene_rendered_asset_id IS NULL) OR "
        "(take_id IS NULL AND ai_production_job_id IS NOT NULL AND production_video_asset_id IS NULL AND scene_rendered_asset_id IS NULL) OR "
        "(take_id IS NULL AND ai_production_job_id IS NULL AND production_video_asset_id IS NOT NULL AND scene_rendered_asset_id IS NULL) OR "
        "(take_id IS NULL AND ai_production_job_id IS NULL AND production_video_asset_id IS NULL AND scene_rendered_asset_id IS NOT NULL)",
    )
    op.create_foreign_key(
        "fk_edit_sequence_items_scene_rendered_asset_id_scene_rendered_assets",
        "edit_sequence_items", "scene_rendered_assets",
        ["scene_rendered_asset_id"], ["id"], ondelete="RESTRICT",
    )
    op.create_index("ix_edit_sequence_items_scene_rendered_asset_id", "edit_sequence_items", ["scene_rendered_asset_id"])


def downgrade() -> None:
    op.drop_index("ix_edit_sequence_items_scene_rendered_asset_id", table_name="edit_sequence_items")
    op.drop_constraint("fk_edit_sequence_items_scene_rendered_asset_id_scene_rendered_assets", "edit_sequence_items", type_="foreignkey")
    op.drop_constraint("ck_edit_sequence_items_exactly_one_source", "edit_sequence_items", type_="check")
    op.create_check_constraint(
        "ck_edit_sequence_items_exactly_one_source",
        "edit_sequence_items",
        "(take_id IS NOT NULL AND ai_production_job_id IS NULL AND production_video_asset_id IS NULL) OR "
        "(take_id IS NULL AND ai_production_job_id IS NOT NULL AND production_video_asset_id IS NULL) OR "
        "(take_id IS NULL AND ai_production_job_id IS NULL AND production_video_asset_id IS NOT NULL)",
    )
    op.drop_column("edit_sequence_items", "scene_rendered_asset_id")
