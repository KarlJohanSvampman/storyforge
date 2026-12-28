import uuid

from test_scene_runtime import _scene_with_character


def _profile(project_id: str, cast_member_id: str):
    return {
        "version": 1,
        "projectId": project_id,
        "castMemberId": cast_member_id,
        "calibration": {"origin": {"x": 1.0, "y": 0.0, "z": -2.0}, "yaw": 0.5},
        "dimensions": {
            "physicalWidth": 2.5, "physicalDepth": 2.5,
            "virtualWidth": 8.0, "virtualDepth": 9.0,
        },
        "updatedAt": "2026-12-28T00:00:00.000Z",
    }


def _cast_member(client, project_id: str, scene_id: str):
    response = client.post(f"/api/projects/{project_id}/scene-runs", json={"scene_id": scene_id})
    assert response.status_code == 201, response.text
    return response.json()["cast_members"][0]["id"]


def test_actor_zone_calibration_is_shared_and_revisioned():
    client, project_id, scene_id, _ = _scene_with_character("Shared actor zone profile")
    cast_member_id = _cast_member(client, project_id, scene_id)
    url = f"/api/projects/{project_id}/cast-members/{cast_member_id}/actor-zone-calibration"

    assert client.get(url).json() is None

    created = client.put(url, json={"expected_revision": 0, "profile": _profile(project_id, cast_member_id)})
    assert created.status_code == 200, created.text
    assert created.json()["revision"] == 1

    loaded = client.get(url)
    assert loaded.status_code == 200
    assert loaded.json()["profile"]["calibration"]["yaw"] == 0.5

    updated_profile = _profile(project_id, cast_member_id)
    updated_profile["calibration"]["yaw"] = 1.25
    updated = client.put(url, json={"expected_revision": 1, "profile": updated_profile})
    assert updated.status_code == 200, updated.text
    assert updated.json()["revision"] == 2

    stale = client.put(url, json={"expected_revision": 1, "profile": _profile(project_id, cast_member_id)})
    assert stale.status_code == 409


def test_actor_zone_calibration_rejects_foreign_cast_members_and_invalid_profiles():
    client, project_id, scene_id, _ = _scene_with_character("Actor zone project boundary")
    cast_member_id = _cast_member(client, project_id, scene_id)
    other_client, other_project_id, other_scene_id, _ = _scene_with_character("Actor zone foreign project")
    foreign_cast_member_id = _cast_member(other_client, other_project_id, other_scene_id)

    foreign = client.get(f"/api/projects/{project_id}/cast-members/{foreign_cast_member_id}/actor-zone-calibration")
    assert foreign.status_code == 404

    wrong_scope = _profile(project_id, str(uuid.uuid4()))
    invalid = client.put(
        f"/api/projects/{project_id}/cast-members/{cast_member_id}/actor-zone-calibration",
        json={"expected_revision": 0, "profile": wrong_scope},
    )
    assert invalid.status_code == 422


def test_actor_zone_calibration_can_be_reset_for_one_cast_member():
    client, project_id, scene_id, _ = _scene_with_character("Actor zone reset")
    cast_member_id = _cast_member(client, project_id, scene_id)
    url = f"/api/projects/{project_id}/cast-members/{cast_member_id}/actor-zone-calibration"
    created = client.put(url, json={"expected_revision": 0, "profile": _profile(project_id, cast_member_id)})
    assert created.status_code == 200, created.text

    deleted = client.delete(url)
    assert deleted.status_code == 204
    assert client.get(url).json() is None
