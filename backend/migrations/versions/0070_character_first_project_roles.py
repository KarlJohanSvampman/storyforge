"""Make project characters the single casting identity and retain sequel lineage."""

from alembic import op
import sqlalchemy as sa


revision = "0070_character_first_project_roles"
down_revision = "0069_ai_worker_profiles"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("project_characters", sa.Column("controller_type", sa.String(length=30), nullable=False, server_default="ai_agent"))
    op.add_column("project_characters", sa.Column("controller_user_id", sa.Uuid(), nullable=True))
    op.add_column("project_characters", sa.Column("control_mode", sa.String(length=20), nullable=False, server_default="autonomous"))
    op.add_column("project_characters", sa.Column("control_settings", sa.JSON(), nullable=False, server_default=sa.text("'{}'")))
    op.add_column("project_characters", sa.Column("source_project_id", sa.Uuid(), nullable=True))
    op.add_column("project_characters", sa.Column("source_character_id", sa.Uuid(), nullable=True))
    op.create_foreign_key(
        "fk_project_characters_controller_user_id_users",
        "project_characters", "users", ["controller_user_id"], ["id"], ondelete="RESTRICT",
    )
    op.create_check_constraint(
        "ck_project_characters_controller",
        "project_characters",
        "controller_type IN ('user', 'ai_agent', 'script_engine', 'system')",
    )
    op.create_unique_constraint(
        "uq_project_characters_import_source", "project_characters",
        ["project_id", "source_project_id", "source_character_id"],
    )
    op.create_check_constraint(
        "ck_project_characters_control_mode",
        "project_characters",
        "control_mode IN ('direct', 'command', 'assisted', 'autonomous', 'scripted')",
    )

    # Carry forward the effective settings from the previous casting layer.
    op.execute("""
        UPDATE project_characters AS character
        SET controller_type = COALESCE(
                (SELECT assignment.controller_type FROM casting_assignments AS assignment
                 WHERE assignment.character_id = character.id AND assignment.status = 'active'
                 ORDER BY assignment.updated_at DESC LIMIT 1),
                (SELECT settings.default_controller_type FROM project_performance_settings AS settings
                 WHERE settings.project_id = character.project_id LIMIT 1),
                'ai_agent'
            ),
            controller_user_id = (
                SELECT assignment.controller_user_id FROM casting_assignments AS assignment
                WHERE assignment.character_id = character.id AND assignment.status = 'active'
                ORDER BY assignment.updated_at DESC LIMIT 1
            ),
            control_mode = COALESCE(
                (SELECT assignment.control_mode FROM casting_assignments AS assignment
                 WHERE assignment.character_id = character.id AND assignment.status = 'active'
                 ORDER BY assignment.updated_at DESC LIMIT 1),
                (SELECT settings.default_control_mode FROM project_performance_settings AS settings
                 WHERE settings.project_id = character.project_id LIMIT 1),
                'autonomous'
            ),
            control_settings = COALESCE(
                (SELECT assignment.control_settings FROM casting_assignments AS assignment
                 WHERE assignment.character_id = character.id AND assignment.status = 'active'
                 ORDER BY assignment.updated_at DESC LIMIT 1),
                '{}'::json
            )
    """)

    # New scene runs no longer require a separate actor profile or casting row.
    # Keep the legacy foreign keys nullable so old takes and scene-run history remain intact.
    op.alter_column("cast_member_instances", "casting_assignment_id", existing_type=sa.Uuid(), nullable=True)
    op.alter_column("cast_member_instances", "actor_id", existing_type=sa.Uuid(), nullable=True)


def downgrade() -> None:
    connection = op.get_bind()
    null_legacy_links = connection.execute(sa.text(
        "SELECT COUNT(*) FROM cast_member_instances WHERE actor_id IS NULL OR casting_assignment_id IS NULL"
    )).scalar_one()
    if null_legacy_links:
        raise RuntimeError(
            "Cannot downgrade character-first scene runs: new character instances have no legacy actor/casting links."
        )
    op.alter_column("cast_member_instances", "actor_id", existing_type=sa.Uuid(), nullable=False)
    op.alter_column("cast_member_instances", "casting_assignment_id", existing_type=sa.Uuid(), nullable=False)
    op.drop_constraint("uq_project_characters_import_source", "project_characters", type_="unique")
    op.drop_constraint("ck_project_characters_control_mode", "project_characters", type_="check")
    op.drop_constraint("ck_project_characters_controller", "project_characters", type_="check")
    op.drop_constraint("fk_project_characters_controller_user_id_users", "project_characters", type_="foreignkey")
    for column in ("source_character_id", "source_project_id", "control_settings", "control_mode", "controller_user_id", "controller_type"):
        op.drop_column("project_characters", column)
