"""Add opt-in public visibility to persistent creator profiles."""

from alembic import op
import sqlalchemy as sa

revision = "0053_creator_profile_visibility"
down_revision = "0052_showcase_hero_frame"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "creator_profiles",
        sa.Column("visibility", sa.String(length=20), nullable=False, server_default="private"),
    )
    op.create_check_constraint(
        "ck_creator_profiles_visibility",
        "creator_profiles",
        "visibility IN ('private', 'public')",
    )


def downgrade() -> None:
    op.drop_constraint("ck_creator_profiles_visibility", "creator_profiles", type_="check")
    op.drop_column("creator_profiles", "visibility")
