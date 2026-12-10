"""Add independent typography controls to Final Cut titles and subtitles."""

from alembic import op
import sqlalchemy as sa

revision = "0062_title_typography"
down_revision = "0061_final_cut_master_gate"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("title_cards", sa.Column("subtitle_color", sa.String(length=7), nullable=False, server_default="#ffffff"))
    op.add_column("title_cards", sa.Column("font_family", sa.String(length=12), nullable=False, server_default="sans"))
    op.add_column("title_cards", sa.Column("font_weight", sa.String(length=12), nullable=False, server_default="normal"))
    op.add_column("title_cards", sa.Column("title_font_size", sa.Integer(), nullable=False, server_default="64"))
    op.add_column("title_cards", sa.Column("subtitle_font_size", sa.Integer(), nullable=False, server_default="30"))
    op.add_column("title_cards", sa.Column("alignment", sa.String(length=12), nullable=False, server_default="center"))
    op.add_column("title_cards", sa.Column("vertical_position", sa.String(length=12), nullable=False, server_default="center"))
    op.create_check_constraint("ck_title_cards_font_family", "title_cards", "font_family IN ('sans', 'serif', 'mono')")
    op.create_check_constraint("ck_title_cards_font_weight", "title_cards", "font_weight IN ('normal', 'bold')")
    op.create_check_constraint("ck_title_cards_font_sizes", "title_cards", "title_font_size BETWEEN 18 AND 180 AND subtitle_font_size BETWEEN 12 AND 100")
    op.create_check_constraint("ck_title_cards_alignment", "title_cards", "alignment IN ('left', 'center', 'right')")
    op.create_check_constraint("ck_title_cards_vertical_position", "title_cards", "vertical_position IN ('top', 'center', 'bottom')")


def downgrade() -> None:
    op.drop_constraint("ck_title_cards_vertical_position", "title_cards", type_="check")
    op.drop_constraint("ck_title_cards_alignment", "title_cards", type_="check")
    op.drop_constraint("ck_title_cards_font_sizes", "title_cards", type_="check")
    op.drop_constraint("ck_title_cards_font_weight", "title_cards", type_="check")
    op.drop_constraint("ck_title_cards_font_family", "title_cards", type_="check")
    for column in ("vertical_position", "alignment", "subtitle_font_size", "title_font_size", "font_weight", "font_family", "subtitle_color"):
        op.drop_column("title_cards", column)
