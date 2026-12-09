# Public showcase analytics

Project owners can view a compact analytics panel in the public project profile settings.

The initial metrics are intentionally modest:

- **Profile views:** number of successful public or unlisted project-profile page loads.
- **Last viewed:** timestamp of the most recent profile load.
- **Idea ratings:** number of ratings on the project idea, excluding trailer ratings.
- **Average idea score:** mean score for those idea ratings.
- **Visible idea reviews:** count of currently visible idea reviews, excluding trailer reviews and hidden reviews.

The view counter does not attempt to estimate unique visitors. It does not store visitor IP addresses, account identities, cookies, or device fingerprints. Automated traffic and repeated reloads can therefore contribute to the total; rate limiting and bot filtering remain future work.

Analytics are exposed only through an authenticated, project-owner-only endpoint. Public profile responses do not reveal the analytics counters.
