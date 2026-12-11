"""Persist scene-specific people and crowd markers on scene runs."""

from alembic import op
import sqlalchemy as sa

revision = "0066_scene_people_markers"
down_revision = "0065_environment_elements_layout"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "scene_runs",
        sa.Column("people_markers", sa.JSON(), nullable=False, server_default=sa.text("'[]'")),
    )


def downgrade() -> None:
    op.drop_column("scene_runs", "people_markers")
