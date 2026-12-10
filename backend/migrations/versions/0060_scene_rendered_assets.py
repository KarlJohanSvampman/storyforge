"""Add immutable rendered scene asset records."""
from alembic import op
import sqlalchemy as sa

revision = "0060_scene_rendered_assets"
down_revision = "0059_render_nodes_and_leases"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "scene_rendered_assets",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("project_id", sa.Uuid(), nullable=False),
        sa.Column("scene_id", sa.Uuid(), nullable=False),
        sa.Column("render_job_id", sa.Uuid(), nullable=False),
        sa.Column("manifest_id", sa.Uuid(), nullable=False),
        sa.Column("node_id", sa.Uuid(), nullable=True),
        sa.Column("original_filename", sa.String(length=255), nullable=False),
        sa.Column("content_type", sa.String(length=100), nullable=False, server_default="video/mp4"),
        sa.Column("size_bytes", sa.Integer(), nullable=False),
        sa.Column("sha256", sa.String(length=64), nullable=False),
        sa.Column("storage_key", sa.String(length=500), nullable=False),
        sa.Column("duration_ms", sa.Integer(), nullable=False),
        sa.Column("width", sa.Integer(), nullable=False),
        sa.Column("height", sa.Integer(), nullable=False),
        sa.Column("metadata_json", sa.JSON(), nullable=False, server_default="{}"),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.CheckConstraint("size_bytes > 0", name="ck_scene_rendered_assets_size"),
        sa.CheckConstraint("duration_ms > 0", name="ck_scene_rendered_assets_duration"),
        sa.CheckConstraint("width > 0 AND height > 0", name="ck_scene_rendered_assets_dimensions"),
        sa.ForeignKeyConstraint(["project_id"], ["projects.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["scene_id"], ["storyboard_scenes.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["render_job_id"], ["scene_render_jobs.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["manifest_id"], ["scene_render_manifests.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["node_id"], ["render_nodes.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("render_job_id", name="uq_scene_rendered_assets_job"),
        sa.UniqueConstraint("storage_key", name="uq_scene_rendered_assets_storage_key"),
    )
    op.create_index("ix_scene_rendered_assets_project_id", "scene_rendered_assets", ["project_id"])
    op.create_index("ix_scene_rendered_assets_scene_id", "scene_rendered_assets", ["scene_id"])
    op.create_index("ix_scene_rendered_assets_project_scene", "scene_rendered_assets", ["project_id", "scene_id", "created_at"])


def downgrade() -> None:
    op.drop_index("ix_scene_rendered_assets_project_scene", table_name="scene_rendered_assets")
    op.drop_index("ix_scene_rendered_assets_scene_id", table_name="scene_rendered_assets")
    op.drop_index("ix_scene_rendered_assets_project_id", table_name="scene_rendered_assets")
    op.drop_table("scene_rendered_assets")
