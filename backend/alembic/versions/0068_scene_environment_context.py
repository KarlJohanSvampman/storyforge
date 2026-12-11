"""Snapshot full environment context for prepared scene runs."""

from alembic import op
import sqlalchemy as sa

revision = "0068_scene_environment_context"
down_revision = "0067_scene_layout_extras"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "scene_runs",
        sa.Column(
            "environment_context_snapshot",
            sa.JSON(),
            nullable=False,
            server_default=sa.text("'{}'"),
        ),
    )


def downgrade() -> None:
    op.drop_column("scene_runs", "environment_context_snapshot")
