"""Add environment condition presets and per-scene condition selections."""

from alembic import op
import sqlalchemy as sa

revision = "0064_environment_condition_presets"
down_revision = "0063_environment_background_activity"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("project_locations", sa.Column("condition_presets", sa.JSON(), nullable=False, server_default=sa.text("'[]'")))
    op.add_column("storyboard_scenes", sa.Column("environment_conditions", sa.JSON(), nullable=False, server_default=sa.text("'{}'")))


def downgrade() -> None:
    op.drop_column("storyboard_scenes", "environment_conditions")
    op.drop_column("project_locations", "condition_presets")
