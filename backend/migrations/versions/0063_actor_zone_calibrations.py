"""Add collaborative actor-zone calibration profiles."""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "0063_actor_zone_calibrations"
down_revision = "0062_title_typography"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "actor_zone_calibration_profiles",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("project_id", sa.Uuid(), nullable=False),
        sa.Column("cast_member_instance_id", sa.Uuid(), nullable=False),
        sa.Column("revision", sa.Integer(), nullable=False),
        sa.Column("profile_json", sa.JSON(), nullable=False),
        sa.Column("updated_by_user_id", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.CheckConstraint("revision >= 1", name="ck_actor_zone_calibration_revision"),
        sa.ForeignKeyConstraint(["project_id"], ["projects.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["cast_member_instance_id"], ["cast_member_instances.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["updated_by_user_id"], ["users.id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("project_id", "cast_member_instance_id", name="uq_actor_zone_calibration_project_cast"),
    )
    op.create_index(
        "ix_actor_zone_calibration_project",
        "actor_zone_calibration_profiles",
        ["project_id"],
    )


def downgrade() -> None:
    op.drop_index("ix_actor_zone_calibration_project", table_name="actor_zone_calibration_profiles")
    op.drop_table("actor_zone_calibration_profiles")
