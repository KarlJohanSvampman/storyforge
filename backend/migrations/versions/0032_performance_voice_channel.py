"""Add optional voice audio channel to performance compositions."""
from alembic import op
import sqlalchemy as sa

revision = "0032_performance_voice_channel"
down_revision = "0031_performance_compositions"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "performance_composition_revisions",
        sa.Column("voice_asset_id", sa.Uuid(), nullable=True),
    )
    op.add_column(
        "performance_composition_revisions",
        sa.Column("voice_offset_ms", sa.Integer(), nullable=False, server_default="0"),
    )
    op.create_foreign_key(
        "fk_performance_composition_voice_asset",
        "performance_composition_revisions",
        "production_media_assets",
        ["voice_asset_id"],
        ["id"],
        ondelete="RESTRICT",
    )
    op.create_check_constraint(
        "ck_performance_composition_voice_offset",
        "performance_composition_revisions",
        "voice_offset_ms BETWEEN -3600000 AND 3600000",
    )


def downgrade() -> None:
    op.drop_constraint(
        "ck_performance_composition_voice_offset",
        "performance_composition_revisions",
        type_="check",
    )
    op.drop_constraint(
        "fk_performance_composition_voice_asset",
        "performance_composition_revisions",
        type_="foreignkey",
    )
    op.drop_column("performance_composition_revisions", "voice_offset_ms")
    op.drop_column("performance_composition_revisions", "voice_asset_id")
