"""Add idea-first public project profiles, selected trailers and audience feedback."""

from alembic import op
import sqlalchemy as sa

revision = "0048_idea_first_showcase"
down_revision = "0047_final_cut_title_cards"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "project_showcase_profiles",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("project_id", sa.Uuid(), nullable=False),
        sa.Column("slug", sa.String(length=220), nullable=False),
        sa.Column("visibility", sa.String(length=20), server_default="private", nullable=False),
        sa.Column("tagline", sa.String(length=300), server_default="", nullable=False),
        sa.Column("synopsis", sa.Text(), server_default="", nullable=False),
        sa.Column("selected_trailer_ids", sa.JSON(), server_default=sa.text("'[]'"), nullable=False),
        sa.Column("screenshots", sa.JSON(), server_default=sa.text("'[]'"), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.CheckConstraint("visibility IN ('private', 'unlisted', 'public')", name="ck_showcase_visibility"),
        sa.CheckConstraint("length(trim(slug)) > 0", name="ck_showcase_slug_nonempty"),
        sa.ForeignKeyConstraint(["project_id"], ["projects.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("project_id", name="uq_showcase_project"),
        sa.UniqueConstraint("slug", name="uq_showcase_slug"),
    )
    op.create_index("ix_project_showcase_profiles_project_id", "project_showcase_profiles", ["project_id"])
    op.create_index("ix_showcase_visibility_updated", "project_showcase_profiles", ["visibility", "updated_at"])

    op.create_table(
        "showcase_ratings",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("profile_id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("subject_type", sa.String(length=20), nullable=False),
        sa.Column("subject_key", sa.String(length=80), nullable=False),
        sa.Column("trailer_asset_id", sa.Uuid(), nullable=True),
        sa.Column("score", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.CheckConstraint("subject_type IN ('idea', 'trailer')", name="ck_showcase_rating_subject"),
        sa.CheckConstraint("(subject_type = 'idea' AND trailer_asset_id IS NULL AND subject_key = 'idea') OR (subject_type = 'trailer' AND trailer_asset_id IS NOT NULL AND subject_key <> 'idea')", name="ck_showcase_rating_target"),
        sa.CheckConstraint("score >= 1 AND score <= 10", name="ck_showcase_rating_score"),
        sa.ForeignKeyConstraint(["profile_id"], ["project_showcase_profiles.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["trailer_asset_id"], ["production_video_assets.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("profile_id", "user_id", "subject_key", name="uq_showcase_rating_user_target"),
    )
    op.create_index("ix_showcase_ratings_profile_id", "showcase_ratings", ["profile_id"])
    op.create_index("ix_showcase_ratings_user_id", "showcase_ratings", ["user_id"])
    op.create_index("ix_showcase_ratings_profile_subject", "showcase_ratings", ["profile_id", "subject_type", "subject_key"])

    op.create_table(
        "showcase_reviews",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("profile_id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("subject_type", sa.String(length=20), nullable=False),
        sa.Column("subject_key", sa.String(length=80), nullable=False),
        sa.Column("trailer_asset_id", sa.Uuid(), nullable=True),
        sa.Column("body", sa.Text(), nullable=False),
        sa.Column("status", sa.String(length=20), server_default="visible", nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.CheckConstraint("subject_type IN ('idea', 'trailer')", name="ck_showcase_review_subject"),
        sa.CheckConstraint("(subject_type = 'idea' AND trailer_asset_id IS NULL AND subject_key = 'idea') OR (subject_type = 'trailer' AND trailer_asset_id IS NOT NULL AND subject_key <> 'idea')", name="ck_showcase_review_target"),
        sa.CheckConstraint("status IN ('visible', 'hidden')", name="ck_showcase_review_status"),
        sa.ForeignKeyConstraint(["profile_id"], ["project_showcase_profiles.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["trailer_asset_id"], ["production_video_assets.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("profile_id", "user_id", "subject_key", name="uq_showcase_review_user_target"),
    )
    op.create_index("ix_showcase_reviews_profile_id", "showcase_reviews", ["profile_id"])
    op.create_index("ix_showcase_reviews_user_id", "showcase_reviews", ["user_id"])
    op.create_index("ix_showcase_reviews_profile_subject", "showcase_reviews", ["profile_id", "subject_type", "subject_key", "status"])


def downgrade() -> None:
    op.drop_index("ix_showcase_reviews_profile_subject", table_name="showcase_reviews")
    op.drop_index("ix_showcase_reviews_user_id", table_name="showcase_reviews")
    op.drop_index("ix_showcase_reviews_profile_id", table_name="showcase_reviews")
    op.drop_table("showcase_reviews")
    op.drop_index("ix_showcase_ratings_profile_subject", table_name="showcase_ratings")
    op.drop_index("ix_showcase_ratings_user_id", table_name="showcase_ratings")
    op.drop_index("ix_showcase_ratings_profile_id", table_name="showcase_ratings")
    op.drop_table("showcase_ratings")
    op.drop_index("ix_showcase_visibility_updated", table_name="project_showcase_profiles")
    op.drop_index("ix_project_showcase_profiles_project_id", table_name="project_showcase_profiles")
    op.drop_table("project_showcase_profiles")
