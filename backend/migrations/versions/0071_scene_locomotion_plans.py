"""Persist versioned procedural locomotion plans on scene runs."""

from alembic import op
import sqlalchemy as sa


revision = "0071_scene_locomotion_plans"
down_revision = "0070_character_first_project_roles"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "scene_runs",
        sa.Column("locomotion_plan_snapshot", sa.JSON(), nullable=False, server_default=sa.text("'{}'")),
    )


def downgrade() -> None:
    op.drop_column("scene_runs", "locomotion_plan_snapshot")
