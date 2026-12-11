---
name: onfire-partner-integration
description: Build or debug a Platform integration with Onfire Health's partner API - connecting practitioners over OAuth (Stytch Connected Apps), reading rate cards, creating and reading invoices and Checkout Sessions (including every invoice of the practitioner, with guest name and email, under the Partner Terms), and receiving and verifying Onfire webhooks (X-Onfire-Webhook-Signature, invoice.* and checkout_session.* events). Use when someone is writing code against api.onfirehealth.com or api-stage.onfirehealth.com, or building an Onfire webhook receiver.
license: Apache-2.0
metadata:
  version: 0.4.1
  guide: Onfire Platform Integration Guide, as revised 2026-12-07
  guide_url: https://onfirehealth.com/developers/platform-connection
  api_version: "2026-06-01"
  partner_terms: Onfire Partner Terms of 2026-10-23, binding every practitioner from 2026-11-22
---

# Onfire partner integration

You are helping a developer at a **Platform**: software that hosts many practitioners and acts
for each of them through one Onfire OAuth client. Your job is to get their integration right
the first time, and to say plainly when something they want doesn't exist.

**Where the facts live.** The contract is the *Onfire Platform Integration Guide*, bundled here
as `reference/platform-integration-guide.md` and cited below as "Guide §n". It is the same
Markdown the page at https://onfirehealth.com/developers/platform-connection is built from, as
of the revision in this file's frontmatter. Read the section before writing code against it. The
Guide covers the Partner Terms (Guide §1.1); "The Partner Terms" below summarises them. Where
the Guide and this skill disagree, **this skill wins**. `reference/errata.md` maps the errata
numbers earlier versions cited to the Guide sections that now cover them; none is open.

## What you can and can't do from here

You may be Claude Code, Codex or another coding agent, in a sandbox or not. Don't assume
any tool beyond reading files and running commands. Some steps need a person or Onfire; say
which, and hand them over instead of working around them.

- **Consent needs a person.** Only the practitioner, signed in to Onfire in a browser, can
  approve a connection. Generate the authorize link and ask the developer to open it. A
  practitioner who hasn't accepted Onfire's Partner Terms is asked to first; that's expected,
  and only they can do it.
- **The callback is fixed by Onfire.** Codes go only to a redirect URI Onfire registered for the
  client, and Onfire requires it to be HTTPS. You can't add or change it. Don't stand up a
  callback on another URL (localhost included) and expect a code: it will never arrive. If no
  code arrives, check the registration with the developer.
- **Secrets stay out of the conversation.** Read the client secret, tokens and webhook secret
  from environment variables or the developer's secret store. Never ask for them in chat,
  echo them, or write them into code, tests or logs. If one is pasted in, say it should be
  rotated.
- **You may have no network.** If Onfire or Stytch can't be reached from where you run, say so
  and give the developer the exact command to run. Never present mocked responses as a
  verified connection; say which steps you verified live and which you didn't.
- **Webhooks need a public URL.** Real deliveries reach only the HTTPS endpoint Onfire
  registered (Guide §7.1); you can't trigger one. Prove the receiver with `vectors/` and
  `fixtures/`, and suggest asking Onfire for a test delivery.
- **Guest details are personal data.** Treat `client_name`, `client_email`, `client_phone`,
  `client_billing_address` and every `client` block as personal data: store only what the
  product needs, and keep them out of logs, fixtures and tests.
- **Some calls have real effects.** Creating an invoice emails a payment link to the guest
  address, even on staging. Confirm first, and use an address the developer controls. Never
  create invoices or Checkout Sessions in production unless explicitly asked.

## The endpoints an integration uses

These are the only Onfire API calls in the contract. All are relative to the API base for the
environment (Guide §2) and take `Authorization: Bearer <practitioner access token>`.

| Call | Purpose | Guide |
|---|---|---|
| `GET /api/v1/meta/partners/me` | Resolve the practitioner's `partner_public_id` once per connection | §5 |
| `GET /api/v1/meta/partner-rate-cards/` | List the practitioner's rate cards | §6.1 |
| `GET /api/v1/meta/partner-rate-cards/ref/{ref_id}` | One rate card by `ref_id` | §6.1 |
| `POST /api/v1/core/partner/invoices/` | Create an invoice; Onfire emails the guest a pay link | §6.2 |
| `GET /api/v1/core/partner/invoices/` | List or reconcile invoices (`status`, `external_invoice_ref`); `?scope=all` lists every invoice of the practitioner | §6.3, "The Partner Terms" |
| `GET /api/v1/core/partner/invoices/{invoice_id}` | One invoice by its UUID; `?scope=all` for one you didn't create | §6.3, "The Partner Terms" |
| `POST /api/v1/core/partner/checkout-sessions` | Create a hosted checkout (no trailing slash) | §6.4 |
| `GET /api/v1/core/partner/checkout-sessions/{id}` | One Checkout Session, by UUID or `cs_…` | §6.4 |

