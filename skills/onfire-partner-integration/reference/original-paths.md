# The original paths

Before December 2026 the partner API's routes were at the paths on the left. They were deprecated
on 2026-12-11, have no removal date, and keep their old behaviour. Write new code against
`/api/partner/v1/`. Read this when you work on an integration that still calls the old ones.

| Original path | Now |
|---|---|
| `/api/v1/meta/partners/me` | `/api/partner/v1/me` |
| `/api/v1/meta/partner-rate-cards/` | `/api/partner/v1/rate-cards` |
| `/api/v1/meta/partner-rate-cards/ref/{ref_id}` | `/api/partner/v1/rate-cards/ref/{ref_id}` |
| `/api/v1/core/partner/invoices/` | `/api/partner/v1/invoices` |
| `/api/v1/core/partner/invoices/{invoice_id}` | `/api/partner/v1/invoices/{invoice_id}` |
| `/api/v1/core/partner/invoices/{invoice_id}/mark-uncollectible` | `/api/partner/v1/invoices/{invoice_id}/mark-uncollectible` |
| `/api/v1/core/partner/invoices/{invoice_id}/reopen` | `/api/partner/v1/invoices/{invoice_id}/reopen` |
| `/api/v1/core/partner/invoices/{invoice_id}/mark-paid` | `/api/partner/v1/invoices/{invoice_id}/mark-paid` |
| `/api/v1/core/partner/checkout-sessions` | `/api/partner/v1/checkout-sessions` |
| `/api/v1/core/partner/checkout-sessions/{id}` | `/api/partner/v1/checkout-sessions/{id}` |

The invoice list, invoice create and rate-card list lose their trailing slash. Methods,
parameters, request bodies and successful responses are the same.

## What differs

| | Original paths | `/api/partner/v1/` |
|---|---|---|
| Error body | `{"detail": ...}`: a string, an object with a `code`, or a list for a 422 from request validation. A 429 is `{"error": "<message>"}` | `{"error": {"type", "code", "message", "param", "request_id"}}` for every error |
| What to branch on | The status, and the `detail` text | `error.code` |
| Scope | `payment-connection` only | The route's own scope, or `payment-connection` |
| Rate limits | 100 requests a minute per IP address on each endpoint, shared by every practitioner you call for from it, refused calls included; and 120 a minute per connection on each endpoint | 120 a minute per connection on each endpoint; 100 failed authentications and 600 requests in all a minute per IP address |
| On a 429 | No `Retry-After`: back off with jitter | `Retry-After` says how long to wait |
| Extra headers | `Deprecation`, and `Link` with the new path | `Request-Id` |

A call to an original path and one to its new path use the same per-connection budget.

**The old messages and the new codes.** On the original paths the text below is in `detail`:

| Status | `detail` | Same as `code` |
|---|---|---|
| 401 | `OAuth access token expired` | `expired_token` |
| 401 | `Malformed Connected App access token` | `malformed_token` |
| 401 | `Invalid or expired Stytch session` | `not_a_token` |
| 401 | `Connected App access tokens are not accepted as a session` | `token_refused` |
| 403 | `Insufficient scope: payment-connection required` | `insufficient_scope` |
| 403 | `Connected App tokens cannot call this endpoint` | `connected_app_forbidden` |
| 403 | `The practitioner revoked this Connected App; they must connect it again` | `connection_revoked` |
| 403 | `Unable to resolve partner from token` (wording varies) | `unresolved_partner` |
| 403 | an object whose `code` is `requires_standard` or `partner_unavailable` | the same code |

SKILL.md, "Calling the API: token handling", says what to do for each code.

## Moving an integration

1. **Change the error handling first or in the same release.** Code that reads `detail` finds
   nothing on the new paths, so a refresh that depends on `OAuth access token expired` would stop
   happening.
2. Change the paths, and drop the trailing slashes.
3. Honour `Retry-After` on a 429.
4. Run the integration's tests, then one real read (`/me`) on staging.

Tokens, connections, ids, idempotency keys and webhooks don't change, and practitioners don't
need to connect again. You can move one route at a time.
