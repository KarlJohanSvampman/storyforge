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


def test_showcase_review_reports_auto_hide_and_owner_can_restore(monkeypatch, tmp_path):
    monkeypatch.setenv("STORYFORGE_PRODUCTION_MEDIA_DIR", str(tmp_path))
    monkeypatch.setenv("STORYFORGE_DEV_USER_EMAIL", "showcase-owner@example.test")
    monkeypatch.setenv("STORYFORGE_DEV_USER_NAME", "Showcase Owner")
    project_id, _sequence = _production_sequence("Showcase moderation")
    settings = client.get(f"/api/projects/{project_id}/showcase")
    assert settings.status_code == 200, settings.text
    slug = settings.json()["slug"]
    saved = client.put(f"/api/projects/{project_id}/showcase", json={
        "visibility": "public", "tagline": "An idea", "synopsis": "A public concept.",
        "selected_trailer_ids": [], "screenshots": [],
    })
    assert saved.status_code == 200, saved.text

    monkeypatch.setenv("STORYFORGE_DEV_USER_EMAIL", "showcase-reviewer@example.test")
    monkeypatch.setenv("STORYFORGE_DEV_USER_NAME", "Review Author")
    review_response = client.put(f"/api/public/projects/{slug}/review", json={
        "subject_type": "idea", "body": "A thoughtful idea review.",
    })
    assert review_response.status_code == 200, review_response.text
    feedback = client.get(f"/api/public/projects/{slug}/feedback?subject_type=idea").json()
    review_id = feedback["reviews"][0]["id"]

    for index in range(1, 4):
        monkeypatch.setenv("STORYFORGE_DEV_USER_EMAIL", f"showcase-reporter-{index}@example.test")
        monkeypatch.setenv("STORYFORGE_DEV_USER_NAME", f"Reporter {index}")
        report = client.post(
            f"/api/public/projects/{slug}/reviews/{review_id}/reports",
            json={"reason": "Please review this content."},
        )
        assert report.status_code == 201, report.text
        if index == 1:
            duplicate = client.post(
                f"/api/public/projects/{slug}/reviews/{review_id}/reports",
                json={"reason": "Duplicate report."},
            )
            assert duplicate.status_code == 409
        assert report.json()["review_hidden"] is (index >= 3)

    feedback = client.get(f"/api/public/projects/{slug}/feedback?subject_type=idea").json()
    assert feedback["reviews"] == []

    # A non-member cannot inspect the owner-only moderation queue.
    monkeypatch.setenv("STORYFORGE_DEV_USER_EMAIL", "showcase-reporter-1@example.test")
    denied_queue = client.get(f"/api/projects/{project_id}/showcase/reports")
    assert denied_queue.status_code == 404

    # Only the project owner can inspect reports and restore a hidden review.
    monkeypatch.setenv("STORYFORGE_DEV_USER_EMAIL", "showcase-owner@example.test")
    monkeypatch.setenv("STORYFORGE_DEV_USER_NAME", "Showcase Owner")
    queue = client.get(f"/api/projects/{project_id}/showcase/reports")
    assert queue.status_code == 200, queue.text
    assert queue.json()["reviews"][0]["status"] == "hidden"
    assert len(queue.json()["reviews"][0]["reports"]) == 3

    restored = client.put(
        f"/api/projects/{project_id}/showcase/reviews/{review_id}/moderation",
        json={"status": "visible"},
    )
    assert restored.status_code == 200, restored.text
    assert restored.json()["status"] == "visible"
    visible = client.get(f"/api/public/projects/{slug}/feedback?subject_type=idea").json()
    assert visible["reviews"][0]["body"] == "A thoughtful idea review."
    resolved = client.get(f"/api/projects/{project_id}/showcase/reports").json()
    assert all(report["status"] == "resolved" for report in resolved["reviews"][0]["reports"])

    # Resolved historic reports do not count toward a fresh auto-hide cycle.
    monkeypatch.setenv("STORYFORGE_DEV_USER_EMAIL", "showcase-reporter-4@example.test")
    fresh_report = client.post(
        f"/api/public/projects/{slug}/reviews/{review_id}/reports",
        json={"reason": "A new concern after owner review."},
    )
    assert fresh_report.status_code == 201
    assert fresh_report.json()["review_hidden"] is False
    still_visible = client.get(f"/api/public/projects/{slug}/feedback?subject_type=idea").json()
    assert len(still_visible["reviews"]) == 1



