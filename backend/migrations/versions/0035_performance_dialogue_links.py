"""Link synchronized performance compositions to immutable screenplay dialogue lines."""
from alembic import op
import sqlalchemy as sa

revision = "0035_performance_dialogue_links"
down_revision = "0034_camera_track_revisions"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "performance_composition_revisions",
        sa.Column("dialogue_element_id", sa.Uuid(), nullable=True),
    )
    op.create_foreign_key(
        "fk_performance_composition_dialogue_element",
        "performance_composition_revisions",
        "scene_script_elements",
        ["dialogue_element_id"],
        ["id"],
        ondelete="RESTRICT",
    )


def downgrade() -> None:
    op.drop_constraint(
        "fk_performance_composition_dialogue_element",
        "performance_composition_revisions",
        type_="foreignkey",
    )
    op.drop_column("performance_composition_revisions", "dialogue_element_id")
