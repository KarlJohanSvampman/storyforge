"""Store immutable revisions aligning body and facial performances."""
from alembic import op
import sqlalchemy as sa

revision = "0031_performance_compositions"
down_revision = "0030_facial_capture_assets"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "performance_composition_revisions",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("composition_id", sa.Uuid(), nullable=False),
        sa.Column("revision", sa.Integer(), nullable=False),
        sa.Column("project_id", sa.Uuid(), nullable=False),
        sa.Column("scene_run_id", sa.Uuid(), nullable=False),
        sa.Column("cast_member_instance_id", sa.Uuid(), nullable=False),
        sa.Column("body_take_id", sa.Uuid(), nullable=False),
        sa.Column("facial_take_id", sa.Uuid(), nullable=False),
        sa.Column("body_offset_ms", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("facial_offset_ms", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("label", sa.String(length=160), nullable=False, server_default="Synchronized performance"),
        sa.Column("created_by_user_id", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.CheckConstraint("revision >= 1", name="ck_performance_composition_revision_number"),
        sa.CheckConstraint("body_offset_ms BETWEEN -3600000 AND 3600000", name="ck_performance_composition_body_offset"),
        sa.CheckConstraint("facial_offset_ms BETWEEN -3600000 AND 3600000", name="ck_performance_composition_facial_offset"),
        sa.ForeignKeyConstraint(["project_id"], ["projects.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["scene_run_id"], ["scene_runs.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["cast_member_instance_id"], ["cast_member_instances.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["body_take_id"], ["performance_takes.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["facial_take_id"], ["facial_performance_takes.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["created_by_user_id"], ["users.id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("composition_id", "revision", name="uq_performance_composition_revision"),
    )
    op.create_index("ix_performance_composition_revisions_composition_id", "performance_composition_revisions", ["composition_id"])
    op.create_index("ix_performance_composition_revisions_project_id", "performance_composition_revisions", ["project_id"])
    op.create_index("ix_performance_composition_run_cast", "performance_composition_revisions", ["scene_run_id", "cast_member_instance_id"])
    op.create_index("ix_performance_composition_created", "performance_composition_revisions", ["composition_id", "created_at"])


def downgrade() -> None:
    op.drop_index("ix_performance_composition_created", table_name="performance_composition_revisions")
    op.drop_index("ix_performance_composition_run_cast", table_name="performance_composition_revisions")
    op.drop_index("ix_performance_composition_revisions_project_id", table_name="performance_composition_revisions")
    op.drop_index("ix_performance_composition_revisions_composition_id", table_name="performance_composition_revisions")
    op.drop_table("performance_composition_revisions")
