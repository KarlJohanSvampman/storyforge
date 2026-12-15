"""Add reusable project extras and immutable scene layout snapshots."""

from alembic import op
import sqlalchemy as sa

revision = "0067_scene_layout_extras"
down_revision = "0066_scene_people_markers"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("scene_runs", sa.Column("environment_layout_snapshot", sa.JSON(), nullable=False, server_default=sa.text("'{}'")))
    op.create_table(
        "project_extras",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("project_id", sa.Uuid(), nullable=False),
        sa.Column("name", sa.String(length=160), nullable=False),
        sa.Column("description", sa.Text(), nullable=False, server_default=""),
        sa.Column("visual_description", sa.Text(), nullable=False, server_default=""),
        sa.Column("behavior_notes", sa.Text(), nullable=False, server_default=""),
        sa.Column("created_by_user_id", sa.Uuid(), nullable=False),
        sa.Column("status", sa.String(length=20), nullable=False, server_default="active"),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.CheckConstraint("status IN ('active', 'archived')", name="ck_project_extras_status"),
        sa.ForeignKeyConstraint(["project_id"], ["projects.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["created_by_user_id"], ["users.id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_project_extras_project_id", "project_extras", ["project_id"])


def downgrade() -> None:
    op.drop_index("ix_project_extras_project_id", table_name="project_extras")
    op.drop_table("project_extras")
    op.drop_column("scene_runs", "environment_layout_snapshot")