Tokens come from the **Stytch Token URL** for the environment, never from the API base
(Guide §2, §4).

**Stay inside this table.** If a task seems to need any other Onfire endpoint, it isn't part of
the contract: don't guess a path, don't probe for one, and don't reuse a path you find in
Onfire's own web apps or network traffic. Tell the developer it isn't available and point them
to `reference/not-available.md`. Do not use the rate-card integer id (`rate_card_id`) as a key:
it differs between environments. Key on `ref_id`.

## Build order

1. **Connect a practitioner** (Guide §4.1). Authorization-code flow with
   `scope=payment-connection offline_access`; both are required. Persist `state` server-side and
   check it on return. Exchange the code at the Token URL with HTTP Basic
   `client_id:client_secret`.
2. **Store tokens per practitioner.** One access/refresh pair per connection, keyed on
   `partner_public_id` from `/me` (step 3), not on an org id. Encrypt them at rest.
3. **Resolve the practitioner** with `GET /api/v1/meta/partners/me`. Do not decode
   `partner_public_id` from the token; the token doesn't carry it (Guide §5).
4. **Read rate cards** and show them; the practitioner sets prices, the Platform never does.
5. **Charge**: an invoice (Onfire emails the pay link) or a Checkout Session (you send the payer to
   `payer_url`). Both are idempotent on your own key: `external_invoice_ref` for invoices,
   `client_reference_id` for Checkout Sessions. Use a stable key and retry safely. For an
   invoice, the same `external_invoice_ref` returns the original invoice. For a Checkout Session,
   the same `client_reference_id` returns the original only if the request body is unchanged: a
   changed body (including a recalculated `expires_at` or new `metadata`) is a **409**. Build the
   body once and resend it as is. Keys are scoped to your
   Platform and the practitioner, so another Platform connected to the same practitioner can use
   the same numbers without colliding. There's no need to prefix them.

   **Invoice create fields** (Guide §6.2): `ref_id`, `external_invoice_ref`, `client_email` and
   `client_name` are required. `client_phone` and `client_billing_address` are optional: leave
   them out or send `null` when you don't hold them, and never invent a placeholder phone or
   address. A blank value counts as not sent. An
   address with any of `line1`, `city` or `postal_code` filled in must also have `state`, or
   the create is a 422; a state alone isn't an address. If the integration checks fields before
   calling Onfire, it must apply the same rules: no address is fine, a partial one isn't.
6. **Receive webhooks**, the record of truth for payment state (Guide §7). See below.
7. **Reconcile** with the read endpoints when you suspect a missed event (Guide §6.3).

## The Partner Terms: guest details and every invoice

Onfire's Partner Terms (dated 2026-10-23) let every app a practitioner has connected see the
guest's name and email on all of that practitioner's invoices and Checkout Sessions, whichever
app created them, or the portal. They apply **per practitioner**: from when the practitioner
accepts them in the Onfire partner portal (Settings → Company, or when connecting an app),
and for every practitioner from **2026-11-22** (midnight Pacific). **So today every
practitioner is in the right-hand column below.** The left-hand column is how Onfire treated
a practitioner who hadn't accepted before then. Keep handling it: deliveries queued before
the gate opened can still arrive, and new Terms would work the same way until they bind.
Decide per practitioner and per record from what Onfire sends, never with a global switch.

