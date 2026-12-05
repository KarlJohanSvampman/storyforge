"""Store append-only editorial camera track revisions for immutable takes."""
from alembic import op
import sqlalchemy as sa

revision = "0031_camera_track_revisions"
down_revision = "0030_capture_metadata"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "camera_track_revisions",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("take_id", sa.Uuid(), nullable=False),
        sa.Column("revision", sa.Integer(), nullable=False),
        sa.Column("keyframes", sa.JSON(), nullable=False),
        sa.Column("created_by_user_id", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.CheckConstraint("revision >= 1", name="ck_camera_track_revisions_positive_revision"),
        sa.ForeignKeyConstraint(["take_id"], ["performance_takes.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["created_by_user_id"], ["users.id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("take_id", "revision", name="uq_camera_track_revisions_take_revision"),
    )
    op.create_index(
        "ix_camera_track_revisions_take_revision",
        "camera_track_revisions",
        ["take_id", "revision"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index("ix_camera_track_revisions_take_revision", table_name="camera_track_revisions")
    op.drop_table("camera_track_revisions")
