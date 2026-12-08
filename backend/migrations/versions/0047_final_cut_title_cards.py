"""Add independent Final Cut title cards."""

import sqlalchemy as sa
from alembic import op

revision = "0047_final_cut_title_cards"
down_revision = "0046_audio_automation"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "title_cards",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("sequence_id", sa.Uuid(), nullable=False),
        sa.Column("start_ms", sa.Integer(), nullable=False),
        sa.Column("end_ms", sa.Integer(), nullable=False),
        sa.Column("kind", sa.String(length=20), nullable=False, server_default="intertitle"),
        sa.Column("title", sa.String(length=240), nullable=False),
        sa.Column("subtitle", sa.String(length=500), nullable=False, server_default=""),
        sa.Column("style", sa.String(length=20), nullable=False, server_default="cinematic"),
        sa.Column("background_color", sa.String(length=7), nullable=False, server_default="#08090d"),
        sa.Column("text_color", sa.String(length=7), nullable=False, server_default="#ffffff"),
        sa.Column("created_by_user_id", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.CheckConstraint("start_ms >= 0 AND end_ms > start_ms", name="ck_title_cards_time"),
        sa.CheckConstraint("kind IN ('opening', 'intertitle', 'closing')", name="ck_title_cards_kind"),
        sa.CheckConstraint("style IN ('cinematic', 'minimal', 'credits')", name="ck_title_cards_style"),
        sa.ForeignKeyConstraint(["sequence_id"], ["edit_sequences.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["created_by_user_id"], ["users.id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_title_cards_sequence_id", "title_cards", ["sequence_id"])
    op.create_index("ix_title_cards_sequence_start", "title_cards", ["sequence_id", "start_ms"])


def downgrade() -> None:
    op.drop_index("ix_title_cards_sequence_start", table_name="title_cards")
    op.drop_index("ix_title_cards_sequence_id", table_name="title_cards")
    op.drop_table("title_cards")
