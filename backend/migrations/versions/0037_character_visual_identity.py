"""Add versioned character visual identity profiles and reference assets."""
from alembic import op
import sqlalchemy as sa

revision = "0037_character_visual_identity"
down_revision = "0036_phoneme_alignment_jobs"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "character_visual_profile_revisions",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("project_id", sa.Uuid(), nullable=False),
        sa.Column("character_id", sa.Uuid(), nullable=False),
        sa.Column("revision", sa.Integer(), nullable=False),
        sa.Column("appearance_json", sa.JSON(), nullable=False),
        sa.Column("wardrobe_json", sa.JSON(), nullable=False),
        sa.Column("voice_json", sa.JSON(), nullable=False),
        sa.Column("performance_json", sa.JSON(), nullable=False),
        sa.Column("prompt_guidance", sa.Text(), nullable=False),
        sa.Column("created_by_user_id", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.CheckConstraint("revision >= 1", name="ck_character_visual_profile_revision"),
        sa.UniqueConstraint("character_id", "revision", name="uq_character_visual_profile_revision"),
        sa.ForeignKeyConstraint(["project_id"], ["projects.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["character_id"], ["project_characters.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["created_by_user_id"], ["users.id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_character_visual_profile_revisions_character", "character_visual_profile_revisions", ["character_id", "revision"])

    op.create_table(
        "character_reference_assets",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("project_id", sa.Uuid(), nullable=False),
        sa.Column("character_id", sa.Uuid(), nullable=False),
        sa.Column("label", sa.String(length=160), nullable=False),
        sa.Column("reference_role", sa.String(length=32), nullable=False),
        sa.Column("media_type", sa.String(length=12), nullable=False),
        sa.Column("original_filename", sa.String(length=255), nullable=False),
        sa.Column("file_format", sa.String(length=8), nullable=False),
        sa.Column("content_type", sa.String(length=100), nullable=False),
        sa.Column("size_bytes", sa.Integer(), nullable=False),
        sa.Column("sha256", sa.String(length=64), nullable=False),
        sa.Column("storage_key", sa.String(length=500), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("metadata_json", sa.JSON(), nullable=False),
        sa.Column("status", sa.String(length=20), nullable=False),
        sa.Column("created_by_user_id", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.CheckConstraint("reference_role IN ('identity_portrait','turnaround','expression','wardrobe','movement','approved_render','previous_shot','voice_sample','other')", name="ck_character_reference_role"),
        sa.CheckConstraint("media_type IN ('image','video','audio')", name="ck_character_reference_media_type"),
        sa.CheckConstraint("status IN ('active','archived')", name="ck_character_reference_status"),
        sa.CheckConstraint("size_bytes > 0 AND version >= 1", name="ck_character_reference_size_version"),
        sa.UniqueConstraint("character_id", "label", "version", name="uq_character_reference_asset_version"),
        sa.UniqueConstraint("storage_key", name="uq_character_reference_storage_key"),
        sa.ForeignKeyConstraint(["project_id"], ["projects.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["character_id"], ["project_characters.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["created_by_user_id"], ["users.id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_character_reference_assets_character", "character_reference_assets", ["character_id", "status"])
    op.create_index("ix_character_reference_assets_project_created", "character_reference_assets", ["project_id", "created_at"])

    op.create_table(
        "character_visual_profile_references",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("revision_id", sa.Uuid(), nullable=False),
        sa.Column("asset_id", sa.Uuid(), nullable=False),
        sa.Column("usage_role", sa.String(length=32), nullable=False),
        sa.Column("order_index", sa.Integer(), nullable=False),
        sa.Column("notes", sa.Text(), nullable=False),
        sa.CheckConstraint("usage_role IN ('identity_portrait','turnaround','expression','wardrobe','movement','approved_render','previous_shot','voice_sample','other')", name="ck_character_visual_profile_reference_role"),
        sa.CheckConstraint("order_index >= 0", name="ck_character_visual_profile_reference_order"),
        sa.UniqueConstraint("revision_id", "asset_id", name="uq_character_visual_profile_reference_asset"),
        sa.ForeignKeyConstraint(["revision_id"], ["character_visual_profile_revisions.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["asset_id"], ["character_reference_assets.id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_character_visual_profile_references_revision", "character_visual_profile_references", ["revision_id", "order_index"])


def downgrade() -> None:
    op.drop_index("ix_character_visual_profile_references_revision", table_name="character_visual_profile_references")
    op.drop_table("character_visual_profile_references")
    op.drop_index("ix_character_reference_assets_project_created", table_name="character_reference_assets")
    op.drop_index("ix_character_reference_assets_character", table_name="character_reference_assets")
    op.drop_table("character_reference_assets")
    op.drop_index("ix_character_visual_profile_revisions_character", table_name="character_visual_profile_revisions")
    op.drop_table("character_visual_profile_revisions")
