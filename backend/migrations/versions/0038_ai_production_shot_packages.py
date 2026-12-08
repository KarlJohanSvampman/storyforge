"""Store immutable, checksummed AI production shot packages."""
from alembic import op
import sqlalchemy as sa

revision = "0038_ai_production_shot_packages"
down_revision = "0037_character_visual_identity"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "ai_production_shot_packages",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("project_id", sa.Uuid(), nullable=False),
        sa.Column("scene_run_id", sa.Uuid(), nullable=False),
        sa.Column("shot_key", sa.String(length=100), nullable=False),
        sa.Column("shot_order", sa.Integer(), nullable=False),
        sa.Column("revision", sa.Integer(), nullable=False),
        sa.Column("title", sa.String(length=200), nullable=False),
        sa.Column("duration_ms", sa.Integer(), nullable=False),
        sa.Column("status", sa.String(length=20), nullable=False, server_default="prepared"),
        sa.Column("manifest_json", sa.JSON(), nullable=False),
        sa.Column("manifest_sha256", sa.String(length=64), nullable=False),
        sa.Column("created_by_user_id", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.CheckConstraint("revision >= 1", name="ck_ai_shot_package_revision"),
        sa.CheckConstraint("shot_order >= 1", name="ck_ai_shot_package_order"),
        sa.CheckConstraint("duration_ms > 0", name="ck_ai_shot_package_duration"),
        sa.CheckConstraint("status IN ('prepared', 'queued', 'processing', 'generated', 'approved', 'rejected')", name="ck_ai_shot_package_status"),
        sa.ForeignKeyConstraint(["project_id"], ["projects.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["scene_run_id"], ["scene_runs.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["created_by_user_id"], ["users.id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("scene_run_id", "shot_key", "revision", name="uq_ai_shot_package_revision"),
    )
    op.create_index("ix_ai_production_shot_packages_project_id", "ai_production_shot_packages", ["project_id"])
    op.create_index("ix_ai_production_shot_packages_scene_run_id", "ai_production_shot_packages", ["scene_run_id"])
    op.create_index("ix_ai_shot_packages_project_created", "ai_production_shot_packages", ["project_id", "created_at"])
    op.create_index("ix_ai_shot_packages_run_order", "ai_production_shot_packages", ["scene_run_id", "shot_order", "revision"])


def downgrade() -> None:
    op.drop_index("ix_ai_shot_packages_run_order", table_name="ai_production_shot_packages")
    op.drop_index("ix_ai_shot_packages_project_created", table_name="ai_production_shot_packages")
    op.drop_index("ix_ai_production_shot_packages_scene_run_id", table_name="ai_production_shot_packages")
    op.drop_index("ix_ai_production_shot_packages_project_id", table_name="ai_production_shot_packages")
    op.drop_table("ai_production_shot_packages")
