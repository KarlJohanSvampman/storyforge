"""Add generated video storage metadata to AI production jobs."""
from alembic import op
import sqlalchemy as sa

revision = "0040_ai_production_outputs"
down_revision = "0039_ai_production_jobs"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("ai_production_jobs", sa.Column("output_storage_key", sa.String(500), nullable=True))
    op.add_column("ai_production_jobs", sa.Column("output_filename", sa.String(255), nullable=True))
    op.add_column("ai_production_jobs", sa.Column("output_content_type", sa.String(100), nullable=True))
    op.add_column("ai_production_jobs", sa.Column("output_size_bytes", sa.Integer(), nullable=True))
    op.add_column("ai_production_jobs", sa.Column("output_sha256", sa.String(64), nullable=True))
    op.add_column("ai_production_jobs", sa.Column("output_duration_ms", sa.Integer(), nullable=True))
    op.add_column("ai_production_jobs", sa.Column("output_width", sa.Integer(), nullable=True))
    op.add_column("ai_production_jobs", sa.Column("output_height", sa.Integer(), nullable=True))
    op.create_unique_constraint("uq_ai_production_jobs_output_storage_key", "ai_production_jobs", ["output_storage_key"])


def downgrade() -> None:
    op.drop_constraint("uq_ai_production_jobs_output_storage_key", "ai_production_jobs", type_="unique")
    op.drop_column("ai_production_jobs", "output_height")
    op.drop_column("ai_production_jobs", "output_width")
    op.drop_column("ai_production_jobs", "output_duration_ms")
    op.drop_column("ai_production_jobs", "output_sha256")
    op.drop_column("ai_production_jobs", "output_size_bytes")
    op.drop_column("ai_production_jobs", "output_content_type")
    op.drop_column("ai_production_jobs", "output_filename")
    op.drop_column("ai_production_jobs", "output_storage_key")
