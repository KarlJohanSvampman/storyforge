"""Add subtitle cues to editorial sequences."""

import sqlalchemy as sa
from alembic import op

revision = "0045_final_cut_subtitles"
down_revision = "0044_final_cut_video_render"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "subtitle_cues",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("sequence_id", sa.Uuid(), nullable=False),
        sa.Column("cue_order", sa.Integer(), nullable=False),
        sa.Column("start_ms", sa.Integer(), nullable=False),
        sa.Column("end_ms", sa.Integer(), nullable=False),
        sa.Column("speaker", sa.String(length=120), nullable=False, server_default=""),
        sa.Column("text", sa.Text(), nullable=False),
        sa.Column("created_by_user_id", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.CheckConstraint("cue_order >= 1", name="ck_subtitle_cues_order"),
        sa.CheckConstraint("start_ms >= 0 AND end_ms > start_ms", name="ck_subtitle_cues_time"),
        sa.ForeignKeyConstraint(["sequence_id"], ["edit_sequences.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["created_by_user_id"], ["users.id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("sequence_id", "cue_order", name="uq_subtitle_cues_sequence_order"),
    )
    op.create_index("ix_subtitle_cues_sequence_id", "subtitle_cues", ["sequence_id"])
    op.create_index("ix_subtitle_cues_sequence_start", "subtitle_cues", ["sequence_id", "start_ms"])


def downgrade() -> None:
    op.drop_index("ix_subtitle_cues_sequence_start", table_name="subtitle_cues")
    op.drop_index("ix_subtitle_cues_sequence_id", table_name="subtitle_cues")
    op.drop_table("subtitle_cues")
