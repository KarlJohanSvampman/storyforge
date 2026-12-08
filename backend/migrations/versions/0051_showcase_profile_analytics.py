"""Track privacy-preserving public showcase view totals."""

from alembic import op
import sqlalchemy as sa

revision = "0051_showcase_profile_analytics"
down_revision = "0050_supported_transition_check"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "project_showcase_profiles",
        sa.Column("view_count", sa.Integer(), server_default="0", nullable=False),
    )
    op.add_column(
        "project_showcase_profiles",
        sa.Column("last_viewed_at", sa.DateTime(timezone=True), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("project_showcase_profiles", "last_viewed_at")
    op.drop_column("project_showcase_profiles", "view_count")
