"""Add durable jobs for standalone AI video generation workers."""
from alembic import op
import sqlalchemy as sa

revision = "0039_ai_production_jobs"
down_revision = "0038_ai_production_shot_packages"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "ai_production_jobs",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("project_id", sa.Uuid(), nullable=False),
        sa.Column("package_id", sa.Uuid(), nullable=False),
        sa.Column("attempt", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("idempotency_key", sa.String(160), nullable=False),
        sa.Column("status", sa.String(24), nullable=False, server_default="queued"),
        sa.Column("progress", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("remote_job_id", sa.String(200), nullable=True),
        sa.Column("provider_name", sa.String(100), nullable=True),
        sa.Column("model_name", sa.String(160), nullable=True),
        sa.Column("result_json", sa.JSON(), nullable=True),
        sa.Column("error_message", sa.Text(), nullable=False, server_default=""),
        sa.Column("created_by_user_id", sa.Uuid(), nullable=False),
        sa.Column("reviewed_by_user_id", sa.Uuid(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("claimed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("reviewed_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint("status IN ('queued', 'claimed', 'processing', 'review', 'approved', 'rejected', 'failed', 'cancel_requested', 'cancelled')", name="ck_ai_production_job_status"),
        sa.CheckConstraint("progress >= 0 AND progress <= 100", name="ck_ai_production_job_progress"),
        sa.ForeignKeyConstraint(["project_id"], ["projects.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["package_id"], ["ai_production_shot_packages.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["created_by_user_id"], ["users.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["reviewed_by_user_id"], ["users.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("idempotency_key", name="uq_ai_production_job_idempotency"),
    )
    op.create_index("ix_ai_production_jobs_project_id", "ai_production_jobs", ["project_id"])
    op.create_index("ix_ai_production_jobs_package_id", "ai_production_jobs", ["package_id"])
    op.create_index("ix_ai_production_jobs_remote_job_id", "ai_production_jobs", ["remote_job_id"])
    op.create_index("ix_ai_production_jobs_project_created", "ai_production_jobs", ["project_id", "created_at"])
    op.create_index("ix_ai_production_jobs_status_created", "ai_production_jobs", ["status", "created_at"])
    op.create_index("ix_ai_production_jobs_package_attempt", "ai_production_jobs", ["package_id", "attempt"])


def downgrade() -> None:
    op.drop_index("ix_ai_production_jobs_package_attempt", table_name="ai_production_jobs")
    op.drop_index("ix_ai_production_jobs_status_created", table_name="ai_production_jobs")
    op.drop_index("ix_ai_production_jobs_project_created", table_name="ai_production_jobs")
    op.drop_index("ix_ai_production_jobs_remote_job_id", table_name="ai_production_jobs")
    op.drop_index("ix_ai_production_jobs_package_id", table_name="ai_production_jobs")
    op.drop_index("ix_ai_production_jobs_project_id", table_name="ai_production_jobs")
    op.drop_table("ai_production_jobs")
