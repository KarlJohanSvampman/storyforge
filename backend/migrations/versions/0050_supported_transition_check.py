"""Allow all transitions already supported by the editing API and renderer."""

from alembic import op

revision = "0050_supported_transition_check"
down_revision = "0049_showcase_review_moderation"
branch_labels = None
depends_on = None

SUPPORTED_TRANSITIONS = (
    "'cut', 'fade', 'dissolve', 'wipeleft', 'wiperight', 'slideleft', "
    "'slideright', 'smoothleft', 'smoothright', 'circleopen', 'circleclose', "
    "'fadeblack', 'fadewhite', 'pixelize'"
)


def upgrade() -> None:
    op.drop_constraint(
        "ck_edit_sequence_items_transition", "edit_sequence_items", type_="check",
    )
    op.create_check_constraint(
        "ck_edit_sequence_items_transition", "edit_sequence_items",
        f"transition IN ({SUPPORTED_TRANSITIONS})",
    )


def downgrade() -> None:
    op.drop_constraint(
        "ck_edit_sequence_items_transition", "edit_sequence_items", type_="check",
    )
    op.create_check_constraint(
        "ck_edit_sequence_items_transition", "edit_sequence_items",
        "transition IN ('cut', 'fade', 'dissolve')",
    )
