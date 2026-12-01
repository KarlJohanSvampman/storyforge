"""Persist facial rig profiles and chunked facial performance takes."""
from alembic import op
import sqlalchemy as sa

revision = "0030_facial_capture_assets"
down_revision = "0029_asset_rig_profiles"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "production_asset_facial_rig_profiles",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("asset_id", sa.Uuid(), nullable=False),
        sa.Column("revision", sa.Integer(), nullable=False),
        sa.Column("rig_signature", sa.String(length=128), nullable=True),
        sa.Column("profile_json", sa.JSON(), nullable=False),
        sa.Column("updated_by_user_id", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.CheckConstraint("revision >= 1", name="ck_asset_facial_rig_profiles_revision"),
        sa.ForeignKeyConstraint(["asset_id"], ["production_assets.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["updated_by_user_id"], ["users.id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("asset_id", "revision", name="uq_asset_facial_rig_profiles_revision"),
    )
    op.create_index("ix_asset_facial_rig_profiles_asset_id", "production_asset_facial_rig_profiles", ["asset_id"])
    op.create_index("ix_asset_facial_rig_profiles_asset_created", "production_asset_facial_rig_profiles", ["asset_id", "created_at"])

    op.create_table(
        "facial_performance_takes",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("scene_run_id", sa.Uuid(), nullable=False),
        sa.Column("cast_member_instance_id", sa.Uuid(), nullable=False),
        sa.Column("title", sa.String(length=160), nullable=False),
        sa.Column("status", sa.String(length=20), nullable=False),
        sa.Column("duration_ms", sa.Integer(), nullable=True),
        sa.Column("sample_count", sa.Integer(), nullable=False),
        sa.Column("metadata_json", sa.JSON(), nullable=False),
        sa.Column("created_by_user_id", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("finalized_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint("status IN ('recording', 'finalized')", name="ck_facial_performance_takes_status"),
        sa.CheckConstraint("duration_ms IS NULL OR duration_ms >= 0", name="ck_facial_performance_takes_duration"),
        sa.CheckConstraint("sample_count >= 0", name="ck_facial_performance_takes_sample_count"),
        sa.ForeignKeyConstraint(["scene_run_id"], ["scene_runs.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["cast_member_instance_id"], ["cast_member_instances.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["created_by_user_id"], ["users.id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_facial_performance_takes_scene_run_id", "facial_performance_takes", ["scene_run_id"])
    op.create_index("ix_facial_performance_takes_cast_member_instance_id", "facial_performance_takes", ["cast_member_instance_id"])
    op.create_index("ix_facial_performance_takes_run_created", "facial_performance_takes", ["scene_run_id", "created_at"])

    op.create_table(
        "facial_performance_chunks",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("take_id", sa.Uuid(), nullable=False),
        sa.Column("chunk_index", sa.Integer(), nullable=False),
        sa.Column("storage_key", sa.String(length=500), nullable=False),
        sa.Column("sha256", sa.String(length=64), nullable=False),
        sa.Column("size_bytes", sa.Integer(), nullable=False),
        sa.Column("sample_count", sa.Integer(), nullable=False),
        sa.Column("start_timestamp_ms", sa.Integer(), nullable=False),
        sa.Column("end_timestamp_ms", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.CheckConstraint("chunk_index >= 0", name="ck_facial_performance_chunks_index"),
        sa.CheckConstraint("sample_count > 0", name="ck_facial_performance_chunks_sample_count"),
        sa.CheckConstraint("size_bytes > 0", name="ck_facial_performance_chunks_size"),
        sa.ForeignKeyConstraint(["take_id"], ["facial_performance_takes.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("take_id", "chunk_index", name="uq_facial_performance_chunks_take_index"),
        sa.UniqueConstraint("storage_key"),
    )
    op.create_index("ix_facial_performance_chunks_take_index", "facial_performance_chunks", ["take_id", "chunk_index"])


def downgrade() -> None:
    op.drop_index("ix_facial_performance_chunks_take_index", table_name="facial_performance_chunks")
    op.drop_table("facial_performance_chunks")
    op.drop_index("ix_facial_performance_takes_run_created", table_name="facial_performance_takes")
    op.drop_index("ix_facial_performance_takes_cast_member_instance_id", table_name="facial_performance_takes")
    op.drop_index("ix_facial_performance_takes_scene_run_id", table_name="facial_performance_takes")
    op.drop_table("facial_performance_takes")
    op.drop_index("ix_asset_facial_rig_profiles_asset_created", table_name="production_asset_facial_rig_profiles")
    op.drop_index("ix_asset_facial_rig_profiles_asset_id", table_name="production_asset_facial_rig_profiles")
    op.drop_table("production_asset_facial_rig_profiles")
