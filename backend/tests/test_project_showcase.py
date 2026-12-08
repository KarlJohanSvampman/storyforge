import uuid

from fastapi.testclient import TestClient

from app.main import app
from test_audio_pipeline import _production_sequence
from test_publications import _completed_video

client = TestClient(app)


def test_idea_first_showcase_publishes_multiple_separate_feedback_targets(monkeypatch, tmp_path):
    monkeypatch.setenv("STORYFORGE_PRODUCTION_MEDIA_DIR", str(tmp_path))
    project_id, sequence = _production_sequence("A public idea profile")
    asset_id, _owner_id = _completed_video(project_id, sequence["id"], tmp_path)

    settings = client.get(f"/api/projects/{project_id}/showcase")
    assert settings.status_code == 200, settings.text
    assert settings.json()["visibility"] == "private"
    slug = settings.json()["slug"]

    private_page = client.get(f"/api/public/projects/{slug}")
    assert private_page.status_code == 404

    payload = {
        "visibility": "unlisted",
        "tagline": "A story worth imagining.",
        "synopsis": "The idea can be discovered before the film is complete.",
        "selected_trailer_ids": [asset_id],
        "screenshots": [{"asset_id": asset_id, "time_ms": 500, "caption": "A key moment"}],
    }
    updated = client.put(f"/api/projects/{project_id}/showcase", json=payload)
    assert updated.status_code == 200, updated.text
    assert updated.json()["visibility"] == "unlisted"
    assert updated.json()["selected_trailer_ids"] == [asset_id]

    # Unlisted pages are reachable by link but do not appear in the public gallery.
    page = client.get(f"/api/public/projects/{slug}")
    assert page.status_code == 200, page.text
    assert page.json()["tagline"] == payload["tagline"]
    assert page.json()["trailers"][0]["id"] == asset_id
    assert page.json()["screenshots"][0]["caption"] == "A key moment"
    gallery = client.get("/api/public/projects")
    assert slug not in {item["slug"] for item in gallery.json()}

    idea_rating = client.put(f"/api/public/projects/{slug}/rating", json={
        "subject_type": "idea", "score": 9,
    })
    idea_review = client.put(f"/api/public/projects/{slug}/review", json={
        "subject_type": "idea", "body": "The premise has excellent potential.",
    })
    trailer_rating = client.put(f"/api/public/projects/{slug}/rating", json={
        "subject_type": "trailer", "trailer_asset_id": asset_id, "score": 7,
    })
    trailer_review = client.put(f"/api/public/projects/{slug}/review", json={
        "subject_type": "trailer", "trailer_asset_id": asset_id,
        "body": "The trailer communicates the mood effectively.",
    })
    assert all(item.status_code == 200 for item in [idea_rating, idea_review, trailer_rating, trailer_review])

    idea_feedback = client.get(f"/api/public/projects/{slug}/feedback?subject_type=idea").json()
    trailer_feedback = client.get(
        f"/api/public/projects/{slug}/feedback?subject_type=trailer&trailer_asset_id={asset_id}"
    ).json()
    assert idea_feedback["average_score"] == 9
    assert idea_feedback["reviews"][0]["body"] == "The premise has excellent potential."
    assert trailer_feedback["average_score"] == 7
    assert trailer_feedback["reviews"][0]["body"] == "The trailer communicates the mood effectively."

    payload["visibility"] = "public"
    published = client.put(f"/api/projects/{project_id}/showcase", json=payload)
    assert published.status_code == 200, published.text
    gallery = client.get("/api/public/projects")
    assert slug in {item["slug"] for item in gallery.json()}


def test_showcase_rejects_trailers_and_screenshots_from_other_projects(monkeypatch, tmp_path):
    monkeypatch.setenv("STORYFORGE_PRODUCTION_MEDIA_DIR", str(tmp_path))
    project_a, sequence_a = _production_sequence("Showcase A")
    asset_a, _ = _completed_video(project_a, sequence_a["id"], tmp_path)
    project_b, sequence_b = _production_sequence("Showcase B")
    asset_b, _ = _completed_video(project_b, sequence_b["id"], tmp_path)

    response = client.put(f"/api/projects/{project_a}/showcase", json={
        "visibility": "public", "tagline": "", "synopsis": "",
        "selected_trailer_ids": [asset_b], "screenshots": [],
    })
    assert response.status_code == 404

    response = client.put(f"/api/projects/{project_a}/showcase", json={
        "visibility": "public", "tagline": "", "synopsis": "",
        "selected_trailer_ids": [asset_a],
        "screenshots": [{"asset_id": asset_b, "time_ms": 0, "caption": ""}],
    })
    assert response.status_code == 404
