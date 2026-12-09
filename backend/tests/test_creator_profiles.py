from fastapi.testclient import TestClient

from app.main import app

client = TestClient(app)


def test_creator_profile_is_private_until_opted_in_and_public_page_is_available(monkeypatch):
    monkeypatch.setenv("STORYFORGE_DEV_USER_EMAIL", "creator-profile-owner@example.test")
    monkeypatch.setenv("STORYFORGE_DEV_USER_NAME", "Profile Owner")
    current = client.get("/api/me/creator-profile")
    assert current.status_code == 200, current.text
    profile = current.json()
    assert profile["visibility"] == "private"
    assert profile["public_url"] is None
    assert client.get(f"/api/public/creators/{profile['public_slug']}").status_code == 404

    saved = client.put("/api/me/creator-profile", json={
        "bio": "Writer, filmmaker and world-builder.",
        "avatar_url": "https://example.test/avatar.jpg",
        "website_url": "https://example.test",
        "visibility": "public",
    })
    assert saved.status_code == 200, saved.text
    assert saved.json()["public_url"] == f"/creators/{profile['public_slug']}"

    public = client.get(f"/api/public/creators/{profile['public_slug']}")
    assert public.status_code == 200, public.text
    assert public.json()["bio"] == "Writer, filmmaker and world-builder."
    assert public.json()["public_ideas"] == 0
    assert public.json()["published_works"] == 0

    invalid = client.put("/api/me/creator-profile", json={
        "bio": "Bad URL", "avatar_url": "javascript:alert(1)", "visibility": "public",
    })
    assert invalid.status_code == 422


def test_public_discovery_facets_only_expose_public_creator_profiles(monkeypatch):
    monkeypatch.setenv("STORYFORGE_DEV_USER_EMAIL", "facet-owner@example.test")
    monkeypatch.setenv("STORYFORGE_DEV_USER_NAME", "Facet Owner")
    profile = client.get("/api/me/creator-profile").json()
    facets = client.get("/api/public/discovery/facets")
    assert facets.status_code == 200, facets.text
    assert profile["public_slug"] not in {item["slug"] for item in facets.json()["creators"]}

    client.put("/api/me/creator-profile", json={"visibility": "public", "bio": ""})
    facets = client.get("/api/public/discovery/facets").json()
    assert profile["public_slug"] in {item["slug"] for item in facets["creators"]}
