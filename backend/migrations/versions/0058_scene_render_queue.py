"""Add durable scene render queue and submission audit history."""

from alembic import op
import sqlalchemy as sa

revision = "0058_scene_render_queue"
down_revision = "0057_immutable_scene_render_manifests"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "scene_render_jobs",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("project_id", sa.Uuid(), nullable=False),
        sa.Column("scene_id", sa.Uuid(), nullable=False),
        sa.Column("manifest_id", sa.Uuid(), nullable=False),
        sa.Column("status", sa.String(length=20), nullable=False, server_default="queued"),
        sa.Column("revision_number", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("queue_position", sa.Integer(), nullable=False),
        sa.Column("progress", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("error_message", sa.Text(), nullable=False, server_default=""),
        sa.Column("submitted_by_user_id", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint("status IN ('queued', 'rendering', 'completed', 'failed', 'cancelled')", name="ck_scene_render_jobs_status"),
        sa.CheckConstraint("revision_number >= 1", name="ck_scene_render_jobs_revision"),
        sa.CheckConstraint("queue_position >= 1", name="ck_scene_render_jobs_queue_position"),
        sa.ForeignKeyConstraint(["project_id"], ["projects.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["scene_id"], ["storyboard_scenes.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["manifest_id"], ["scene_render_manifests.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["submitted_by_user_id"], ["users.id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_scene_render_jobs_project_id", "scene_render_jobs", ["project_id"])
    op.create_index("ix_scene_render_jobs_scene_id", "scene_render_jobs", ["scene_id"])
    op.create_index("ix_scene_render_jobs_manifest_id", "scene_render_jobs", ["manifest_id"])
    op.create_index("ix_scene_render_jobs_queue", "scene_render_jobs", ["status", "queue_position", "created_at"])
    op.create_index("ix_scene_render_jobs_scene_status", "scene_render_jobs", ["scene_id", "status"])
    op.create_index("ix_scene_render_jobs_project_created", "scene_render_jobs", ["project_id", "created_at"])

    op.create_table(
        "scene_render_job_submissions",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("job_id", sa.Uuid(), nullable=False),
        sa.Column("manifest_id", sa.Uuid(), nullable=False),
        sa.Column("revision_number", sa.Integer(), nullable=False),
        sa.Column("submitted_by_user_id", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.CheckConstraint("revision_number >= 1", name="ck_scene_render_job_submissions_revision"),
        sa.ForeignKeyConstraint(["job_id"], ["scene_render_jobs.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["manifest_id"], ["scene_render_manifests.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["submitted_by_user_id"], ["users.id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("job_id", "revision_number", name="uq_scene_render_job_submissions_revision"),
    )
    op.create_index("ix_scene_render_job_submissions_job_id", "scene_render_job_submissions", ["job_id"])


def downgrade() -> None:
    op.drop_index("ix_scene_render_job_submissions_job_id", table_name="scene_render_job_submissions")
    op.drop_table("scene_render_job_submissions")
    op.drop_index("ix_scene_render_jobs_project_created", table_name="scene_render_jobs")
    op.drop_index("ix_scene_render_jobs_scene_status", table_name="scene_render_jobs")
    op.drop_index("ix_scene_render_jobs_queue", table_name="scene_render_jobs")
    op.drop_index("ix_scene_render_jobs_manifest_id", table_name="scene_render_jobs")
    op.drop_index("ix_scene_render_jobs_scene_id", table_name="scene_render_jobs")
    op.drop_index("ix_scene_render_jobs_project_id", table_name="scene_render_jobs")
    op.drop_table("scene_render_jobs")
