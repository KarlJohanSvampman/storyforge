"""Persist capture clock and device metadata on performance takes."""
from alembic import op
import sqlalchemy as sa

revision = "0030_capture_metadata"
down_revision = "0029_asset_rig_profiles"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "performance_takes",
        sa.Column("capture_metadata", sa.JSON(), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("performance_takes", "capture_metadata")
