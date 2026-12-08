# Idea-first public project profiles

## Product distinction

StoryForge exposes two related but independent public surfaces:

1. **Project profile (idea-first):** a living, curated page describing the project concept. It can be published while the project is still at the contribution, development, storyboard or production stage.
2. **Finished release:** the existing immutable publication snapshot tied to an approved narrative/storyboard version and a completed master video. Later project edits do not change that release.

The public gallery should primarily help visitors discover ideas, not just finished films. A cinematic trailer is an optional interpretation/presentation of the idea, not a prerequisite for publication.

## Project profile controls

The project owner controls a profile's visibility:
- `private`: not available through public profile endpoints or gallery.
- `unlisted`: available to anyone with the direct profile link, omitted from the gallery.
- `public`: listed in the public project gallery.

The profile stores a tagline, public synopsis, selected completed trailer asset IDs (up to eight), and selected screenshot timecodes (up to twenty). Each screenshot references an active, completed, project-owned MP4 and a time in milliseconds. The server verifies the asset's render-job provenance and SHA-256 before accepting it. Screenshot JPEGs are generated from the selected source frame on request; arbitrary file paths and external URLs are never accepted.

Trailer selection is a curation list: it does not duplicate or mutate the source video asset. Removing a trailer from the list removes it from the public profile and feedback target, while the production asset itself remains in the project library.

## Credits and consent

Public project credits are assembled from active `ProjectCreditConsent` records only. Participants explicitly opt in to a named public credit and role; revoked consents are excluded from the live project profile. The existing immutable finished-release snapshots retain their own credit snapshot semantics.

## Feedback model

The project idea and each selected trailer are independent feedback targets:
- One editable 1–10 score per user and target.
- One editable written review per user and target.
- The idea target uses the stable key `idea`.
- Each trailer target uses its immutable video-asset UUID as its target key.

This avoids mixing a visitor's opinion of the underlying concept with their opinion of one particular trailer cut. Existing finished-release ratings and reviews remain separate and unchanged.

## API surface

- `GET /api/projects/{project_id}/showcase` — owner/editor settings view; lazily creates a private profile.
- `PUT /api/projects/{project_id}/showcase` — owner-only visibility and media curation.
- `GET /api/public/projects` — public gallery index.
- `GET /api/public/projects/{slug}` — public/unlisted project profile.
- `GET /api/public/projects/{slug}/trailers/{asset_id}` — selected trailer playback.
- `GET /api/public/projects/{slug}/screenshots/{index}` — generated selected frame.
- `GET /api/public/projects/{slug}/feedback` — idea or selected-trailer feedback summary.
- `PUT /api/public/projects/{slug}/rating` and `/review` — authenticated feedback submission.

## Important boundaries and follow-up work

- Project profile visibility is separate from project membership permissions and from immutable finished-release visibility.
- Private profiles are indistinguishable from missing profiles on public endpoints.
- Unlisted profiles are directly addressable but never returned by the public gallery.
- Only completed MP4 assets owned by the same project can be selected as trailers or screenshot sources.
- The current milestone does not yet include review reporting/moderation, anti-brigading protections, profile analytics, or public deployment authentication. The repository's development identity is not suitable for internet-facing deployment.
- Screenshot extraction and the full migration/API/frontend stack still require local Docker and browser verification.
