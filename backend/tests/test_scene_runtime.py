import uuid

from fastapi.testclient import TestClient

from app.database import SessionLocal
from app.main import app
from app.models import Project, ProjectCharacter, SceneCharacterAssignment, Storyboard, StoryboardScene


def _scene_with_character(title: str):
    client = TestClient(app)
    project_response = client.post("/api/projects", json={"title": title, "format": "movie", "category": "fiction"})
    assert project_response.status_code == 201
    project_id = uuid.UUID(project_response.json()["id"])
    with SessionLocal() as db:
        project = db.get(Project, project_id)
        project.current_phase = "storyboard"
        character = ProjectCharacter(
            project_id=project_id, name="Mara", description="", visual_description="",
            personality_notes="", controller_type="ai_agent", control_mode="autonomous",
            control_settings={"voice": "warm"}, status="active", created_by_user_id=project.owner_user_id,
        )
        db.add(character)
        db.flush()
        from app.models import NarrativeDraft, NarrativeDraftVersion
        draft = NarrativeDraft(
            project_id=project_id, title="Approved narrative",
            current_version_number=1, created_by_user_id=project.owner_user_id,
        )
        db.add(draft)
        db.flush()
        narrative = NarrativeDraftVersion(
            draft_id=draft.id, version_number=1, title="Approved", content="Story",
            author_user_id=project.owner_user_id, parent_version_id=None, origin="manual",
        )
        db.add(narrative)
        db.flush()
        storyboard = Storyboard(
            project_id=project_id, narrative_version_id=narrative.id,
            title="Storyboard", created_by_user_id=project.owner_user_id,
        )
        db.add(storyboard)
        db.flush()
        scene = StoryboardScene(
            storyboard_id=storyboard.id, scene_order=1, title="Opening",
            summary="", requirements="", created_by_user_id=project.owner_user_id,
        )
        db.add(scene)
        db.flush()
        db.add(SceneCharacterAssignment(
            scene_id=scene.id, character_id=character.id, role_label="Lead",
            notes="", assigned_by_user_id=project.owner_user_id,
        ))
        db.commit()
        scene_id = scene.id
        character_id = character.id
    return client, str(project_id), str(scene_id), str(character_id)


def _scene_with_casting(title: str):
    """Compatibility fixture for older integration tests; no actor/casting rows are created."""
    client, project_id, scene_id, character_id = _scene_with_character(title)
    return client, project_id, scene_id, character_id, None


def test_scene_run_instantiates_each_scene_character_without_actor_casting() -> None:
    client, project_id, scene_id, character_id = _scene_with_character("Character runtime test")
    response = client.post(f"/api/projects/{project_id}/scene-runs", json={"scene_id": scene_id})
    assert response.status_code == 201, response.text
    run = response.json()
    assert run["status"] == "prepared"
    assert run["authority_epoch"] == 1
    assert run["scene_title"] == "Opening"
    assert len(run["cast_members"]) == 1
    member = run["cast_members"][0]
    assert member["character_id"] == character_id
    assert member["character_name_snapshot"] == "Mara"
    assert member["role_label_snapshot"] == "Lead"
    assert member["controller_type"] == "ai_agent"
    assert member["control_mode"] == "autonomous"
    assert member["control_settings"] == {"voice": "warm"}
    assert run["uncast_character_ids"] == []


def test_scene_run_rejects_scene_from_another_project() -> None:
    client, project_id, _, _ = _scene_with_character("Character runtime boundary A")
    _, _, foreign_scene_id, _ = _scene_with_character("Character runtime boundary B")
    response = client.post(f"/api/projects/{project_id}/scene-runs", json={"scene_id": foreign_scene_id})
    assert response.status_code == 404


def test_scene_run_saves_valid_locomotion_plan() -> None:
    client, project_id, scene_id, _ = _scene_with_character("Locomotion plan persistence")
    created = client.post(f"/api/projects/{project_id}/scene-runs", json={"scene_id": scene_id})
    assert created.status_code == 201, created.text
    run_id = created.json()["id"]
    plan = {
        "schema": "storyforge.locomotion-plan",
        "version": 1,
        "path": {
            "id": "street", "name": "Street path",
            "coordinateSpace": "environment-local-meters",
            "points": [{"x": 0, "z": 0}, {"x": 5, "z": 2}],
        },
        "initialProfileId": "walk",
        "profiles": [
            {"id": "walk", "name": "Walk", "gait": "walk", "animationClipId": None,
             "travelSpeedMps": 1.4, "playbackRate": 1, "strideScale": 1, "style": "relaxed"},
            {"id": "run", "name": "Run", "gait": "run", "animationClipId": None,
             "travelSpeedMps": 4.5, "playbackRate": 1.1, "strideScale": 1.1, "style": "urgent"},
        ],
        "events": [{"id": "run-event", "timeMs": 3000, "profileId": "run", "transitionMs": 1000}],
    }
    saved = client.put(
        f"/api/projects/{project_id}/scene-runs/{run_id}/locomotion-plan",
        json={"plan": plan},
    )
    assert saved.status_code == 200, saved.text
    assert saved.json()["locomotion_plan_snapshot"] == plan
    reread = client.get(f"/api/projects/{project_id}/scene-runs/{run_id}")
    assert reread.status_code == 200
    assert reread.json()["locomotion_plan_snapshot"] == plan


def test_scene_run_rejects_overlapping_locomotion_transitions() -> None:
    client, project_id, scene_id, _ = _scene_with_character("Invalid locomotion plan")
    created = client.post(f"/api/projects/{project_id}/scene-runs", json={"scene_id": scene_id})
    run_id = created.json()["id"]
    plan = {
        "schema": "storyforge.locomotion-plan", "version": 1,
        "path": {"id": "path", "name": "Path", "coordinateSpace": "environment-local-meters",
                 "points": [{"x": 0, "z": 0}, {"x": 1, "z": 0}]},
        "initialProfileId": "walk",
        "profiles": [
            {"id": "walk", "name": "Walk", "gait": "walk", "travelSpeedMps": 1.4,
             "playbackRate": 1, "strideScale": 1},
            {"id": "run", "name": "Run", "gait": "run", "travelSpeedMps": 4,
             "playbackRate": 1, "strideScale": 1},
        ],
        "events": [
            {"id": "first", "timeMs": 1000, "profileId": "run", "transitionMs": 1000},
            {"id": "second", "timeMs": 1500, "profileId": "walk", "transitionMs": 500},
        ],
    }
    response = client.put(
        f"/api/projects/{project_id}/scene-runs/{run_id}/locomotion-plan",
        json={"plan": plan},
    )
    assert response.status_code == 422
    assert "cannot overlap" in response.json()["detail"]
