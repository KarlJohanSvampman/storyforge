"""Add explicit rendered-only final cut sequence mode."""
from alembic import op
import sqlalchemy as sa

revision = "0042_final_cut_sequence_type"
down_revision = "0041_editorial_ai_video_sources"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "edit_sequences",
        sa.Column("sequence_type", sa.String(length=20), nullable=False, server_default="production"),
    )
    op.create_check_constraint(
        "ck_edit_sequences_type",
        "edit_sequences",
        "sequence_type IN ('production', 'final_cut')",
    )


def downgrade() -> None:
    op.drop_constraint("ck_edit_sequences_type", "edit_sequences", type_="check")
    op.drop_column("edit_sequences", "sequence_type")
