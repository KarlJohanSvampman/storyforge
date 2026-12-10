"""Add reusable background activity profiles to project environments."""

from alembic import op
import sqlalchemy as sa

revision = "0063_environment_background_activity"
down_revision = "0062_title_typography"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "project_locations",
        sa.Column(
            "background_activity_profiles",
            sa.JSON(),
            nullable=False,
            server_default=sa.text("'[]'"),
        ),
    )


def downgrade() -> None:
    op.drop_column("project_locations", "background_activity_profiles")
