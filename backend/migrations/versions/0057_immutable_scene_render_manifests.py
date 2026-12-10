"""Add immutable scene render manifest snapshots."""

from alembic import op
import sqlalchemy as sa

revision = "0057_immutable_scene_render_manifests"
down_revision = "0056_scene_scoped_edit_sequences"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "scene_render_manifests",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("project_id", sa.Uuid(), nullable=False),
        sa.Column("scene_id", sa.Uuid(), nullable=False),
        sa.Column("sequence_id", sa.Uuid(), nullable=False),
        sa.Column("edit_export_id", sa.Uuid(), nullable=False),
        sa.Column("sequence_revision", sa.Integer(), nullable=False),
        sa.Column("manifest_json", sa.JSON(), nullable=False),
        sa.Column("manifest_sha256", sa.String(length=64), nullable=False),
        sa.Column("duration_ms", sa.Integer(), nullable=False),
        sa.Column("target_duration_ms", sa.Integer(), nullable=True),
        sa.Column("created_by_user_id", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.CheckConstraint("duration_ms > 0", name="ck_scene_render_manifests_duration"),
        sa.CheckConstraint("target_duration_ms IS NULL OR target_duration_ms > 0", name="ck_scene_render_manifests_target_duration"),
        sa.ForeignKeyConstraint(["project_id"], ["projects.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["scene_id"], ["storyboard_scenes.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["sequence_id"], ["edit_sequences.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["edit_export_id"], ["edit_exports.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["created_by_user_id"], ["users.id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("edit_export_id", name="uq_scene_render_manifests_export"),
    )
    op.create_index("ix_scene_render_manifests_project_id", "scene_render_manifests", ["project_id"])
    op.create_index("ix_scene_render_manifests_scene_id", "scene_render_manifests", ["scene_id"])
    op.create_index("ix_scene_render_manifests_sequence_id", "scene_render_manifests", ["sequence_id"])
    op.create_index("ix_scene_render_manifests_scene_created", "scene_render_manifests", ["scene_id", "created_at"])


def downgrade() -> None:
    op.drop_index("ix_scene_render_manifests_scene_created", table_name="scene_render_manifests")
    op.drop_index("ix_scene_render_manifests_sequence_id", table_name="scene_render_manifests")
    op.drop_index("ix_scene_render_manifests_scene_id", table_name="scene_render_manifests")
    op.drop_index("ix_scene_render_manifests_project_id", table_name="scene_render_manifests")
    op.drop_table("scene_render_manifests")
