"""Add explicit hero-frame selection to public project showcases."""

from alembic import op
import sqlalchemy as sa

revision = "0052_showcase_hero_frame"
down_revision = "0051_showcase_profile_analytics"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "project_showcase_profiles",
        sa.Column("hero_screenshot_index", sa.Integer(), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("project_showcase_profiles", "hero_screenshot_index")
