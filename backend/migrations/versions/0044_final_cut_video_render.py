"""Allow FFmpeg Final Cut assembly jobs."""
from alembic import op

revision = "0044_final_cut_video_render"
down_revision = "0043_final_cut_rendered_assets"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.drop_constraint("ck_video_render_jobs_source", "video_render_jobs", type_="check")
    op.create_check_constraint(
        "ck_video_render_jobs_source",
        "video_render_jobs",
        "render_source IN ('webm_upload', 'headless_animatic', 'headless_3d', 'final_cut')",
    )


def downgrade() -> None:
    op.drop_constraint("ck_video_render_jobs_source", "video_render_jobs", type_="check")
    op.create_check_constraint(
        "ck_video_render_jobs_source",
        "video_render_jobs",
        "render_source IN ('webm_upload', 'headless_animatic', 'headless_3d')",
    )
