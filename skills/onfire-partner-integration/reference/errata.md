# Errata: where the Guide is wrong

The Guide bundled here (`platform-integration-guide.md`, the Markdown
https://onfirehealth.com/developers/platform-connection is built from) corrects every earlier
erratum and covers the Partner Terms. None is open. If you find the Guide and the running API
disagreeing, tell `partners@onfirehealth.com`, and trust what the API does.

## Retired errata

Earlier versions of this skill cited these numbers. Each is now correct in the Guide:

| | What it said | Guide |
|---|---|---|
| E1 | `partner_public_id` isn't in the access token; always call `/me` | §5, §8 |
| E2 | Rotating the webhook secret is done by Onfire, by email; accept two secrets during the switch | §7.4 |
| E3 | Don't build pay URLs; use `pay_url` and `payer_url` as returned | §6.2, §6.4 |
| E4 | Checkout Session `metadata` is echoed on create, retrieve and webhooks only | §6.4 |
| E5 | The Token URLs were cut off in the copy of the Guide earlier versions bundled. This copy has them in full | §2 |
| E6 | Non-ASCII in webhook bodies is escaped: `café` arrives as `caf\u00e9`. Verify the raw bytes | §7.3 |
| E7 | Rate-card list takes `type_filter`, `search`, `sort_by`, `skip`, `limit`; one card is `/ref/{ref_id}` | §6.1 |
| E8 | Webhook timestamps use `+00:00`, not `Z` | §7.3 |
| E9 | `checkout_session.*` events need a subscription by name | §7.1 |
| E10 | Store and acknowledge unknown event types; `payment_status` can be `no_payment_required`; the events the Guide didn't list | §7.2, §6.4 |
| E11 | Checkout Sessions expire after 7 days by default | §6.4 |
| E12 | Checkout Session events carry `payer.client_email_matched` | §7.3 |
| E13 | A malformed invoice id is a 422, not a 404 | §6.3, §9 |
| E14 | Guest data and other apps' records under the Partner Terms | §1.1, §6.3, §7.3 |
| E15 | The guest's phone and billing address are optional on invoice create; a blank value counts as not sent, and a partly filled address is a 422 | §6.2, §7.3, §9 |
| E16 | On the original paths, two rate limits: per IP address (100 a minute on each endpoint, shared by every practitioner you call for from that IP) and per connection (120 a minute), and a 429's body is `{"error": "<message>"}`. `/api/partner/v1/` has different limits (`reference/original-paths.md`) | §9, §10 |

E10 also said Onfire sends events the Guide didn't list: five more `checkout_session.*` events
and the `subscription.*` family. The Guide now lists them all (§7.2), each opt-in by name.
`fixtures/` has a body for each.
