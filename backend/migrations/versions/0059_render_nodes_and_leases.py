"""Add Render Node registry and leased scene-job scheduling."""

from alembic import op
import sqlalchemy as sa

revision = "0059_render_nodes_and_leases"
down_revision = "0058_scene_render_queue"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "render_nodes",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("name", sa.String(length=120), nullable=False),
        sa.Column("token_sha256", sa.String(length=64), nullable=False),
        sa.Column("status", sa.String(length=20), nullable=False, server_default="online"),
        sa.Column("supported_models", sa.JSON(), nullable=False, server_default="[]"),
        sa.Column("capabilities", sa.JSON(), nullable=False, server_default="[]"),
        sa.Column("hardware_info", sa.JSON(), nullable=False, server_default="{}"),
        sa.Column("max_parallel_jobs", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("last_heartbeat_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.CheckConstraint("status IN ('online', 'offline', 'disabled')", name="ck_render_nodes_status"),
        sa.CheckConstraint("max_parallel_jobs >= 1", name="ck_render_nodes_parallelism"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("name", name="uq_render_nodes_name"),
        sa.UniqueConstraint("token_sha256", name="uq_render_nodes_token_sha256"),
    )
    op.create_index("ix_render_nodes_status_heartbeat", "render_nodes", ["status", "last_heartbeat_at"])

    with op.batch_alter_table("scene_render_jobs") as batch:
        batch.drop_constraint("ck_scene_render_jobs_status", type_="check")
        batch.create_check_constraint(
            "ck_scene_render_jobs_status",
            "status IN ('queued', 'assigned', 'rendering', 'completed', 'failed', 'cancelled')",
        )
        batch.add_column(sa.Column("requested_model", sa.String(length=160), nullable=True))
        batch.add_column(sa.Column("required_capabilities", sa.JSON(), nullable=False, server_default="[]"))
        batch.add_column(sa.Column("node_id", sa.Uuid(), nullable=True))
        batch.add_column(sa.Column("lease_token_hash", sa.String(length=64), nullable=True))
        batch.add_column(sa.Column("lease_expires_at", sa.DateTime(timezone=True), nullable=True))
        batch.add_column(sa.Column("assigned_at", sa.DateTime(timezone=True), nullable=True))
        batch.add_column(sa.Column("attempt_count", sa.Integer(), nullable=False, server_default="0"))
        batch.add_column(sa.Column("result_json", sa.JSON(), nullable=True))
        batch.create_foreign_key("fk_scene_render_jobs_node_id_render_nodes", "render_nodes", ["node_id"], ["id"], ondelete="SET NULL")

    op.create_index("ix_scene_render_jobs_node_id", "scene_render_jobs", ["node_id"])


def downgrade() -> None:
    op.drop_index("ix_scene_render_jobs_node_id", table_name="scene_render_jobs")
    with op.batch_alter_table("scene_render_jobs") as batch:
        batch.drop_constraint("fk_scene_render_jobs_node_id_render_nodes", type_="foreignkey")
        batch.drop_column("result_json")
        batch.drop_column("attempt_count")
        batch.drop_column("assigned_at")
        batch.drop_column("lease_expires_at")
        batch.drop_column("lease_token_hash")
        batch.drop_column("node_id")
        batch.drop_column("required_capabilities")
        batch.drop_column("requested_model")
        batch.drop_constraint("ck_scene_render_jobs_status", type_="check")
        batch.create_check_constraint(
            "ck_scene_render_jobs_status",
            "status IN ('queued', 'rendering', 'completed', 'failed', 'cancelled')",
        )
    op.drop_index("ix_render_nodes_status_heartbeat", table_name="render_nodes")
    op.drop_table("render_nodes")
