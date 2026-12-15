"""Add reusable environment elements and stable layout map data."""

from alembic import op
import sqlalchemy as sa

revision = "0065_environment_elements_layout"
down_revision = "0064_environment_condition_presets"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "project_locations",
        sa.Column("environment_elements", sa.JSON(), nullable=False, server_default=sa.text("'[]'")),
    )
    op.add_column(
        "project_locations",
        sa.Column("layout_map", sa.JSON(), nullable=False, server_default=sa.text("'{}'")),
    )


def downgrade() -> None:
    op.drop_column("project_locations", "layout_map")
    op.drop_column("project_locations", "environment_elements")