def test_showcase_analytics_counts_public_profile_views_for_owner():
    project_id, _sequence = _production_sequence("Showcase analytics")
    settings = client.get(f"/api/projects/{project_id}/showcase")
    assert settings.status_code == 200, settings.text
    slug = settings.json()["slug"]
    published = client.put(f"/api/projects/{project_id}/showcase", json={
        "visibility": "public",
        "tagline": "An idea with measurable reach.",
        "synopsis": "A public profile.",
        "selected_trailer_ids": [],
        "screenshots": [],
    })
    assert published.status_code == 200, published.text

    assert client.get(f"/api/public/projects/{slug}").status_code == 200
    assert client.get(f"/api/public/projects/{slug}").status_code == 200
    analytics = client.get(f"/api/projects/{project_id}/showcase/analytics")
    assert analytics.status_code == 200, analytics.text
    assert analytics.json()["profile_views"] == 2
    assert analytics.json()["last_viewed_at"] is not None
    assert analytics.json()["idea_rating_count"] == 0
    assert analytics.json()["visible_idea_review_count"] == 0



def test_showcase_hero_frame_and_gallery_search_facets(monkeypatch, tmp_path):
    monkeypatch.setenv("STORYFORGE_PRODUCTION_MEDIA_DIR", str(tmp_path))
    project_id, sequence = _production_sequence("Hero image discovery test")
    asset_id, _owner_id = _completed_video(project_id, sequence["id"], tmp_path)
    settings = client.get(f"/api/projects/{project_id}/showcase")
    assert settings.status_code == 200, settings.text
    slug = settings.json()["slug"]
    payload = {
        "visibility": "public",
        "tagline": "A searchable showcase.",
        "synopsis": "A hidden city and a mystery beneath it.",
        "selected_trailer_ids": [],
        "screenshots": [
            {"asset_id": asset_id, "time_ms": 1000, "caption": "Opening"},
            {"asset_id": asset_id, "time_ms": 900, "caption": "Hero frame"},
        ],
        "hero_screenshot_index": 1,
    }
    updated = client.put(f"/api/projects/{project_id}/showcase", json=payload)
    assert updated.status_code == 200, updated.text
    assert updated.json()["hero_screenshot_index"] == 1
    assert updated.json()["hero_image_url"].endswith("/screenshots/1")

    public = client.get(f"/api/public/projects/{slug}")
    assert public.status_code == 200, public.text
    assert public.json()["hero_image_url"].endswith("/screenshots/1")

    gallery = client.get("/api/public/projects", params={"q": "hidden city", "sort": "recent", "limit": 12})
    assert gallery.status_code == 200, gallery.text
    result = next(item for item in gallery.json() if item["slug"] == slug)
    assert result["cover_image_url"].endswith("/screenshots/1")
    assert result["creator_name"]

    invalid = client.put(f"/api/projects/{project_id}/showcase", json={**payload, "hero_screenshot_index": 5})
    assert invalid.status_code == 422



def test_showcase_moderation_records_append_only_owner_audit_history(monkeypatch, tmp_path):
    monkeypatch.setenv("STORYFORGE_PRODUCTION_MEDIA_DIR", str(tmp_path))
    monkeypatch.setenv("STORYFORGE_DEV_USER_EMAIL", "audit-owner@example.test")
    monkeypatch.setenv("STORYFORGE_DEV_USER_NAME", "Audit Owner")
    project_id, _sequence = _production_sequence("Showcase audit history")
    settings = client.get(f"/api/projects/{project_id}/showcase")
    slug = settings.json()["slug"]
    client.put(f"/api/projects/{project_id}/showcase", json={
        "visibility": "public", "tagline": "Audit", "synopsis": "Audit test",
        "selected_trailer_ids": [], "screenshots": [],
    })

    monkeypatch.setenv("STORYFORGE_DEV_USER_EMAIL", "audit-reviewer@example.test")
    client.put(f"/api/public/projects/{slug}/review", json={
        "subject_type": "idea", "body": "A review that needs moderation.",
    })
    review_id = client.get(f"/api/public/projects/{slug}/feedback").json()["reviews"][0]["id"]

    monkeypatch.setenv("STORYFORGE_DEV_USER_EMAIL", "audit-owner@example.test")
    hidden = client.put(
        f"/api/projects/{project_id}/showcase/reviews/{review_id}/moderation",
        json={"status": "hidden", "reason": "Contains personal information."},
    )
    assert hidden.status_code == 200, hidden.text
    restored = client.put(
        f"/api/projects/{project_id}/showcase/reviews/{review_id}/moderation",
        json={"status": "visible", "reason": "The concern was resolved."},
    )
    assert restored.status_code == 200, restored.text

    queue = client.get(f"/api/projects/{project_id}/showcase/reports")
    assert queue.status_code == 200, queue.text
    history = queue.json()["reviews"][0]["moderation_history"]
    assert [item["new_status"] for item in history] == ["hidden", "visible"]
    assert [item["previous_status"] for item in history] == ["visible", "hidden"]
    assert all(item["actor_name"] == "Audit Owner" for item in history)
    assert history[0]["reason"] == "Contains personal information."
