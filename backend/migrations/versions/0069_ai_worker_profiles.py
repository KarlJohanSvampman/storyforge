"""Register safe metadata for profiles advertised by AI generation workers."""

from alembic import op
import sqlalchemy as sa

revision = "0069_ai_worker_profiles"
down_revision = "0068_scene_environment_context"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "ai_worker_profiles",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("worker_id", sa.String(length=120), nullable=False),
        sa.Column("worker_name", sa.String(length=120), nullable=False),
        sa.Column("profile_id", sa.String(length=64), nullable=False),
        sa.Column("profile_name", sa.String(length=160), nullable=False),
        sa.Column("model_name", sa.String(length=160), nullable=False),
        sa.Column("default_profile_id", sa.String(length=64), nullable=False),
        sa.Column("default_parameters", sa.JSON(), nullable=False),
        sa.Column("last_seen_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("worker_id", "profile_id", name="uq_ai_worker_profiles_worker_profile"),
    )
    op.create_index("ix_ai_worker_profiles_last_seen", "ai_worker_profiles", ["last_seen_at"])


def downgrade() -> None:
    op.drop_index("ix_ai_worker_profiles_last_seen", table_name="ai_worker_profiles")
    op.drop_table("ai_worker_profiles")