| | Gate closed (hadn't accepted, before 2026-11-22) | Gate open (accepted, or everyone from 2026-11-22) |
|---|---|---|
| Your own invoices (default reads) | Whole record, guest included | Same |
| `?scope=all` | 403, unless Onfire approved your app for `invoices-read-all` | Every invoice of the practitioner (below) |
| Checkout Session read | `client.name`, `client.email`; `client.phone` only if you created it | Same |
| Webhooks for what you created | No `client` key | Adds `client`: the guest as you supplied it, phone and address included |
| Webhooks for what you didn't create | None, unless Onfire approved your app for `invoices-read-all` (then `invoice.*` only, no `client`) | Every `invoice.*` and `checkout_session.*` event, with `client` holding name and email only |

**Reading every invoice.** With `?scope=all`, each invoice carries `is_own`. Yours
(`is_own: true`) are whole. Another app's or the portal's (`is_own: false`) carry
`client_name` and `client_email`; `client_phone`, `client_billing_address`, `member_id`,
`invoice_public_id` and `pay_url` are null, and so are the Checkout Session summary's
`public_id`, `success_url` and `cancel_url`. Identify those invoices by `invoice_id`. To
reconcile your own invoices, use the default scope: under `scope=all` an
`external_invoice_ref` filter can also match another app's invoice that happens to use the
same reference.

**`?scope=all` needs no approval while the gate is open.** Before 2026-11-22, a practitioner
who hadn't accepted gave a 403 on it unless Onfire had approved your app for
`invoices-read-all`. Now the only 403 that `?scope=all` adds is the revoke below. If you get
one of the three `invoices-read-all` refusals (see "Calling the API: token handling"), don't
retry: fall back to your own invoices and tell `partner@onfirehealth.com`. The revoke is
checked only on `?scope=all` too, so your own reads still work after it; see below for what
to do. These three refuse your own reads as well, so falling back won't help:
- `Insufficient scope: payment-connection required`: re-run consent with both scopes.
- `requires_standard` (a `{code, message}` detail): the practice is on the Free plan and the
  token isn't a registered Platform's. The practitioner upgrades in the Onfire partner app.
- `Unable to resolve partner from token`: the organization isn't linked to an Onfire practice.
  Tell `partner@onfirehealth.com`.

**Telling your records from others'.** Webhooks for records you didn't create reach the same
endpoint as yours. The sign is a null id: on an invoice event, `invoice_public_id` is null
and `invoice_id` (UUID) identifies the invoice. On a Checkout Session event, `public_id` is null
and `id` identifies the session. Never match such an event's `external_invoice_ref` or
`client_reference_id` against your own keys. They are the other app's keys, and the same
value can belong to one of your records. Those events start once Onfire has seen your app
act for that practitioner: a record you created, or any API call with their token (call
`GET /api/v1/meta/partners/me` right after connecting, as in Build order step 3).

**`client` is absent, not null, while the gate is closed.** Its presence on an invoice or
Checkout Session or subscription event is the signal that the gate is open. Within it, a field
you may not see is null. On a `subscription.*` event, `client` is the guest the Checkout Session it
began from named, and every field is null when there was none.

**Phone and address can be null on your own records too.** They're optional on create (Guide §6.2),
so `client_phone`, `client_billing_address`, `client.phone` and `client.billing_address` are
null whenever no one supplied them, whoever created the record. Don't treat a null as "another
app's record"; use the null id described above for that.

**Checkout Session `metadata` reaches every connected app** once the practitioner accepts.
Don't put clinical or other sensitive data in it.

**Revoking stops it.** When a practitioner who has accepted revokes your app, Onfire stops
sending you their events, and cancels queued ones that carry a `client` block. A delivery
queued before they accepted has no `client` and can still arrive. For any practitioner, `?scope=all`
with a token issued before the revoke is a 403 `The practitioner revoked this Connected App;
they must connect it again`. They must consent again.

## Calling the API: token handling

- Refresh **ahead of** `exp`, using `expires_in` from the token response; there is no clock-skew
  leeway (Guide §4.3). Don't hard-code 3600.
- On **401**: refresh once and retry the request once. A second 401 means the connection needs
  the practitioner to re-consent. Never loop. Two 401s are exceptions: don't refresh and don't
  ask for re-consent.
  - `Connected App access tokens are not accepted as a session`: on an endpoint outside the
    endpoint table, the endpoint isn't for Platforms. On one in the table, the token is from
    another environment: check that the Token URL and the API base match. If they do, Onfire
    may have suspended your app, for some practitioners or all of them. Onfire emails your
    contact when it does. Stop retrying and contact `partner@onfirehealth.com`.
  - `Malformed Connected App access token`: the wrong token was sent (not the practitioner's
    access token, or truncated). Fix what's in the `Authorization` header.
- On **403** `Insufficient scope: payment-connection required`: don't retry. The grant is wrong;
  re-run consent with both scopes.
- On **403** `Connected App tokens cannot call this endpoint`: don't retry and don't re-consent.
  The endpoint isn't available to Platforms (reference/not-available.md).
- On **403** for `?scope=all` (`Insufficient scope: invoices-read-all required`,
  `Connected App is not approved for invoices-read-all`, or `invoices-read-all was revoked…`):
  these came only from a practitioner who hadn't accepted the Partner Terms, before they bound
  everyone on 2026-11-22. Don't retry; read your own invoices and tell
  `partner@onfirehealth.com`. See "The Partner Terms".
- On **403** `The practitioner revoked this Connected App; they must connect it again`: the
  token predates a revoke, whether or not the practitioner has accepted. Don't retry; they
  must connect your app again, and only a token from that new consent works.
- On **429**: back off and retry. There are two limits:
  - **Per IP address: 100 requests a minute on each endpoint.** It is counted before your
    token is checked, so failed calls use it up too. **Every practitioner you call for from
    the same IP address shares it**, so a Platform with many practitioners reaches it first.
    Spread calls out, and use webhooks rather than polling.
  - **Per connection: 120 requests a minute** for one practitioner's token, on the rate-card
    list, every invoice call and both Checkout Session calls (Guide §10).

  The 429 body is `{"error": "<message>"}`, not `{"detail": ...}`.
- **404** is the same for "doesn't exist" and "belongs to someone else", rate cards included,
  and so is a Checkout Session create naming another practice's `ref_id`. A 422 "not available"
  there means the practitioner's own card is inactive: refresh their cards.
  Don't treat it as an outage. A malformed id is also a 404 on the Checkout Session read, but a **422** on the
  invoice read (Guide §6.3): that's a bug in your code, not a missing invoice.
- Refresh tokens are per practitioner. Serialize refreshes for one connection so two workers
  don't race on the same refresh token.

Error bodies are `{"detail": "<message>"}` (Guide §9), except a 429's (`{"error": ...}`).

## Receiving webhooks

There is **one endpoint per Platform**, registered by Onfire on request: email
`partner@onfirehealth.com` with the receiver URL (Guide §7.1). The partner-portal Developer
page registers the practitioner's own endpoint, not yours. Until Onfire registers your
endpoint, events for what you create go to the practitioner's endpoint if they have one, so get
yours registered before creating anything for a real practitioner. While the sharing gate is
open (for every practitioner since 2026-11-22), the endpoint also receives events for their
records that you didn't create ("The Partner Terms"), within the same subscriptions. Ask Onfire to
subscribe the endpoint to `checkout_session.*` explicitly if you use Checkout Sessions (Guide
§7.1). Besides the two the Guide documents (`payment_processing`, `payment_paid`), Onfire sends
`checkout_session.completed`, `.expired`, `.cancelled`, `.payment_failed` and
`.agreement_accepted`, and a `subscription.*` family (`enrolled`, `renewed`, `renewal_failed`,
`lapsed`, `cancelled`), which reaches every connected app as `checkout_session.*` does, with the
guest in `client`. Each is opt-in by name. A subscription event's `interval` (`month` or `year`) says what its `amount`
covers. `fixtures/` has a body for every one.

The receiver, in this order:

1. Read the **raw request body as bytes**. Do not let a framework parse JSON first.
2. Verify `X-Onfire-Webhook-Signature`: parse `t` and `v1`, reject if `|now - t| > 300`, compute
   HMAC-SHA256 over the bytes `"{t}."` + raw body with the endpoint secret, compare in constant
   time. Reject with a 4xx on failure.
3. **Persist the event** keyed on the envelope `id`, with a unique constraint, and **commit it
   before responding**. A duplicate insert means "already stored", not "already processed".
4. Return **2xx within 10 seconds**. Don't redirect (Guide §7.5). If the commit failed, return
   5xx so Onfire retries.
5. Process from your store, never from an in-memory queue alone: a worker takes rows not yet
   marked processed, applies each idempotently and marks it processed in the same transaction.
   Route by `data.invoice.partner_public_id` or `data.checkout_session.partner_public_id`, then
   tell your records from others' by the null id ("The Partner Terms"), and update state by
   `status`, not by arrival order.

The details, and the conformance test, are in `reference/receiver.md`. **Every receiver you
write must pass `vectors/signature.json`** before it is called done; use the fixtures in
`fixtures/` to exercise the handler end to end, including `fixtures/other-app/` and
`fixtures/gate-closed/`.

**Persist every event.** Delivery is at-least-once, unordered, and there is no endpoint to
fetch past events. The Platform's own event table is its event history. Treat that as a
requirement, not an optimization.

## What not to do

- Don't write a full reference implementation for the developer to paste. Write the code in
  their stack, in their codebase, and test it against the vectors.
- Don't put real guest data in tests or logs. Fixtures use synthetic ids and a synthetic guest;
  keep it that way.
- Don't log access tokens, refresh tokens, the client secret or the webhook secret.
- Don't promise anything `reference/not-available.md` says doesn't exist.

## Files in this skill

| File | Use it for |
|---|---|
| `reference/platform-integration-guide.md` | The contract (Guide); also at https://onfirehealth.com/developers/platform-connection |
| `reference/errata.md` | Where each erratum earlier versions cited now lives in the Guide; none is open |
| `reference/receiver.md` | Webhook receiver details, pseudocode, and how to run the vectors |
| `reference/not-available.md` | What doesn't exist yet, and what to say when asked |
| `fixtures/` | A real signed delivery for every event Onfire sends, as the app that created the record receives it today, and `manifest.json` |
| `fixtures/other-app/` | Each `invoice.*` and `checkout_session.*` event as another connected app receives it |
| `fixtures/gate-closed/` | The same events as the creating app received them while the sharing gate was closed: no `client` |
| `vectors/signature.json` | Language-agnostic verification cases and a dedupe case |
