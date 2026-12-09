# Idea and trailer review trust & moderation

StoryForge treats written feedback on a project idea and each selected trailer as separate targets. This moderation layer applies to those public-project reviews only; finished-release reviews retain their existing moderation model.

## Audience reporting

- An authenticated member can report a visible review with a short reason.
- Review authors cannot report their own review.
- A user can report a given review once; the database enforces uniqueness across concurrent requests.
- A report against an already hidden review returns not found, avoiding further pile-ons.
- Three distinct, unresolved reports automatically hide the review from public feedback while preserving the review and report records for owner review.
- Resolved reports do not count toward a later auto-hide threshold if the owner restores the review.

## Project-owner moderation

The project owner can load reported/hidden reviews from the project showcase settings panel. For each item, the owner can hide or restore the review. A moderation action resolves all currently open reports for that review and records the resulting visible/hidden state on the review.

Only the project owner can access the moderation queue or change review visibility. Project editors and public visitors cannot use these endpoints.

## Anti-brigading boundaries

- One rating and one review per user per idea/trailer target are already enforced by the unique target constraints; users edit their existing entries instead of creating duplicates.
- One report per user per review is enforced by a unique database constraint.
- The auto-hide threshold uses distinct user accounts, not raw request count.
- This is a basic first layer, not a complete trust-and-safety system. It does not yet include account-age/reputation weighting, IP/device-level abuse detection, rate limiting, staff escalation, appeals, or audit history of every owner action.
- The current development identity provider is not suitable for public internet deployment. Real authentication, account verification and operational moderation staffing must be in place before exposing this to a broad public audience.


## Moderation audit history

Every owner hide/restore action is recorded in an append-only event table with the acting account, prior status, resulting status, optional moderator note and timestamp. The owner moderation queue returns this history alongside audience reports, including for reviews that are currently visible. Repeated actions are retained as separate events; the current review status remains the operational state.

This is an accountability record, not a staff escalation or appeal workflow. The current development identity provider still does not establish real-world staff roles or verified account reputation.
