# Public review abuse protection

Public release reviews and idea/trailer reviews share account-scoped, database-backed rolling-hour limits.

| Action | Limit |
| --- | ---: |
| Create or edit a public review | 5 per account per hour |
| Report a public review | 10 per account per hour |

Limits apply across all releases and project showcases, rather than resetting for each target. Quota reservations are serialized on the authenticated account row to prevent concurrent requests from racing past the account-wide limit. Events are committed in the same transaction as the corresponding review/report. A rejected request returns HTTP 429 and a Retry-After: 3600 header.

The unique report-per-review rule and three-distinct-report auto-hide threshold remain unchanged. These controls are an initial anti-abuse layer, not a substitute for account reputation, appeals, staff escalation, or broader platform-wide traffic protection.