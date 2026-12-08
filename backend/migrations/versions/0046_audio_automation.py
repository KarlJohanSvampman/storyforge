"""Add track gain automation and dialogue ducking settings."""

import sqlalchemy as sa
from alembic import op

revision = "0046_audio_automation"
down_revision = "0045_final_cut_subtitles"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "audio_tracks",
        sa.Column("gain_automation", sa.JSON(), nullable=False, server_default="[]"),
    )
    op.add_column(
        "audio_tracks",
        sa.Column("ducking", sa.JSON(), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("audio_tracks", "ducking")
    op.drop_column("audio_tracks", "gain_automation")
