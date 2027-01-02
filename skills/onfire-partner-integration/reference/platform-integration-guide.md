# Onfire Platform Integration Guide

This guide is for **Platforms** — third-party software that hosts many independent practitioners and integrates with Onfire **on each practitioner's behalf** to list their rate cards, create invoices or Checkout Sessions, read the practitioner's invoices, and receive lifecycle events. It covers authentication, the rate-card, invoice, and Checkout Session APIs, the webhook contract, and what the Partner Terms let you see, with end-to-end examples.

A reference implementation that exercises this entire flow (multi-practitioner OAuth, invoice creation, signed webhook receiver) is available at [https://github.com/onfire-health/platform-demo](https://github.com/OnFire-Health/platform-demo). It predates the Partner Terms, so it doesn't yet tell your records from other apps' ([§7.3](#yours-or-others)).

## Overview

The integration has five stages, covered in detail below:

- **Onboarding** — get your `client_id`/`client_secret` from Onfire; the URLs and scopes you'll need are already documented ([§3](#onboarding)).
- **Connect a practitioner** — one-time OAuth consent per practitioner; store the resulting access + refresh tokens ([§4](#authentication)).
- **Resolve the practitioner** — call `/api/partner/v1/me` once per connection to get their `partner_public_id` ([§5](#resolve-practitioner)).
- **List rate cards & charge** — show offerings, then create an invoice or a Checkout Session; the guest pays on an Onfire-hosted page ([§6](#apis), [§6.4](#checkout-sessions)).
- **Register your endpoint, then receive & verify webhooks** — Onfire registers your endpoint on request; verify the signature over the raw request body ([§7](#webhooks)).

What you can see of a practitioner's guests, and of records other apps created, depends on whether the practitioner has accepted Onfire's Partner Terms ([§1.1](#partner-terms)).

## 1. Concepts

| Term | Meaning |
|---|---|
| Platform | Your application. You hold **one** OAuth client (Connected App) and connect many practitioners through it. |
| Connection | One practitioner's authorization of your Platform, established once via OAuth consent. You hold **N** connections (one access/refresh token pair per practitioner). |
| Practitioner | The Onfire customer you act for. Each is identified to you by a stable `partner_public_id` (prefix `prt_…`) — use it to route webhook events to the right practitioner in your system. |
| Rate card | A practitioner's purchasable offering. Referenced by an opaque `ref_id`; you pass `ref_id` when creating an invoice or a Checkout Session. The **price is set by the practitioner**, never by you. |
| Invoice | A charge for a practitioner's client (the **guest**). One you create is identified by your own `external_invoice_ref` (your idempotency key) and Onfire's `invoice_public_id`. Invoices can also be created by other Platforms or in the Onfire partner portal; every invoice has an Onfire UUID, `invoice_id`. |
| Checkout Session | A hosted payment page for one charge, created when the payer is ready. Identified by your `client_reference_id` and Onfire's `public_id` (`cs_…`). Send the payer to `payer_url`. |
| Guest | The practitioner's customer who pays. They pay on an Onfire-hosted page (`pay_url` for an invoice, `payer_url` for a Checkout Session); you never handle card/bank data. |
| Partner Terms | Onfire's Partner Platform Terms of Service. A practitioner's acceptance decides what every app they have connected can see ([§1.1](#partner-terms)). |

**PHI-minimal contract:** Onfire never sends clinical or health information. Outbound webhooks carry money/status, your correlation ids (`partner_public_id`, `external_invoice_ref`, `external_client_ref`, and for a Checkout Session `client_reference_id` plus the `metadata` you authored), and, once the practitioner has accepted the Partner Terms, the guest's contact details in a `client` block ([§7.3](#payload)). Until then, webhooks never carry the guest's name, email, phone, or address.

<a id="partner-terms"></a>
### 1.1 The Partner Terms: guest details and every invoice

Once a practitioner accepts the Partner Terms (version October 23, 2026), every app they have connected can see the guest's **name and email** on all of their invoices and Checkout Sessions, whichever app created them, or the portal. The Terms apply **per practitioner**:

- **When the practitioner accepts them** in the Onfire partner portal, under **Settings → Company**, or when they're connecting an app. Your app can't accept on their behalf.
- **On November 22, 2026** (midnight Pacific), the Terms bind every practitioner, accepted or not.
- **Until a practitioner accepts**, nothing changes for them.

A Platform serving many practitioners will have both kinds at once, so decide per practitioner and per record from what Onfire sends you. Don't use a global switch.

| | Practitioner hasn't accepted | Practitioner has accepted (every practitioner from Nov 22, 2026) |
|---|---|---|
| Invoices you created (default reads, [§6.3](#reading-invoices)) | Whole record, guest included | Unchanged |
| `?scope=all` ([§6.3](#reading-invoices)) | `403` | Every invoice of the practitioner, with guest name and email |
| Checkout Session read ([§6.4](#checkout-sessions)) | `client.name`, `client.email`; `client.phone` only if you created it | Unchanged |
| Webhooks for records you created ([§7](#webhooks)) | No `client` key | Adds `client`: the guest as you supplied it |
| Webhooks for records you didn't create | None | Every `invoice.*` and `checkout_session.*` event, with `client` holding name and email |

Only the app that created a record ever sees the guest's phone, billing address, `member_id`, or pay link.

**Your responsibilities.** Guest names and emails are personal data: protect what you receive as the Partner Terms require (sections 2.4 and 7.5), keep it out of logs and test data, and store only what your product needs. Your stored webhook bodies contain it too. Don't put clinical or health information in `metadata` or any other field you send Onfire (section 7.5(b)); once a practitioner accepts, a Checkout Session's `metadata` reaches every app they have connected. The Terms are at [onfirehealth.com/partner-agreement](https://onfirehealth.com/partner-agreement), and that page is the authoritative version.

<a id="environments"></a>
## 2. Environments

Each environment involves **three distinct hosts** — the **API base** (used as `$BASE` in the examples below), the **Authorize URL** (where you send the practitioner to consent), and the **Token URL** (Stytch's, not Onfire's — see [§4](#authentication)). They are not interchangeable — using the API base URL where the Token URL belongs (or vice versa) is a common integration mistake we see, and it typically shows up as a `404`.

**Every API path starts with `/api/partner/v1/`.** Integrations built before December 2026 call
the same routes at their original paths (`/api/v1/core/partner/...`, `/api/v1/meta/...`). Those
keep working, with the same responses, and now tell a Connected App where each route moved. See
[Versioning and deprecation](https://onfirehealth.com/developers/versioning).

### Staging

| Purpose | URL |
|---|---|
| API base | `https://api-stage.onfirehealth.com` |
| Authorize URL | `https://staging-partner.onfirehealth.com/oauth/authorize` |
| Token URL | `https://login-staging-partner.onfirehealth.com/v1/public/project-test-51833b68-1bab-4bf9-b670-544c5785af15/oauth2/token` |

### Production

| Purpose | URL |
|---|---|
| API base | `https://api.onfirehealth.com` |
| Authorize URL | `https://partner.onfirehealth.com/oauth/authorize` |
| Token URL | `https://login-partner.onfirehealth.com/v1/public/project-live-4f6f7856-c03b-4ea7-b0bd-2a479a0b01f4/oauth2/token` |

All API endpoints in §6 and §7 are relative to the **API base** URL only. All traffic is HTTPS only.

<a id="onboarding"></a>
## 3. Platform onboarding

Contact us at [partner@onfirehealth.com](mailto:partner@onfirehealth.com). You will need to give us the **redirect URI** you intend to use. It must be `https://`, and it can be updated later. Onfire registers your Connected App and gives you a `client_id` and `client_secret` — your OAuth client credentials (store securely). This is per environment.

<a id="authentication"></a>
## 4. Practitioner authentication (OAuth 2.0)

Onfire uses the standard **authorization_code** grant via Stytch **Connected Apps**. Each practitioner consents once; you store the resulting tokens and call the API with the practitioner's access token.

**Onfire is purely a resource server.** It only **validates** the access token — the Connected Apps JWKS signature, the audience, the expiry, and the route's scope — and **never issues, refreshes, or stores** platform tokens. The entire token lifecycle (authorize, exchange, refresh) is between **your platform and Stytch**; Onfire is not in that loop.

**Note.** The token endpoint is a **separate host from your API base URL** — see the Token URL row for your environment in [§2](#environments). You cannot call it until you complete **step 1** below and receive a `code` — calling it first (e.g. with just your `client_id`/`client_secret` and no code) returns `unauthorized_client`.

### 4.1 Connect a practitioner (one-time consent)

This is the actionable sequence:

1. Generate a random, unguessable `state` value and **persist it server-side** against whatever record represents "this practitioner is mid-connection" in your system — you'll validate it when the browser returns in step 3.
2. Redirect the practitioner to the **authorize URL** ([§2](#environments)) with your `client_id`, `redirect_uri`, `response_type=code`, that `state`, and the requested `scope=payment-connection offline_access`. `payment-connection` grants access to every partner route, and `offline_access` is what makes Stytch return a refresh token. You can request narrower scopes instead, such as `invoices:read`; see [Scopes](https://onfirehealth.com/developers/authentication#scopes).

   For example, against staging with dummy values:

   ```
   # Staging — see §2 for the Authorize URL per environment
   https://staging-partner.onfirehealth.com/oauth/authorize?response_type=code&client_id=connected-app-test-12345678-4c3d-4e57&redirect_uri=https%3A%2F%2Fapp.example.com%2Foauth%2Fcallback&scope=payment-connection%20offline_access&state=123456-unguessable-sha
   ```

   The authorize URL requires the practitioner to already be logged into their own Onfire account. If they are not, it redirects to login and then back here, and then renders the consent widget. A practitioner who hasn't accepted the Partner Terms is asked to accept them on the way ([§1.1](#partner-terms)). There is **no payout or bank-account gate** on this page: a practitioner who has not finished payout setup can still connect your platform. Payout readiness is the practitioner's concern and does not affect the connection or your token.

   `redirect_uri` on this URL is informational. The value that actually sends the practitioner back to you is the one **registered against your `client_id`**. Keep the query-string value identical to the registered one, and do not treat the query string as your security boundary.
3. **On approval:** Onfire redirects back to your registered `redirect_uri` with `?code=…&state=…`.
   **On denial** — the practitioner declines consent — you instead receive `?error=access_denied&error_description=…&state=…` (RFC 6749 §4.1.2.1-style).
   Either way: verify the returned `state` matches the one you generated in step 1 and haven't already consumed — this is your CSRF protection — and discard/reject it if it doesn't. If `error` is present, stop; do not attempt a token exchange.
4. Exchange the `code` at **Stytch's token endpoint** — the Token URL for your environment, from [§2](#environments) — using HTTP Basic auth with `client_id:client_secret`:

   ```
   # STYTCH_TOKEN_URL = the Token URL for your environment — see §2
   curl -X POST "$STYTCH_TOKEN_URL" \
     -u "$CLIENT_ID:$CLIENT_SECRET" \
     -d grant_type=authorization_code \
     -d code="<code>" \
     -d redirect_uri="https://platform.example.com/api/oauth/callback"
   # → { "access_token": "...", "refresh_token": "...", "expires_in": 3600, ... }
   ```

`redirect_uri` in the exchange must match the one on the authorize request. Store the `access_token` + `refresh_token` **per practitioner**, encrypted at rest. The access token is a JWT scoped to exactly that practitioner — it can never act for another.

### 4.2 Refresh

When the access token nears or reaches expiry, exchange the refresh token at the **same Stytch token endpoint** (`grant_type=refresh_token`) for a new access token. Onfire is not involved.

```
# Same Stytch token endpoint; Onfire is not involved.
curl -X POST "$STYTCH_TOKEN_URL" -u "$CLIENT_ID:$CLIENT_SECRET" \
  -d grant_type=refresh_token -d refresh_token="<refresh_token>"
```

Refresh tokens are per practitioner. Serialize refreshes for one connection, so two workers don't race on the same refresh token.

### 4.3 Access token TTL

The access token is **issued and timed by Stytch**, its lifetime is surfaced to you as `expires_in` in the token-exchange response and as the `exp` claim in the JWT. The current lifetime is **3600 seconds (60 minutes)**.

**Read `expires_in` programmatically** rather than hardcoding 3600. Refresh **proactively** shortly before it elapses; because there is **no clock-skew leeway** in validation, refresh slightly ahead of `exp` rather than exactly at it. Also refresh **reactively on a `401`** (see [§9](#errors)).

### 4.4 Calling the API

Send the practitioner's access token as a bearer token:

```
Authorization: Bearer <access_token>
```

<a id="resolve-practitioner"></a>
## 5. Resolve the practitioner — `GET /api/partner/v1/me`

The access token does **not** carry `partner_public_id`. Call `/me` once per connection, right after consent, and store the result. `partner_public_id` is the stable key Onfire uses to attribute invoices, Checkout Sessions, and webhooks to this practitioner — key your connection record on it, not on an organization id alone.

```
curl "$BASE/api/partner/v1/me" -H "Authorization: Bearer $ACCESS_TOKEN"
```

```
{
  "partner_id": 42,
  "partner_public_id": "prt_9f1c3a7b8d2e4f60a1b2c3d4e5f60718",
  "partner_name": "The Happy Health Co",
  "bill_com_vendor_status": "VERIFIED"
}
```

`partner_public_id` is the **routing key**: every webhook you receive carries it, so this mapping is how you attribute events to the right practitioner. `bill_com_vendor_status` reports payout readiness only. It does not gate the connection.

Calling `/me` also tells Onfire your app acts for this practitioner. Once they accept the Partner Terms, that's what starts events for records other apps created ([§7](#webhooks)).

<a id="apis"></a>
## 6. APIs

### 6.1 List rate cards — `GET /api/partner/v1/rate-cards`

Returns the calling practitioner's **active** rate cards (no cross-tenant data). Optional query params: `type_filter` (`bundle` or `addOn`), `search`, `sort_by` (`<field>_asc` or `<field>_desc`), `skip`, `limit`.

```
curl "$BASE/api/partner/v1/rate-cards" -H "Authorization: Bearer $ACCESS_TOKEN"
```

```
[
  {
    "rate_card_id": 1201,
    "partner_id": 42,
    "company": "The Happy Health Co",
    "product_name": "Initial Consultation",
    "ref_id": "rc_7c2a91e4",
    "sub_title": "60-minute intake",
    "type": "bundle",
    "duration": "6", // installment months
    "full_price": "2050.00",
    "installments_price": "1999.50",
    "full_price_only": false,
    "selling_mode": "finite",
    "subscription_price": null,
    "sells": "service",
    "default_shipping_amount": null,
    "default_tax_amount": null,
    "default_tax_label": null,
    "created_at": "2026-06-01T12:00:00Z",
    "updated_at": "2026-06-01T12:00:00Z"
  },
  {
    "rate_card_id": 1202,
    "partner_id": 42,
    "company": "The Happy Health Co",
    "product_name": "Monthly Membership",
    "ref_id": "rc_4be019d2",
    "type": "bundle",
    "duration": null,
    "full_price": "149.00", // = subscription_price on a subscription card
    "installments_price": null,
    "full_price_only": false,
    "selling_mode": "ongoing",
    "subscription_price": "149.00", // charged every month until the member cancels
    "created_at": "2026-06-01T12:00:00Z",
    "updated_at": "2026-06-01T12:00:00Z"
  }
]
```

Use the `ref_id` when creating an invoice or a Checkout Session. You display the price; you never set it. Key on `ref_id`, not `rate_card_id`: the integer id differs between environments.

<a id="subscription-rate-cards"></a>
#### Subscription rate cards

`selling_mode` says what kind of rate card it is:

- **`finite`**: a one-time purchase. `full_price` is the price, and `installments_price` / `duration` describe the installment option when one is offered. A client can choose the installment option only once they have passed Onfire Health's identity check, on the hosted page ([The client's identity check](#identity-check)).
- **`ongoing`**: a **subscription**. The member is charged `subscription_price` **every month until they cancel**. `full_price` carries the same figure so a price column is never blank, but it is a monthly charge, not a one-time price: check `selling_mode` before labelling it. `installments_price` and `duration` are always `null`.

To sell a subscription, create a Checkout Session for it ([§6.4](#checkout-sessions)) with `quantity` 1. A subscription rate card can't be invoiced yet ([§6.2](#create-invoice)).

<a id="goods-rate-cards"></a>
#### Goods rate cards

`sells` says what a rate card sells: **`goods`** (a physical item, such as a device) or **`service`** (everything else, and every card made before the field). A goods card is always paid in full: its `installments_price` and `duration` are `null`, and it is never `ongoing`. To list only one kind, add `?sells=goods` or `?sells=service` to the list request.

A goods card may carry the practice's usual shipping and tax for it: `default_shipping_amount`, `default_tax_amount` and `default_tax_label`. They prefill the shipping and tax when the practice sends the card from the Onfire partner app. They are **not** added to a Checkout Session or invoice you create: send your own `fees` lines ([Orders](#orders)), using these figures if you like. Onfire collects the tax the practice supplies and doesn't calculate it. All three are `null` on a service card.

To fetch one rate card by its `ref_id`: `GET /api/partner/v1/rate-cards/ref/{ref_id}`.

<a id="create-invoice"></a>
### 6.2 Create an invoice — `POST /api/partner/v1/invoices`

Creates an invoice for a guest and emails them an Onfire-hosted payment link. The **amount is derived server-side from the rate card** — you cannot supply it. The email goes out on staging too, so use a guest address you control when testing.

Invoices are for **`finite`** rate cards only. A subscription (`selling_mode: "ongoing"`) rate card is refused with a `422`; sell it through a Checkout Session instead ([§6.4](#checkout-sessions)).

**Request body**

| Field | Type | Required | Notes |
|---|---|---|---|
| `ref_id` | string | yes | The rate card's `ref_id`. |
| `external_invoice_ref` | string | yes | **Your** invoice id. Idempotency key (see below). |
| `client_email` | string (email) | yes | Guest email (where the pay link is sent). |
| `client_name` | string | yes | Guest name. |
| `client_phone` | string | no | Guest phone. |
| `client_billing_address` | object | no | Guest billing address: `line1`, `city`, `state`, `postal_code`, and optionally `line2` and `country`. |
| `external_client_ref` | string | no | Your id for the guest; echoed back on webhooks to correlate multiple invoices for the same guest. |
| `payment_terms_days` | `0`, `15` or `30` | no | Due on receipt (`0`), Net 15 or Net 30. Default: the practitioner's setting (Net 0 unless they changed it). |
| `due_date` | date (`YYYY-MM-DD`) | no | Default: the invoice date plus the terms. Not before the invoice date (`422`). A date that doesn't match the terms makes them read `Custom`. |
| `reminders_before_due` | boolean | no | Email the guest before the due date. Default: the practitioner's setting. Never sent for an invoice due on its invoice date. |
| `reminders_after_due` | boolean | no | Email the guest 3 and/or 7 days after the due date, at most twice. Default: the practitioner's setting. |
| `note_to_client` | string (≤ 500) | no | Shown to the guest in the invoice and reminder emails and on the pay page. |
| `internal_note` | string (≤ 2,000) | no | The practitioner's own note. Never sent to the guest. |

**Phone and address are optional.** Leave `client_phone` and `client_billing_address` out, or send `null`, when you don't hold them for the guest. A blank value counts as not sent and is stored as `null`:

- a `client_phone` that is empty or only whitespace;
- a `client_billing_address` that is `""`, `{}`, or has `line1`, `city` and `postal_code` all blank, whatever `state`, `line2` and `country` hold (forms often default those dropdowns).

Once any of `line1`, `city` or `postal_code` is filled in, the address must be complete: `line1`, `city`, `state` and `postal_code` are all required, or the request is refused with a `422`. A value of only whitespace counts as missing. On a complete address, a blank `line2` or `country` is stored as `null`. `client_name` is always required and can't be blank.

```
curl -X POST "$BASE/api/partner/v1/invoices" \
  -H "Authorization: Bearer $ACCESS_TOKEN" -H "Content-Type: application/json" \
  -d '{
    "ref_id": "rc_7c2a91e4",
    "external_invoice_ref": "BIO-2026-000123",
    "client_email": "guest@example.com",
    "client_name": "Jane Doe",
    "external_client_ref": "patient_5567"
  }'
```

**Response `201`** (`InvoiceResponse`, abridged; the full shape is in [§6.3](#reading-invoices)):

```
{
  "invoice_id": "3f2a1c4e-9b7d-4a2f-8c1e-0d6a5b4c3e21",
  "invoice_public_id": "inv_3Kp9...",
  "status": "open",
  "amount": "2050.00",
  "currency": "USD",
  "external_invoice_ref": "BIO-2026-000123",
  "external_client_ref": "patient_5567",
  "pay_url": "https://payment.onfirehealth.com/pay/inv_3Kp9...",
  "created_at": "2026-06-24T17:00:00Z"
}
```

Onfire sends the email, you can store the `pay_url` to show in the UI for user to manually send/resend. Use `pay_url` exactly as returned; don't build pay links yourself. Store `invoice_id` too: it's the key the retrieve endpoint takes. You receive an `invoice.open` webhook immediately, then `invoice.paid` once they pay.

**Payment terms and due dates.** Every invoice response carries `payment_terms` (`{days, name, custom_due_date}`; `name` is `Due on receipt`, `Net 15`, `Net 30` or `Custom`), `due_date`, `past_due` and `days_past_due`, `reminders` (`{before_due, after_due, stopped_by_client}`), `note_to_client`, `internal_note`, `marked_uncollectible_at`, `uncollectible_reason`, and the mark-paid fields `paid_out_of_band`, `out_of_band_method`, `out_of_band_received_on`, `out_of_band_note` and `marked_paid_at`. `past_due` is a flag, not a status: an `open` invoice whose due date has passed, read in the invoice's time zone. Its pay link keeps working at the quoted price. Invoices created before payment terms launched have `payment_terms` and `due_date` `null` and are never past due. `note_to_client` and `internal_note` are `null` on an invoice another app created.

**Change, mark uncollectible, reopen, mark paid** (your own invoices only; another app's or the portal's is `404`):

- `PATCH /api/partner/v1/invoices/{invoice_id}` with any of `due_date`, `note_to_client`, `internal_note`, `reminders_before_due`, `reminders_after_due`. Only while the invoice is `open` (`409` otherwise). A new due date sends `invoice.due_date_changed`; the guest is not emailed about it from the API.
- `POST /api/partner/v1/invoices/{invoice_id}/mark-uncollectible` with an optional `{"reason": "client_unreachable" | "agreed_not_to_collect" | "other"}`. The invoice becomes `uncollectible`, its pay link stops working and reminders stop. The guest is not emailed. `409` unless `open`. Onfire Health records the status only: it posts no journal entry, credit memo or bad-debt expense anywhere. Record the write-off in your accounting system (QuickBooks Online and Xero: a bad-debt credit note; NetSuite: a credit memo; Stripe: mark the invoice `uncollectible`), from the `invoice.marked_uncollectible` event or the invoice's `status`.
- `POST /api/partner/v1/invoices/{invoice_id}/reopen` returns an uncollectible invoice to `open` with a new pay link. `409` unless `uncollectible`.
- `POST /api/partner/v1/invoices/{invoice_id}/mark-paid` with `{"method": "cash" | "check" | "other", "received_on": "YYYY-MM-DD", "note": "..."}` (`note` optional, up to 500 characters) records that the guest paid you outside Onfire Health. One-time invoices only, from `open` or `uncollectible`. The invoice becomes `paid` with `paid_out_of_band: true`, its pay link stops working and reminders stop; the guest is not emailed. You receive `invoice.paid` with `paid_out_of_band: true` and no `payment_reference`. Onfire Health charges no fee and pays nothing out for it, and it can't be refunded through Onfire Health. It can't be undone. `409` for a subscription invoice, an invoice a payment has already started on (including an installment plan, or the guest starting to pay in the last 30 minutes), or any other status; `422` for a `received_on` after today.

**Idempotency.** `external_invoice_ref` is unique per practitioner and Platform. Re-POSTing the same `ref` returns the existing invoice (same `invoice_public_id`) with **no** duplicate and **no** second event. Use a stable ref and retry safely. Another Platform connected to the same practitioner can use the same values without colliding.

<a id="reading-invoices"></a>
### 6.3 Reading invoices

Outbound webhooks are the primary way invoice state reaches a Platform, but delivery is **at-least-once** and can be missed. These read endpoints let a Platform **reconcile or backfill** — poll for the current state, or look an invoice up by your own reference. They use the same `Authorization: Bearer <access_token>` credential as create.

By default both are **scoped to the practitioner AND the calling Connected App**: you see only the invoices you created, whole, with full guest details. Add `?scope=all` to see **every** invoice of the practitioner, including those other Platforms or the partner portal created. `?scope=all` works only for a practitioner who has accepted the Partner Terms ([§1.1](#partner-terms)), and only on a connection they haven't revoked. Otherwise it's a `403` (below).

#### List invoices — `GET /api/partner/v1/invoices`

| Query param | Type | Default | Notes |
|---|---|---|---|
| `scope` | `all` | — | Include every invoice of the practitioner, not only yours. |
| `status` | invoice status | — | Filter by lifecycle status: `open`, `processing`, `paid`, `void`, `refunded`, `returned`. |
| `external_invoice_ref` | string | — | Reconcile a single invoice by your own reference (exact match). |
| `skip` | int | `0` | Pagination offset. |
| `limit` | int | `100` | Page size, 1–200. |

Results are newest-first, wrapped in a pagination envelope (item abridged):

```
curl -X GET "$BASE/api/partner/v1/invoices?status=open&limit=50" \
  -H "Authorization: Bearer $ACCESS_TOKEN" \
  -H "Accept: application/json"
```

```
{
  "invoices": [
    {
      "invoice_id": "3f2a1c4e-9b7d-4a2f-8c1e-0d6a5b4c3e21",
      "invoice_public_id": "inv_9xKq…",
      "partner_id": 7,
      "member_id": null,
      "status": "open",
      "amount": "150.00",
      "currency": "USD",
      "client_name": "Jane Doe",
      "client_email": "client@example.com",
      "client_phone": "+14155550101",
      "client_billing_address": {"line1": "1 Market St", "line2": null, "city": "San Francisco", "state": "CA", "postal_code": "94105", "country": "US"},
      "external_client_ref": "patient_5567",
      "external_invoice_ref": "your-ref-1",
      "rate_card_ref": "HC-001",
      "rate_card_name": "General Consultation",
      "checkout_session": {"public_id": "cs_…", "status": "open", "payment_status": "unpaid", "expires_at": null, "success_url": null, "cancel_url": null},
      "is_own": null,
      "pay_url": "https://payment.onfirehealth.com/pay/inv_9xKq…",
      "created_at": "2026-06-08T12:00:00Z",
      "updated_at": "2026-06-08T12:00:00Z"
    }
  ],
  "total": 1,
  "page": 1,
  "page_size": 50
}
```

`checkout_session` summarizes the Checkout Session the invoice's payment runs in, and is `null` for an older invoice that has none.

#### Retrieve one invoice — `GET /api/partner/v1/invoices/{invoice_id}`

`{invoice_id}` is the Onfire UUID returned in the create response. If you only hold your own reference, use the list endpoint's `external_invoice_ref` filter instead. A `404` is returned for an unknown id — or one belonging to another partner or Connected App, since a cross-tenant read is indistinguishable from not-found. Add `?scope=all` to retrieve an invoice another app created. An id that isn't a UUID (an `inv_…` id, or your own reference) is a `422`: a bug in your code, not a missing invoice.

```
curl -X GET "$BASE/api/partner/v1/invoices/3f2a1c4e-9b7d-4a2f-8c1e-0d6a5b4c3e21" \
  -H "Authorization: Bearer $ACCESS_TOKEN" \
  -H "Accept: application/json"
```

Returns a single invoice object — the same shape as an item in the list above. `POST` create response returns this same object shape too (including `rate_card_ref`), so you can persist the full record straight from create. The [error semantics (§9)](#errors) apply to these endpoints too (`401` ⇒ refresh/re-auth, `403` ⇒ scope/consent).

#### Invoices you didn't create: `?scope=all`

With `?scope=all`, every invoice carries `is_own` (without it, `is_own` is `null`):

- **`is_own: true`**: you created it. The record is whole.
- **`is_own: false`**: another Platform or the partner portal created it. It carries `client_name` and `client_email`. `client_phone`, `client_billing_address`, `member_id`, `invoice_public_id` and `pay_url` are present but `null`, and so are the `checkout_session` summary's `public_id`, `success_url` and `cancel_url`. Identify these invoices by `invoice_id`.

```
curl -X GET "$BASE/api/partner/v1/invoices?scope=all" \
  -H "Authorization: Bearer $ACCESS_TOKEN" \
  -H "Accept: application/json"
```

```
{
  "invoices": [
    {
      "invoice_id": "00000000-0000-4000-8000-0000000000a1",
      "invoice_public_id": null,
      "is_own": false,
      "status": "paid",
      "amount": "2050.00",
      "currency": "USD",
      "client_name": "Example Guest",
      "client_email": "guest@example.com",
      "client_phone": null,
      "client_billing_address": null,
      "member_id": null,
      "pay_url": null,
      "external_invoice_ref": "their-invoice-ref-0001",
      "rate_card_ref": "rc_fixture01",
      "created_at": "2026-06-29T17:50:00Z"
    }
  ],
  "total": 1,
  "page": 1,
  "page_size": 100
}
```

Two things to watch:

- **Reconcile your own invoices with the default scope.** Under `?scope=all`, an `external_invoice_ref` filter can also match another app's invoice that happens to use the same reference. References are unique only within your app.
- **A `403` on `?scope=all` for a practitioner who hasn't accepted isn't an error to retry.** Fall back to the invoices you created. If it helps your users, let the practitioner know they can accept the Partner Terms in the Onfire partner portal.

<a id="checkout-invoices"></a>
#### Invoices from a completed checkout (`source: "checkout"`)

Every Checkout Session that completes with a payment also creates **one invoice**, so a sale made through any checkout path (a Checkout Session you create, a payment link, the practice's own pages) shows up with the invoices, in the API, in `invoice.*` webhooks and in the partner portal. A Checkout Session made from an invoice ([§6.2](#create-invoice)) doesn't: that invoice is already the record.

Such an invoice is a receipt, not a request for payment:

- **`source` is `checkout`.** Every invoice now carries `source`: `partner_api` (a Connected App created it), `partner_portal` (the practice created it in the portal) or `checkout`. It can be `null` on an invoice made another way.
- **It is born `paid` or `processing`.** `paid` when a card paid in full; `processing` while a bank debit settles, then `paid`, or `returned` if the debit fails or the bank returns it. Its `amount` and lines are what the payer agreed to: what was charged, or, on an order paid over time, the total over time, of which today's payment is the first part ([Invoices for an order paid over time](#invoices-over-time)). A refund makes it `refunded`, as for any invoice. You receive `invoice.paid` or `invoice.processing` when it is created, never `invoice.open`, and no `invoice.past_due` or `invoice.due_date_changed`. A subscription or installment plan gets one invoice, for its first payment; renewals and later installments don't create invoices.
- **Its dates are the checkout's.** `invoice_date` and `due_date` are the day the checkout completed (in the practice's time zone), on terms of Net 0. `checkout_session.completed_at` has the exact time.
- **The guest is never emailed about it,** and no reminders are sent.
- **`external_invoice_ref` is `checkout:` and the Checkout Session's `client_reference_id`**, or its `cs_…` when it has none. The prefix keeps it apart from the references you give invoices you create; in the rare case another invoice already has that reference, it ends in `:` and a short suffix. Find it with the list endpoint's `external_invoice_ref` filter, or by `checkout_session.public_id`.
- **`amount` is what the payer agreed to**, after any discount code and before any card surcharge (on an order paid over time, the total over time), and `rate_card_ref` is the order's first item.
- **`line_items` lists the order**, in `position` order: one `order` line per item (`rate_card_ref`, `quantity`, `unit_price`, `line_total`), an `adjustment` line with a negative amount for a discount code, and one `fee` line per shipping or tax line. The lines sum to `amount`. `line_items` is empty on an invoice you created.
- **Nothing on it can be changed.** It can't be voided, edited, marked uncollectible or marked paid, and its pay link isn't resent. The same holds for any invoice that is `paid` or `processing`.

If you already record a sale from `checkout_session.payment_paid` (or `payment_processing`), the matching `invoice.paid` (or `invoice.processing`) is the same money. Record it once: a `checkout` invoice's `external_invoice_ref` carries the `client_reference_id` (or `cs_…`) you already hold, and a read of it names the Checkout Session in `checkout_session.public_id`. A checkout that completes as `no_payment_required` (a subscription's free trial) creates no invoice; one a discount code brings to `0.00` completes as `paid` and gets a `0.00` invoice.

<a id="checkout-sessions"></a>
### 6.4 Checkout Sessions — `POST /api/partner/v1/checkout-sessions`

A hosted payment page for one charge. If you already integrate Stripe Checkout, this is the same loop: create a Checkout Session server-side when the payer is ready, send them to its URL, and when they land back on your `success_url` retrieve the session and record the payment. Onfire does **not** email a pay link for this path — you send the payer to `payer_url`.

#### Create

| Field | Type | Required | Notes |
|---|---|---|---|
| `items` | array | yes | 1 to 20 items, each priced from the practitioner's rate card. Each item is `ref_id` (the rate card's string `ref_id` from §6.1) and `quantity`, 1 (the default) to 99. There is no inline price. Sending `amount` or any unknown key is a `422`. A session's only item may be a subscription rate card at quantity 1 ([§6.1](#subscription-rate-cards)); above 1 there is `subscription_quantity_not_one`. More than one item, a quantity above 1, or any fee line makes the session an **order** ([below](#orders)). The payer signs up for a subscription on the hosted page. |
| `fees` | array | no | 0 to 10 shipping and tax lines you calculated, each shown to the payer and charged as you sent it ([Orders](#orders)). Omitted and `[]` are the same request. |
| `client_reference_id` | string | no | Your booking or order id. When present, it makes create **idempotent**: the same body again returns `200` with the same session; a different body under the same key is `409`. |
| `client` | object | no | The guest, if you know them: `name`, `email`, `phone`, all optional. |
| `success_url` | string (URL) | no | Must be `https://`. Your own query string is preserved. See the redirect below. |
| `cancel_url` | string (URL) | no | Must be `https://`. A plain link: nothing is appended, and the session stays `open`. |
| `metadata` | object | no | JSON, at most 2 KB. Echoed back verbatim on create, on retrieve, and on `checkout_session.*` webhooks. Never shown to the payer. Once the practitioner accepts the Partner Terms, it reaches every app they have connected: no clinical or health information ([§1.1](#partner-terms)). |
| `expires_at` | timestamp | no | 30 minutes to 30 days ahead. Default is 7 days. |

```
curl -X POST "$BASE/api/partner/v1/checkout-sessions" \
  -H "Authorization: Bearer $ACCESS_TOKEN" -H "Content-Type: application/json" \
  -d '{
    "items": [{"ref_id": "rc_7c2a91e4", "quantity": 1}],
    "client_reference_id": "booking-123",
    "client": {"name": "Jane Doe", "email": "guest@example.com"},
    "success_url": "https://app.example.com/selfbooking/123?client=abc",
    "cancel_url": "https://app.example.com/selfbooking/123",
    "metadata": {"event_template_id": "123"}
  }'
```

**Response `201`** (abridged). It carries `id` (UUID), `public_id` (`cs_…`), `payer_url` (send the payer here), `amount`, `currency`, `status: open`, `payment_status: unpaid`, and everything you authored. `amount` is the In Full total off the rate card, as a decimal string. For a session made with an invoice it is the invoice's `amount`. Every session also carries each item's `product_name`, `unit_price` and `line_total`, the `fees` you sent, and the totals `subtotal`, `discount_amount`, `shipping_total`, `tax_total` and `fee_total` ([Orders](#orders)).

```
{
  "id": "6d5f1a2b-3c4d-5e6f-7081-92a3b4c5d6e7",
  "public_id": "cs_MOqbx9zX…",
  "payer_url": "https://payment.onfirehealth.com/checkout/cs_MOqbx9zX…",
  "amount": "2050.00",
  "currency": "USD",
  "status": "open",
  "payment_status": "unpaid",
  "items": [{"ref_id": "rc_7c2a91e4", "quantity": 1, "position": 0,
             "product_name": "Initial consult", "unit_price": "2050.00", "line_total": "2050.00"}],
  "fees": [],
  "subtotal": "2050.00",
  "discount_amount": "0.00",
  "shipping_total": "0.00",
  "tax_total": "0.00",
  "fee_total": "0.00",
  "client_reference_id": "booking-123",
  "client": {"name": "Jane Doe", "email": "guest@example.com", "phone": null},
  "success_url": "https://app.example.com/selfbooking/123?client=abc",
  "cancel_url": "https://app.example.com/selfbooking/123",
  "metadata": {"event_template_id": "123"},
  "expires_at": "2026-07-01T17:00:00Z",
  "completed_at": null
}
```

An identical retry — same `client_reference_id` and the same body — returns `200` with that same session. A different body under the same `client_reference_id` is `409`, and that includes a recalculated `expires_at` or new `metadata`: build the body once and resend it as is. There is **no list endpoint**. Keep your own `client_reference_id` → `public_id` mapping from this response if you need to find sessions later.

<a id="orders"></a>
#### Orders: several items, quantities, shipping and tax

A session with more than one item, any `quantity` above 1, or any fee line is an **order**. Send one when the payer buys several products at once, or when you add shipping or tax. A session with one item at quantity 1 and no fees works exactly as before.

**The rules for an order:**

- **Every item is a rate card with an In Full price that isn't a subscription.** A subscription card, a card with no In Full price, or an Onfire Health checkout-flow card is a `422` `order_requires_one_time`. A card also sold in installments is allowed.
- **The payer pays the whole order in full, or over time.** When exactly one item is a card sold in installments, at quantity 1, the hosted page also offers paying over time ([Paying an order over time](#paying-over-time)); otherwise it offers only payment in full. Paying over time needs the client's identity check ([The client's identity check](#identity-check)). There are no subscriptions on an order.
- **The price is fixed when you create the session.** Each item's `unit_price` is the card's In Full price at that moment. If the practitioner later changes or deactivates the card, the order stays payable at the price you were shown.
- **Fee lines are yours.** Each is `kind` (`shipping` or `tax`), a `label` the payer sees (1 to 100 characters), an `amount` (0.00 or more, at most two decimal places; send it as a string such as `"12.50"`), and an optional `ref_id` of your own (up to 100 characters, unique within the session). Onfire Health charges the amounts as sent. It does not calculate or recalculate tax, and the payer cannot change any line.
- **The total is at least $1.00.** Products plus fees under $1.00 is a `422` `amount_below_minimum`.
- **Discount codes.** An order with more than one item takes no discount code. An order with one item (at any quantity, with or without fees) still takes the practitioner's codes: the code comes off that item's line total once, never off shipping or tax.
- **Card surcharge.** When the payer pays by card, the surcharge is worked out on the whole total, shipping and tax included, as for any card payment. It is never part of `amount`.

**Worked example.** Two units of one product at $120.00, one of another at $45.00, $12.50 shipping and $22.75 tax:

```
curl -X POST "$BASE/api/partner/v1/checkout-sessions" \
  -H "Authorization: Bearer $ACCESS_TOKEN" -H "Content-Type: application/json" \
  -d '{
    "items": [
      {"ref_id": "rc_7c2a91e4", "quantity": 2},
      {"ref_id": "rc_19be03aa", "quantity": 1}
    ],
    "fees": [
      {"kind": "shipping", "label": "Standard shipping (cold pack)", "amount": "12.50", "ref_id": "ship-std"},
      {"kind": "tax", "label": "CA sales tax", "amount": "22.75"}
    ],
    "client_reference_id": "order-0002",
    "client": {"name": "Jane Doe", "email": "guest@example.com"},
    "success_url": "https://app.example.com/orders/0002/done",
    "cancel_url": "https://app.example.com/orders/0002"
  }'
```

The response (abridged) itemizes the order exactly as the payer sees it:

```
{
  "amount": "320.25",
  "currency": "USD",
  "items": [
    {"ref_id": "rc_7c2a91e4", "quantity": 2, "position": 0,
     "product_name": "Peptide kit", "unit_price": "120.00", "line_total": "240.00"},
    {"ref_id": "rc_19be03aa", "quantity": 1, "position": 1,
     "product_name": "Bacteriostatic water", "unit_price": "45.00", "line_total": "45.00"}
  ],
  "fees": [
    {"kind": "shipping", "label": "Standard shipping (cold pack)", "amount": "12.50", "ref_id": "ship-std", "position": 0},
    {"kind": "tax", "label": "CA sales tax", "amount": "22.75", "ref_id": null, "position": 1}
  ],
  "subtotal": "285.00",
  "discount_amount": "0.00",
  "shipping_total": "12.50",
  "tax_total": "22.75",
  "fee_total": "35.25"
}
```

`amount` = `subtotal` − `discount_amount` + `fee_total`: 285.00 − 0.00 + 35.25 = 320.25. The retrieve and every `checkout_session.*` webhook carry the same lines and totals, so you can reconcile the payment against your order without a second lookup. `discount_amount` stays `0.00` until the session completes; on a single-item order the payer discounted, it is then the code's amount off.

<a id="paying-over-time"></a>**Paying an order over time.** When exactly one item of an order is a rate card sold in installments, at quantity 1, the payer chooses: pay in full, or pay over time. Over time, today's payment covers every other item, the fee lines and the first installment, and the remaining installments are charged monthly to the same card, or debited from the same bank account. The installment price and term are the card's when you created the session; a later change to the card doesn't change them. Once the session completes, four fields say how it was paid:

| Field | Paid in full | Paid over time |
|---|---|---|
| `payment_option` | `in_full` | `over_time` |
| `amount` | the order's price | the order's price paid in full (unchanged by how it was paid) |
| `amount_due_today` | the order's price | today's one payment |
| `schedule` | empty | each later installment's `date` and `amount` |
| `total_over_time` | null | `amount_due_today` plus every installment in `schedule` |

For example, an order whose price paid in full is $2,600.00, paid over time, reads `amount` `2600.00`, `amount_due_today` `1080.00`, five `schedule` entries of `400.00`, and `total_over_time` `3080.00`. To track the balance, add each `installment.paid` amount to `amount_due_today` and compare it with `total_over_time`. Today's payment, which includes the first installment, is reported by `checkout_session.*` events, never by `installment.paid`, which is sent only for the `schedule` entries, so this counts the first installment once. On these events `installment_number` and `installments_total` count the `schedule` entries (the first later installment is `1` of `5` in this example). Every figure is before any card surcharge. Before completion `payment_option`, `amount_due_today` and `total_over_time` are null and `schedule` is empty, and `amount` is the quote.

A bank payment completes the session as `payment_processing` and becomes `payment_paid` when it clears. If today's bank payment fails or is returned, the remaining installments are cancelled with nothing more owed. Today's payment is not an installment, so you hear it as for an order paid in full: the order's invoice moves to `returned` (`invoice.returned`). You then receive `installment.cancelled` with `failure` set (`code` and `returned: true`) and `installment_number` null. No `installment.failed` is sent for today's payment: `installment_number` `1` is always the first `schedule` entry. An order with two or more items sold in installments is paid in full only. A single item at quantity 1 with no fee lines keeps the options it always had, and its `payment_option` stays null.

<a id="identity-check"></a>**The client's identity check.** Paying over time lends to the client: they get the order now and pay for it later. So a client can start paying over time only once they have passed Onfire Health's identity check. The same holds for an installment plan on a single item. Paying in full needs no check. Neither does a subscription, though the hosted page doesn't let a client whose check didn't pass start one. It doesn't matter who created the session or invoice: one you created through the API, or a link or invoice the practice sent.

- **The check happens on the hosted page, never through the API.** The client completes it in the Onfire Payment App, the page at `payer_url` (or an invoice's `pay_url`), when they choose to pay over time. The partner API can't collect identity details, can't mark a client as checked, and has no field that skips the check.
- **What the client sees.** A client who hasn't done the check is asked to sign in and complete it before they pay over time. While their check is under review, paying over time isn't offered; they can pay in full now, or wait. Onfire Health emails them when the review is finished. The email links back to the checkout when it can; if it doesn't, the client opens the link they were sent again, while it is still open. If the check doesn't pass, paying over time isn't offered, and they can pay in full. A rate card sold only in installments can't be bought by a client whose check didn't pass. Nothing is charged when paying over time is refused.
- **What you see.** Nothing until the client pays. There is no webhook for the identity check, and no field on the Checkout Session or invoice says whether a client has passed it. While the client completes the check or waits for a review, the Checkout Session stays `open` and `unpaid` (an invoice stays `open`) until it is paid or expires, so allow time for a review when you set `expires_at`. If the client pays in full instead, it completes as any payment in full: on an order, `payment_option` `in_full`.
- **A plan that has started is never checked again.** Its later installments, retries, reschedules and a change of card or bank account go on whatever happens to the client's identity check afterwards.

**Each installment's `status`.** Every `schedule` entry also carries `status`: `scheduled` (not yet charged), `processing` (being charged, or a bank debit that hasn't cleared), `paid`, `failed`, or `cancelled` (it will not be charged). The `installment.*` webhooks tell you as each one changes; a retrieve shows where each stands. If the debits are rescheduled, `schedule` lists the installments still owed on their new dates in place of the old ones, so it never shows the same installment twice; `cancelled` means the installments ended, not that they moved.

**Lines the payer may remove, and fees that belong to a line.** Two optional fields on create:

- `items[].removable` (default `false`): the payer may take this line out of the order. At least one item must stay non-removable; marking every item removable is a `422` `all_items_removable`.
- `fees[].item_ref`: the `ref_id` of the item this fee belongs to, such as the shipping and tax of a device. A value that isn't the `ref_id` of one of the order's items is a `422` `invalid_fee`. Omit it for a fee on the whole order.

Both come back on the retrieve and on every `checkout_session.*` event, as `items[].removable` (always present, `false` unless you set it) and `fees[].item_ref` (null when the fee belongs to the whole order). They are part of the body that `client_reference_id` compares, but only when set, so a body without them hashes as before.

**When the payer removes a line.** On the hosted page the payer can remove a line marked `removable` before paying, and add it back. Removing a line also removes the fees that belong to it, and every figure is repriced: `amount`, the payment options and, for an invoice sent from the portal, the invoice's `amount`. Removing the one item paid over time leaves the order paid in full only. Once the payer has accepted a payment agreement or a payment has started, the order can no longer change.

- The removed line stays in `items` with `removed_by_client: true`, at its price. It is not part of `amount`, and its fees are gone from `fees`. Every other item reads `removed_by_client: false`. The field is on the retrieve and every `checkout_session.*` event.
- An invoice keeps the removed line, and the fees that belonged to it, in `line_items` with `removed_by_client: true`. The lines without it add up to the invoice's `amount`, which is what the client paid. So the amount paid can be lower than the amount first sent.
- The purchase email lists each removed line: "Not purchased: GPS running watch, removed by client". Don't ship it.

For the Foundation order below, removing the wearable makes it $2,320.00 paid in full, or $800.00 today and then 5 × $400.00 over time.

**Worked example: an order paid in full or over time.** A practice's Foundation order: labs at $400.00; a wearable at $249.99 that the client may remove, with $12.00 shipping and $18.01 tax that belong to it; and a membership at $1,920.00 paid in full, or $2,400.00 over 6 monthly installments.

```
curl -X POST "$BASE/api/partner/v1/checkout-sessions" \
  -H "Authorization: Bearer $ACCESS_TOKEN" -H "Content-Type: application/json" \
  -d '{
    "items": [
      {"ref_id": "rc_labs", "quantity": 1},
      {"ref_id": "rc_watch", "quantity": 1, "removable": true},
      {"ref_id": "rc_membership", "quantity": 1}
    ],
    "fees": [
      {"kind": "shipping", "label": "Shipping", "amount": "12.00", "item_ref": "rc_watch"},
      {"kind": "tax", "label": "Sales tax", "amount": "18.01", "item_ref": "rc_watch"}
    ],
    "client_reference_id": "order-0003",
    "success_url": "https://app.example.com/orders/0003/done"
  }'
```

- **Paid in full:** $400.00 + $249.99 + $1,920.00 + $30.01 = **$2,600.00**, in one payment. `amount_due_today` `2600.00`, `schedule` empty.
- **Paid over time:** **$1,080.00 today** (labs, wearable, its shipping and tax, and the first $400.00 installment), then **$400.00 × 5** monthly; **$3,080.00 in total over time**. `amount` stays `2600.00`. Nothing renews after the last installment.

The completed event for the over-time choice (abridged):

```
{
  "payment_option": "over_time",
  "amount": "2600.00",
  "amount_due_today": "1080.00",
  "total_over_time": "3080.00",
  "items": [
    {"ref_id": "rc_labs", "quantity": 1, "unit_price": "400.00", "line_total": "400.00", "removable": false, "removed_by_client": false},
    {"ref_id": "rc_watch", "quantity": 1, "unit_price": "249.99", "line_total": "249.99", "removable": true, "removed_by_client": false},
    {"ref_id": "rc_membership", "quantity": 1, "unit_price": "1920.00", "line_total": "1920.00", "removable": false, "removed_by_client": false}
  ],
  "fees": [
    {"kind": "shipping", "label": "Shipping", "amount": "12.00", "item_ref": "rc_watch"},
    {"kind": "tax", "label": "Sales tax", "amount": "18.01", "item_ref": "rc_watch"}
  ],
  "schedule": [
    {"date": "2027-02-15", "amount": "400.00", "status": "scheduled"},
    {"date": "2027-03-15", "amount": "400.00", "status": "scheduled"},
    {"date": "2027-04-15", "amount": "400.00", "status": "scheduled"},
    {"date": "2027-05-15", "amount": "400.00", "status": "scheduled"},
    {"date": "2027-06-15", "amount": "400.00", "status": "scheduled"}
  ]
}
```

<a id="invoices-over-time"></a>**Invoices for an order paid over time.** A practice can also send such an order from the partner portal as an invoice, with a due date and reminders. Its `line_items` list the order up front, and until it is paid its `amount` is the order's price paid in full. An invoice's `amount` is what the client agreed to pay, so when the client chooses to pay over time it becomes the total over time, and the product paid in installments is listed at its installment total; the other lines are unchanged and still sum to `amount`. The same holds for the `checkout` invoice Onfire Health records for any order paid over time through a Checkout Session: one you created through the API, or a link the practice sent. `amount_paid` on the invoice read is what has been paid so far, before any card surcharge; the schedule collects the rest. For the Foundation order:

| Invoice | Paid in full | Paid over time, by card | Paid over time, by bank |
|---|---|---|---|
| `amount` | `2600.00` | `3080.00` | `3080.00` |
| Membership line | `1920.00` | `2400.00` | `2400.00` |
| `status` when today's payment is taken | `paid` | `paid` | `processing`, then `paid` when the debit settles |
| `amount_paid` then | `2600.00` | `1080.00` | `0.00`, then `1080.00` |
| `amount_paid` after each installment | | adds `400.00` | adds `400.00` |

An installment refunded or charged back no longer counts toward `amount_paid`, though its `schedule` entry stays `paid` because it is not collected again; a returned bank debit no longer counts until it is collected. Rescheduling the debits moves no money, so `amount_paid` doesn't change. The same goes for an invoice paid by an installment plan (a single item paid in installments): it is `paid` from the first installment, and its `amount_paid` is what the plan has collected so far, not its whole `amount`.

The invoice read carries the same `payment_option` and `schedule` (with each installment's `status`) as the Checkout Session; before it is paid, and on any invoice not paid through a checkout, `payment_option` is null and `schedule` is empty. `invoice.*` events carry `amount` and `line_items` but not `payment_option`, `schedule` or `amount_paid`: an `invoice.paid` for `3080.00` on an order paid over time reports today's payment, and each later one arrives as an `installment.*` event. Later changes the practice makes to its rate cards don't change an invoice already sent.

**Webhooks report payment, not fulfilment.** `checkout_session.payment_paid`, `payment_processing` and `payment_failed` tell you about the money. Onfire Health doesn't know whether you've shipped an item; fulfilment is yours.

**Retrying.** `fees` is part of the body that `client_reference_id` compares: the same items and fees return `200` with the same session; a changed fee line under the same `client_reference_id` is `409`.

**Errors on create:** `item_count_out_of_range`, `quantity_out_of_range`, `duplicate_item` (send a card once, with a `quantity`), `order_requires_one_time`, `fee_count_out_of_range`, `invalid_fee`, `all_items_removable`, and `amount_below_minimum`. See [Errors](https://onfirehealth.com/developers/errors).

#### The redirect back

On completion the hosted page offers the payer a **Return** button to your `success_url` with `checkout_session_id=<public_id>` appended — for example `https://app.example.com/selfbooking/123?client=abc&checkout_session_id=cs_MOqbx9zX…`. Two differences from Stripe are worth designing for:

- **It is a button, not an automatic redirect.** A payer who closes the tab never arrives. Treat the redirect as the UX return path, and the `checkout_session.payment_paid` / `checkout_session.payment_processing` webhooks as the record of truth.
- **There is no `{CHECKOUT_SESSION_ID}` template.** The parameter is always appended under that fixed name. A literal placeholder in your URL passes through untouched.

#### Retrieve — `GET /api/partner/v1/checkout-sessions/{id}`

`{id}` is **either** the UUID from the create response **or** the `cs_…` `public_id` that arrives on the redirect, so you can retrieve straight off the redirect without keeping a map. Unknown, cross-tenant, and malformed ids are all the same `404`.

```
# {id} is the UUID from create, or the cs_… public_id from the redirect
curl -X GET "$BASE/api/partner/v1/checkout-sessions/cs_MOqbx9zX" \
  -H "Authorization: Bearer $ACCESS_TOKEN" \
  -H "Accept: application/json"
```

The body carries `status` (`open` → `complete` / `expired` / `cancelled`), `payment_status` (`unpaid` → `processing` → `paid`), `amount` / `currency`, `completed_at`, `items`, `fees` and the order totals ([Orders](#orders)), `client_reference_id`, `client`, `metadata`, and the URLs you authored. Card in full goes to `paid` synchronously; bank transfers sit in `processing` until they settle. Record the payment when `status` is `complete`, and treat `payment_status` of `processing` as pending settlement. `payment_status` can also be `no_payment_required`: the session completed with nothing charged, and no payment event follows. The [error semantics (§9)](#errors) apply here too.

**A Checkout Session another app created.** You can retrieve it by its `id` (which its webhooks give you once the practitioner has accepted the Partner Terms). `client.name` and `client.email` reach every app the practitioner has connected. `client.phone` goes only to the app that created the session, whether or not the practitioner has accepted. So do the hosted page (`public_id`, `payer_url`), the redirect URLs, and, until the practitioner accepts, the agreements: on another app's Checkout Session they're `null` (agreements `[]`).

<a id="webhooks"></a>
## 7. Webhooks

Onfire delivers `invoice.*` and `checkout_session.*` events for **all** your connected practitioners to the single endpoint registered for your Connected App. Route each event by `partner_public_id`.

By default you receive events for the records you created. Once a practitioner accepts the Partner Terms, you also receive events for their records that other Platforms or the partner portal created, starting once Onfire has seen your app act for that practitioner: a record you created, or any API call with their token (calling `/me` right after consent, [§5](#resolve-practitioner), is enough). [Tell your records from others'](#yours-or-others) before you act on an event.

### 7.1 Register your endpoint

Your platform-wide webhook endpoint (the single endpoint that receives every connected practitioner's `invoice.*` and `checkout_session.*` events for your Connected App) is **provisioned by Onfire**, not self-service — it's tied to your `client_id`, and setting it up requires access Platforms don't have. Send your receiver URL to [partner@onfirehealth.com](mailto:partner@onfirehealth.com) (the same contact as [onboarding, §3](#onboarding)) and we'll register it and send you the signing secret `whsec_…` (store it securely). Reach out to the same address to rotate the secret, disable/re-add the endpoint, or request a test delivery.

**Subscribe to other events by name.** An endpoint receives `invoice.*` by default. Every other event in [§7.2](#event-types) is opt-in by name. If you use Checkout Sessions, ask for at least `checkout_session.payment_processing` and `checkout_session.payment_paid` when you send your URL.

**Register before you create.** Until your endpoint is registered, events for what you create go to the practitioner's own endpoint, if they have one, and not to you. Get yours registered before creating anything for a real practitioner.

**Note.** `Settings → Developer` in the partner portal (`https://partner.onfirehealth.com/settings/developer`) is a **different, practitioner-level** self-service page — it lets an individual practitioner register a webhook endpoint scoped to their own account only. It is **not** the platform-wide endpoint described here, and registering there will not receive events for the practitioners connected through your Connected App.

<a id="event-types"></a>
### 7.2 Event types

| Event | When |
|---|---|
| `invoice.open` | Invoice created; awaiting payment. |
| `invoice.processing` | Payment initiated (e.g. ACH in flight). |
| `invoice.paid` | Payment settled. |
| `invoice.voided` | Invoice voided. |
| `invoice.refunded` | Payment refunded. |
| `invoice.returned` | Payment was returned: an ACH transaction reversed after it had settled, or a one-time bank debit that failed or was returned before it settled (the invoice was `processing`). |
| `invoice.past_due` | The invoice is still `open` the day after its due date (in the invoice's time zone). Sent once per due date. |
| `invoice.due_date_changed` | The practitioner changed an `open` invoice's due date. `due_date` carries the new one. |
| `invoice.marked_uncollectible` | The practitioner wrote the invoice off: status `uncollectible`, the pay link is closed. |
| `invoice.reopened` | An uncollectible invoice is `open` again, with a new pay link. |
| `checkout_session.payment_processing` | A Checkout Session bank transfer has been initiated and is pending settlement. The record of truth for that payment — the `success_url` return is only the UX path ([§6.4](#checkout-sessions)). |
| `checkout_session.payment_paid` | A Checkout Session payment has settled. Card in full lands here synchronously; a bank transfer arrives here after `payment_processing`. |
| `webhook.ping` | Connectivity test sent when the endpoint is registered. Carries no invoice. |

Onfire also sends these, each opt-in by name. They aren't needed for a payment flow.

| Event | When |
|---|---|
| `checkout_session.completed` | The guest completed the Checkout Session. |
| `checkout_session.expired` | The Checkout Session expired unpaid. |
| `checkout_session.cancelled` | The Checkout Session was cancelled. |
| `checkout_session.payment_failed` | A payment attempt failed. |
| `checkout_session.agreement_accepted` | The guest accepted one of the practitioner's agreements. `agreement` says which. |
| `subscription.enrolled` | A subscription began: its Checkout Session completed. |
| `subscription.renewed` | A renewal was paid. |
| `subscription.renewal_failed` | A renewal attempt failed. Sent for each attempt. |
| `subscription.lapsed` | The subscription ended unpaid. `lapse_cause` says why. |
| `subscription.cancelled` | The subscription was cancelled. `cancelled_via` says by whom. |
| `installment.paid` | An installment was paid. Sent for every installment, the first included. On an order paid over time, the first installment is part of today's payment, so it is sent for each `schedule` entry only. |
| `installment.failed` | An installment attempt failed, or a paid bank installment was returned. Sent for each attempt. |
| `installment.paused` | The plan was paused: collection stopped. `pause_cause` says why on card. |
| `installment.resumed` | A paused plan was resumed. |
| `installment.completed` | The last installment was paid. Sent after its `installment.paid`. |
| `installment.cancelled` | The plan was cancelled. `cancelled_via` says by whom. `failure` is set when it ended because today's payment on an order paid over time did not arrive. |

`subscription.*` events follow `checkout_session.*`: the app whose Checkout Session started the subscription (or, if no app did, the practitioner's own endpoint) gets the whole guest in `data.subscription.client`, as that Checkout Session named them, and every other app connected to the practice gets name and email, without `client.phone` or `checkout_session_public_id`. Every field of `client` is null when there is no Checkout Session. `data.subscription.interval` is `month` or `year`: how often the subscription renews, and so whether `amount` is a month's price or a year's.

`installment.*` events are sent for installment plans, and are routed and carry the guest exactly as `subscription.*` events do, in `data.installment`. `installment_number` ("3 of 6" is 3, never above `installments_total`, also after a reschedule) and `amount` are that installment's own, set on `paid` and `failed`. Use them, not `checkout_session.payment_paid`, which reports the plan's whole total for the first installment (on an order paid over time, the order's price paid in full for today's payment). A bank installment is `paid` when its debit settles, days after it started. If the bank returns a debit, you get `installment.failed` with `failure.returned: true`; if it had settled, the earlier `installment.paid` is not withdrawn. When Onfire Health has used up its retries for an installment, or the bank returned its debit for good, that `installment.failed` has `failure.retries_exhausted: true` and lists every attempt in `failure.attempts`; nothing more is tried on its own, and the practice's Primary Contact is emailed once. Today's payment on an order paid over time is not an installment: it never has an `installment_number`, and if it fails you get `invoice.returned` and `installment.cancelled` ([Paying an order over time](#paying-over-time)). On older bank plans whose debits Plaid schedules, `installment_number` counts payments, so a late or returned installment can shift it. The partner API reference (`openapi.json`) has every event's payload.

**What `checkout_session.*` `amount` means.** The retrieve and every `checkout_session.*` event carry the same `amount`. Until the session completes it is the quote: the invoice's `amount` for a session made with an invoice, else the card's price now. A discount code the payer enters is not taken off the quote. From `checkout_session.completed` on, `amount` is fixed at what the payer agreed to, after any discount code and before any card surcharge: the payment in full, a subscription's first period (`0.00` during a trial), or, for a single item paid in installments, the plan's total, not one installment (a plan's total can be higher than the full price). On an order paid over time it is the order's price paid in full; `total_over_time` and `amount_due_today` carry what is paid over time and today ([Paying an order over time](#paying-over-time)). Use the completed figure for bookkeeping; each installment's money is on its `installment.paid` event.

**Unknown event types.** Onfire may add event types, and new families are opt-in by name. Store and acknowledge an event type you don't recognise, and don't act on it. Never return non-2xx for one: that only causes retries.

<a id="payload"></a>
### 7.3 Payload

A versioned, Stripe-style envelope. PHI-minimal — correlation ids + money/status, and the guest's contact details once the practitioner has accepted the Partner Terms. Invoice events use `data.invoice`. Checkout Session events use `data.checkout_session`, and echo the `metadata` you authored verbatim. Route either family by `partner_public_id`.

```
{
  "id": "evt_b6b96615cb3d4172a5855ee92cf42d36",
  "type": "invoice.paid",
  "api_version": "2026-06-01",
  "created": 1782755598,
  "data": {
    "invoice": {
      "partner_public_id": "prt_9f1c3a7b8d2e4f60a1b2c3d4e5f60718",
      "invoice_public_id": "inv_3Kp9...",
      "status": "paid",
      "external_invoice_ref": "BIO-2026-000123",
      "external_client_ref": "patient_5567",
      "amount": "2050.00",
      "currency": "USD",
      "ref_id": "rc_7c2a91e4",
      "payment_reference": "pay_…",
      "payment_terms": {"days": 15, "name": "Net 15", "custom_due_date": false},
      "due_date": "2026-07-09",
      "past_due": false,
      "days_past_due": null,
      "reminders": {"before_due": true, "after_due": true, "stopped_by_client": false},
      "note_to_client": null,
      "internal_note": null,
      "marked_uncollectible_at": null,
      "uncollectible_reason": null
    }
  }
}
```

```
{
  "id": "evt_c7c07726dc4e5283b6966ff03d053e47",
  "type": "checkout_session.payment_paid",
  "api_version": "2026-06-01",
  "created": 1782755598,
  "data": {
    "checkout_session": {
      "id": "6d5f1a2b-3c4d-5e6f-7081-92a3b4c5d6e7",
      "public_id": "cs_MOqbx9zX…",
      "partner_public_id": "prt_9f1c3a7b8d2e4f60a1b2c3d4e5f60718",
      "status": "complete",
      "payment_status": "paid",
      "created_via": "oauth",
      "client_reference_id": "booking-123",
      "invoice_public_id": null,
      "amount": "2050.00",
      "currency": "USD",
      "items": [{"ref_id": "rc_7c2a91e4", "quantity": 1, "position": 0,
                 "product_name": "Initial consult", "unit_price": "2050.00", "line_total": "2050.00"}],
      "expires_at": "2026-06-25T17:00:00+00:00",
      "completed_at": "2026-06-24T18:00:00+00:00",
      "metadata": {"event_template_id": "123"},
      "payer": {"client_email_matched": true},
      "fees": [],
      "subtotal": "2050.00",
      "discount_amount": "0.00",
      "shipping_total": "0.00",
      "tax_total": "0.00",
      "fee_total": "0.00"
    }
  }
}
```

A few details of the bodies:

- **Timestamps** inside `checkout_session` are ISO 8601 with `+00:00`. Use a parser that accepts both that and `Z`.
- **Non-ASCII characters are escaped** (`café` arrives as `caf\u00e9`). This only matters if you re-serialize before verifying, which is wrong anyway ([§7.4](#signature)).
- **`payer.client_email_matched`** is on every `checkout_session.*` event. `true`: the guest you named and the paying member have the same email. `false`: they differ; review before you treat the booking as the guest's. `null`: no answer (no guest email was given, or no member is bound yet). Only the boolean is sent, never either email.
- **Invoice terms fields** (`payment_terms` through `uncollectible_reason`) mean what they mean on the API (§6.2). The notes reach only the app that created the invoice (or the practitioner's own endpoint); another app's copy carries `null`.
- **Order lines and totals** (`items`, `fees`, `subtotal` through `fee_total`) are the same as on the retrieve ([Orders](#orders)). They tell you what was paid for; they say nothing about shipping or fulfilment.
- **Field values can grow.** `payment_status` can also be `no_payment_required` ([§6.4](#checkout-sessions)). Don't assume a field holds only the values listed here.

#### The `client` block

Once the practitioner has accepted the Partner Terms, each `invoice.*` and `checkout_session.*` payload gains a `client` object. `data.invoice.client` is `{name, email, phone, billing_address}`, and `data.checkout_session.client` is `{name, email, phone}`. On records you created, it's the whole guest as you supplied it, with `null` for a phone or address you didn't send. On anything else, `phone` and `billing_address` are `null`.

```
"invoice": {
  "partner_public_id": "prt_9f1c3a7b8d2e4f60a1b2c3d4e5f60718",
  "invoice_public_id": "inv_3Kp9...",
  "status": "paid",
  "external_invoice_ref": "BIO-2026-000123",
  "external_client_ref": "patient_5567",
  "amount": "2050.00",
  "currency": "USD",
  "ref_id": "rc_7c2a91e4",
  "payment_reference": "pay_…",
  "client": {
    "name": "Jane Doe",
    "email": "guest@example.com",
    "phone": "+14155550101",
    "billing_address": {"line1": "1 Market St", "line2": null, "city": "San Francisco",
                        "state": "CA", "postal_code": "94105", "country": "US"}
  }
}
```

**`client` is absent, not `null`, for a practitioner who hasn't accepted.** Its presence is the signal that they have. Inside it, a field your app may not see is `null`. Treat everything in it as personal data ([§1.1](#partner-terms)), including in the raw bodies you store.

<a id="yours-or-others"></a>
#### Tell your records from others'

An event for a record you didn't create arrives at the same endpoint as your own, and it carries **the other app's** references: its `external_invoice_ref`, `external_client_ref` and `client_reference_id`. Those can equal values you use. If your receiver matches events on your own reference alone, another app's `invoice.paid` could mark one of *your* invoices paid.

The sign is a `null` id:

| Event | Yours | Another app's | Key another app's record on |
|---|---|---|---|
| `invoice.*` | `invoice_public_id` set | `invoice_public_id: null`, and `invoice_id` (UUID) present | `invoice_id` |
| `checkout_session.*` | `public_id` set | `public_id: null` and `invoice_public_id: null` | `id` |

```
"invoice": {
  "partner_public_id": "prt_9f1c3a7b8d2e4f60a1b2c3d4e5f60718",
  "invoice_public_id": null,
  "invoice_id": "00000000-0000-4000-8000-0000000000a1",
  "status": "paid",
  "external_invoice_ref": "their-invoice-ref-0001",
  "external_client_ref": "their-client-ref-0001",
  "amount": "2050.00",
  "currency": "USD",
  "ref_id": "rc_7c2a91e4",
  "payment_reference": "pay_…",
  "client": {"name": "Jane Doe", "email": "guest@example.com", "phone": null, "billing_address": null}
}
```

Store these events like any other ([§7.5](#delivery)): your events table is your history, even if your product doesn't use other apps' records yet.

<a id="signature"></a>
### 7.4 Verifying the signature (required)

Every delivery includes:

```
X-Onfire-Webhook-Signature: t=<unix_timestamp>,v1=<hex_hmac_sha256>
```

The signed payload is `"{t}." + <raw_request_body>`, HMAC-SHA256 with your endpoint's signing secret. **Verify over the raw body** (before any JSON re-serialization), use a constant-time compare, and reject stale timestamps.

Reject a delivery whose `t` is more than 300 seconds from your clock, earlier or later, and keep your server's clock synced (NTP). Every attempt, retries included, is signed when it's sent, so a legitimate retry is never stale.

```
const crypto = require("crypto");

function verifyOnfireWebhook(rawBody, header, secret, toleranceSec = 300) {
  if (typeof header !== "string") return false; // no signature header
  const parts = Object.fromEntries(header.split(",").map((p) => p.split("=")));
  const t = Number(parts.t);
  if (!t || Math.abs(Date.now() / 1000 - t) > toleranceSec) return false; // replay guard
  const expected = crypto
    .createHmac("sha256", secret)
    .update(`${t}.`)
    .update(rawBody) // Buffer/string of the exact bytes received
    .digest("hex");
  const a = Buffer.from(expected);
  const b = Buffer.from(parts.v1 || "");
  return a.length === b.length && crypto.timingSafeEqual(a, b);
}

// Express: capture the raw body for this route
app.post("/api/webhooks/onfire", express.raw({ type: "application/json" }), (req, res) => {
  if (!verifyOnfireWebhook(req.body, req.get("X-Onfire-Webhook-Signature"), process.env.ONFIRE_WEBHOOK_SIGNING_SECRET)) {
    return res.status(401).end();
  }
  const event = JSON.parse(req.body.toString("utf8"));
  // ... handle event.type
  // route by event.data.invoice.partner_public_id
  //   or event.data.checkout_session.partner_public_id,
  // then check whether the record is yours (§7.3)
  res.status(200).end(); // ack fast
});
```

**A separate credential from OAuth.** Outbound webhooks do **not** use the OAuth access token — they are HMAC-SHA256 signed with a **per-endpoint signing secret**. That secret **does not expire** and has **no refresh flow**. To rotate it, email [partner@onfirehealth.com](mailto:partner@onfirehealth.com) ([§7.1](#webhooks)), then reconfigure your receiver with the new secret. Accept both secrets during the switch — a delivery is valid if either verifies — then drop the old one.

<a id="delivery"></a>
### 7.5 Delivery semantics

- **Acknowledge with `2xx`** within ~10s. Any non-2xx (or a timeout) is a failed attempt.
- **No redirects.** Onfire does **not** follow `3xx` — a redirect counts as failure. Your receiver must serve the POST directly, with **no** auth wall, bot-gate, or interstitial in front of it.
- **Retries.** Up to 7 attempts. The waits between them are `1m, 5m, 30m, 2h, 6h, 24h` (±10% jitter), so the last attempt comes about 32½ hours after the first. Then the event is dead-lettered.
- **Persist before you acknowledge.** There is no endpoint to fetch past events, so your own events table is your event history. Commit each event before returning `2xx`; if the commit fails, return `5xx` so Onfire retries.
- **Idempotency & ordering.** Dedupe on the envelope `id` (events may be redelivered). Don't assume strict ordering; reconcile invoices on `status` + `external_invoice_ref` (or `invoice_id` for another app's), and Checkout Sessions on `status` / `payment_status` + `public_id` or `client_reference_id` (or `id` for another app's).
- **Revoking stops delivery.** When a practitioner who has accepted the Partner Terms disconnects your app, you stop receiving their events at once, and queued deliveries that carry a `client` block are cancelled. A delivery queued before they accepted has no `client` and can still arrive.

<a id="flow"></a>
## 8. End-to-end flow

```
Invoice
1. (once per practitioner) OAuth consent → store access + refresh tokens
2. GET /api/partner/v1/me → store partner_public_id
3. GET /api/partner/v1/rate-cards → show offerings (ref_id, price)
4. POST /api/partner/v1/invoices → 201 + pay_url; guest pays on Onfire
5. Receive invoice.open, then invoice.paid at your webhook endpoint
6. Verify signature → route by partner_public_id → yours or another app's? (§7.3)
   → reconcile by external_invoice_ref (yours) or invoice_id (another app's)

Checkout Session
1–3. Same connection, practitioner, and rate card
4. POST /api/partner/v1/checkout-sessions → 201 + payer_url; send the payer there
5. Payer may return to success_url with ?checkout_session_id=cs_… (a button, not an automatic redirect)
6. Record payment from checkout_session.payment_paid or checkout_session.payment_processing
7. GET /api/partner/v1/checkout-sessions/{id} to confirm; record when status is complete

Every invoice of the practitioner (once they accept the Partner Terms)
1. GET /api/partner/v1/invoices?scope=all → every invoice, is_own on each
2. 403 → they haven't accepted; use your own invoices (default scope)
```

<a id="errors"></a>
## 9. Errors

| Status | Meaning |
|---|---|
| `400` | A bad rate-card list parameter: `type_filter` or `sort_by` ([§6.1](#apis)). |
| `401` | Missing, invalid or expired access token. Refresh only an expired one; any other `401` is fixed in the request or the environment — see the OAuth semantics below. |
| `403` | Insufficient scope, an endpoint Platforms can't call, the practice's plan or account (`requires_standard`, `partner_unavailable`), or `?scope=all` for a practitioner who has disconnected your app. **Don't retry** — see below. |
| `404` | Rate card `ref_id` not found (or not active) for this practitioner, an invoice or Checkout Session id that is unknown or cross-tenant, or a malformed Checkout Session id. |
| `409` | Conflict. For a Checkout Session, the same `client_reference_id` was sent with a different body. For any write, the first request with the same `Idempotency-Key` is still running, or never finished ([§9.2](#idempotency-key)). |
| `422` | Validation error (missing/invalid fields), including an invoice id that isn't a UUID, or a partly filled billing address ([§6.2](#create-invoice)). |
| `429` | Rate limited ([§10](#rate-limits)). |

Under `/api/partner/v1/`, every error body is `{"error": {"type", "code", "message", "param", "request_id"}}`. **Branch on `error.code`**; `message` is for people. `request_id` is also in every response's `Request-Id` header: quote it to Onfire support. The original paths keep their old body, `{"detail": "<message>"}` (or `{"error": "<message>"}` for a `429`), with the same messages. The partner docs' [error reference](https://onfirehealth.com/developers/errors) lists every code, by endpoint.

The client's identity check is not an API error. The partner API never refuses a request for it: the hosted page refuses paying over time until the client has passed it, and you see only the payment the client then makes ([The client's identity check](#identity-check)).

### 9.1 OAuth error semantics

Because Onfire only validates the token, auth failures map to a small set of precise codes. Each has a specific correct response:

| HTTP | `code` (`message`) | What it means | What to do |
|---|---|---|---|
| `401` | `expired_token` (`OAuth access token expired`) | The access token's `exp` has passed, even if its signing key is no longer published. | **Refresh** the access token and retry the request once. |
| `401` | `not_a_token` / `missing_token` | No usable credential — missing or garbled token, or a non–Connected-App token. | **Fix the header.** Send `Authorization: Bearer <access_token>`: the access token, not the refresh token or the code. Don't refresh or re-consent. |
| `401` | `malformed_token` | The header holds something other than the practitioner's access token, or a truncated one. | **Fix the header.** Don't refresh or re-consent. |
| `401` | `token_refused` | Most often, a token from the other environment. It is also the answer when Onfire has disabled your app or suspended the connection. | **Check** that the Token URL and the API base are for the same environment ([§2](#environments)). Don't refresh or re-consent; if they match, contact [partner@onfirehealth.com](mailto:partner@onfirehealth.com). |
| `403` | `insufficient_scope` (`param` names the scope) | The token is valid but lacks the route's scope (or `payment-connection`). See [Scopes](https://onfirehealth.com/developers/authentication#scopes). | **Do not retry.** Fix the grant — the practitioner must consent with the right scope. |
| `403` | `connected_app_forbidden` | The endpoint isn't available to Platforms. | **Do not retry** or re-consent. |
| `403` | `requires_standard` | The practice is on the Free plan, and your app isn't a registered Platform. Registered Platforms are never refused this way. | **Do not retry** or re-consent. The token is fine; the practitioner upgrades to Standard. |
| `403` | `partner_unavailable` | On invoice or Checkout Session create: the practice can't take payments (not approved, or archived). | **Do not retry.** The practitioner contacts Onfire. |
| `403` | `unresolved_partner` | The token's organization isn't linked to an Onfire practice. | **Do not retry.** Contact [partner@onfirehealth.com](mailto:partner@onfirehealth.com). |
| `403` | `connection_revoked` | `?scope=all` with a token issued before the practitioner disconnected your app. | **Do not retry.** The practitioner must connect your app again, which issues a new token. |

**Rule of thumb:** `401` `expired_token` ⇒ refresh and retry once; any other `401` ⇒ fix the header or the environment, without refreshing or re-consenting; `403` ⇒ scope/consent problem (fix the grant, don't retry). If the refresh fails, or the retry gets a second `expired_token`, the connection needs the practitioner to consent again; if the retry gets `token_refused`, follow its row instead. Never loop. All `401` responses include a `WWW-Authenticate: Bearer` header.

<a id="idempotency-key"></a>
### 9.2 Retrying a write safely: `Idempotency-Key`

If your connection drops after a write, you can't tell whether it happened. Send an `Idempotency-Key` header with the write, and you can send the same request again without doing it twice:

```http
POST /api/partner/v1/invoices/{invoice_id}/mark-paid
Authorization: Bearer <access_token>
Idempotency-Key: 5b0f5f0e-6c0e-4a52-9a55-0f7a4a5d2c11
Content-Type: application/json
```

It's optional, and works on every `POST` and `PATCH` under `/api/partner/v1/`. The original paths ignore it.

- **Use a new, unique value for each write,** such as a UUID, and save it before you send the request. Up to 255 printable ASCII characters. Don't put personal data in it.
- **The same key and the same request** return the first answer, status and body, with the header `Idempotent-Replayed: true`. It's the answer as it was then: read the invoice for its current state.
- **The same key and a different request** (method, path or body) is `422` `idempotency_key_reused`.
- **While the first request is still running,** a repeat is `409` `idempotency_key_in_use`. Wait a few seconds and send it again.
- **If the first request never finished** (it started more than five minutes ago and has no answer), a repeat is `409` `idempotency_key_unresolved` until the key expires. It may or may not have taken effect, and Onfire won't run it again under that key. Read the invoice or Checkout Session. If the write didn't happen, send it with a new key.
- **Keys last 24 hours,** and belong to your app and that practitioner.

**Errors are kept too,** including a `500`. To try again after fixing the cause, use a new key. After a `500`, first read the invoice or Checkout Session to see whether the write happened. These aren't kept, so the same key works once you've dealt with them: `401`, `403`, `429`, and `422` `invalid_parameter`.

`external_invoice_ref` ([§6.2](#create-invoice)) and `client_reference_id` ([§6.4](#checkout-sessions)) still prevent duplicate creates, with or without a key, and they don't expire. Keep sending them.

<a id="rate-limits"></a>
## 10. Rate limits

Under `/api/partner/v1/`, each practitioner's connection has its own budget: **120 requests a minute on each endpoint**, counted once your token is accepted. Practitioners you call for from one IP address don't share it. Separately, **100 failed authentications (`401`) a minute from one IP address** are allowed, so refresh an expired token rather than retrying with it. Successful calls never count against that. One IP address may make **600 requests a minute in all** across `/api/partner/v1/`, a ceiling well above any one practitioner's budget.

On `429`, wait for the `Retry-After` seconds, then retry. The body is `rate_limit_error` with code `rate_limited`, and its `message` names the budget. Learn about payments from webhooks ([§7](#webhooks)) rather than by polling, and reconcile in pages with the list endpoints ([§6.3](#reading-invoices)).

The original paths still have a per-IP limit of 100 requests a minute on each endpoint, shared by every practitioner you call for from that address, with the body `{ "error": "Rate limit exceeded: …" }` and no `Retry-After`. See [Rate limits](https://onfirehealth.com/developers/rate-limits). If you expect high burst volume, contact Onfire.

<a id="versioning"></a>
## 11. Versioning

The webhook envelope carries `api_version` (currently `2026-06-01`). Additive fields may be introduced without a version bump — **ignore unknown fields** and don't assume field order. Breaking changes ship under a new `api_version`. The Partner Terms changes (the `client` block, `?scope=all`, `is_own`, and events for other apps' records) are additive, under `2026-06-01`.

<a id="support"></a>
## 12. Support

Reach out to your Onfire contact, or [partner@onfirehealth.com](mailto:partner@onfirehealth.com), for credentials, sandbox access, or to update your redirect URI or webhook URL. If you build with an AI coding agent, ask your Onfire contact for the Onfire partner integration skill (version 0.3.0 or later).

[← Back to Developers](https://onfirehealth.com/developers)
