"""Add queued multilingual phoneme alignment jobs."""
from alembic import op
import sqlalchemy as sa

revision = "0036_phoneme_alignment_jobs"
down_revision = "0035_performance_dialogue_links"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "phoneme_alignment_jobs",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("project_id", sa.Uuid(), nullable=False),
        sa.Column("composition_id", sa.Uuid(), nullable=False),
        sa.Column("composition_revision_id", sa.Uuid(), nullable=False),
        sa.Column("voice_asset_id", sa.Uuid(), nullable=False),
        sa.Column("voice_storage_key", sa.String(length=500), nullable=False),
        sa.Column("dialogue_text", sa.Text(), nullable=False),
        sa.Column("language_code", sa.String(length=2), nullable=False),
        sa.Column("status", sa.String(length=20), nullable=False),
        sa.Column("phonemes", sa.JSON(), nullable=True),
        sa.Column("aligner_name", sa.String(length=80), nullable=True),
        sa.Column("model_name", sa.String(length=120), nullable=True),
        sa.Column("error_message", sa.Text(), nullable=False, server_default=""),
        sa.Column("created_by_user_id", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint("language_code IN ('en', 'sv')", name="ck_phoneme_alignment_language"),
        sa.CheckConstraint("status IN ('queued', 'processing', 'completed', 'failed')", name="ck_phoneme_alignment_status"),
        sa.ForeignKeyConstraint(["project_id"], ["projects.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["composition_revision_id"], ["performance_composition_revisions.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["voice_asset_id"], ["production_media_assets.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["created_by_user_id"], ["users.id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_phoneme_alignment_jobs_project_created", "phoneme_alignment_jobs", ["project_id", "created_at"])
    op.create_index("ix_phoneme_alignment_jobs_status_created", "phoneme_alignment_jobs", ["status", "created_at"])
    op.create_index("ix_phoneme_alignment_jobs_composition", "phoneme_alignment_jobs", ["composition_id", "created_at"])


def downgrade() -> None:
    op.drop_index("ix_phoneme_alignment_jobs_composition", table_name="phoneme_alignment_jobs")
    op.drop_index("ix_phoneme_alignment_jobs_status_created", table_name="phoneme_alignment_jobs")
    op.drop_index("ix_phoneme_alignment_jobs_project_created", table_name="phoneme_alignment_jobs")
    op.drop_table("phoneme_alignment_jobs")
