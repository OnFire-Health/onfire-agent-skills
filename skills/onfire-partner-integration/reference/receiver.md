# Webhook receiver

Guide §7 is the contract. This file is how to build to it and how to prove you did.

## Verification, exactly

Header: `X-Onfire-Webhook-Signature: t=<unix seconds>,v1=<lowercase hex>`.

```
verify(raw_body_bytes, header, secret, now, tolerance = 300):
    parts = {}
    for piece in header.split(","):          # no whitespace is allowed around commas
        key, sep, value = piece.partition("=")
        if sep == "": return MALFORMED
        parts[key] = value
    if "t" not in parts or "v1" not in parts: return MALFORMED
    if parts["t"] is not all digits:         return MALFORMED
    t = integer(parts["t"])
    if abs(now - t) > tolerance:             return STALE      # past or future
    expected = hex(hmac_sha256(key = secret, message = ascii(str(t) + ".") + raw_body_bytes))
    if not constant_time_equal(expected, parts["v1"]): return MISMATCH
    return OK
```

- **Raw bytes.** Configure the framework to hand you the unparsed body for this route. Parsing
  and re-serializing changes bytes (key order, spacing, escaped non-ASCII) and fails verification.
- **Ignore unknown schemes.** A header may carry other `key=value` pairs in future. Use `v1`.
- **Constant-time compare** of the hex strings, after checking equal length.
- **Order of checks** matches `vectors/signature.json`: header shape, then timestamp, then HMAC.
- **Stale means more than 300 seconds from your clock, earlier or later** (Guide §7.4). Keep the
  server's clock synced (NTP). Onfire signs every attempt when it sends it, retries included, so
  a legitimate retry is never stale. Don't widen the tolerance to let retries through: a STALE
  result means a replayed delivery or a wrong clock.
- **Two secrets during rotation** (Guide §7.4): try each; OK if either verifies.

## Persist, dedupe, acknowledge

The events table is the queue. A row is committed before the 200 goes out, and stays
unprocessed until a worker has finished with it, so a crash at any point loses nothing.

```
on POST /your/onfire/webhook:
    body = raw request body
    if verify(body, header, secret, now()) != OK: respond 400; stop
    event = parse_json(body)
    insert into onfire_events (event_id = event.id, type, partner_public_id, received_at, body,
                               processed_at = null)
        on conflict (event_id) do nothing
    commit                               # durable before acknowledging
    respond 200                          # within 10 seconds, no redirects
    wake the worker                      # optional; a hint, not the only path to processing

worker, on a schedule and when woken:
    for each row in onfire_events where processed_at is null, oldest first:
        in one transaction: apply the event (idempotently), set processed_at = now()
```

- **Never acknowledge an event you haven't committed.** If the insert or commit fails, respond
  5xx so Onfire retries.
- **A duplicate is not "done".** The insert does nothing on a duplicate, but the row may still be
  unprocessed (the first attempt was stored and then the process died). Acknowledge it; the
  worker's sweep of unprocessed rows picks it up. Don't rely only on an in-memory queue or a
  wake-up sent after the response: those are lost on a crash, and Onfire won't redeliver an
  event it saw acknowledged.
- **Processing is idempotent.** Applying an event twice must leave the same state as applying it
  once; mark it processed in the same transaction as its effects.
- Store the **raw body** as well as the parsed fields: it's your audit trail and your history.
- The unique key is the envelope **`id`**. The same event can arrive more than once, minutes or
  hours apart.
- Unknown `type`: store and acknowledge, don't act (Guide §7.2). Mark it processed.
- `webhook.ping` carries no invoice. Acknowledge it.

## Processing

- Route by the `partner_public_id` in `data.invoice`, `data.checkout_session`,
  `data.subscription` or `data.installment`.
- **Then decide whose record it is.** Once a practitioner accepts the Partner Terms, events for
  records other apps created arrive here too (SKILL.md, "The Partner Terms"). A null
  `invoice_public_id` on an invoice event, a null `public_id` on a Checkout Session event, or a
  null `checkout_session_public_id` on a subscription or installment event means it isn't yours. Key it on `invoice_id` or `id`, never on its `external_invoice_ref` or
  `client_reference_id`: those are the other app's keys and can equal one of yours. Store it
  even if your product doesn't use it yet, so the history is complete.
- **A `client` block is personal data.** Store it as such, or drop the fields the product
  doesn't need. The raw body you keep holds it too, so protect the events table accordingly.
- Events can arrive out of order. Apply a status only if it is a legal move from what you hold.
  The invoice moves are:

  | From | To |
  |---|---|
  | `open` | `processing`, `paid`, `void`, `uncollectible` |
  | `processing` | `paid`, `returned`, `void` |
  | `paid` | `refunded`, `returned` |
  | `uncollectible` | `open` (`invoice.reopened`), `paid` (marked paid outside Onfire) |
  | `void`, `refunded`, `returned` | nothing (terminal) |

  The event for status `void` is `invoice.voided`. `invoice.past_due` and
  `invoice.due_date_changed` change no status: the invoice is still `open`. An older event arriving late must not move an
  invoice backwards. If unsure, fetch current state with the read endpoint.
- Reconcile your own invoices on `external_invoice_ref`, and your own Checkout Sessions on
  `public_id` or `client_reference_id` (Guide §7.5). Reconcile others' on `invoice_id` or `id`.
- `invoice.paid` with `paid_out_of_band: true` means the practice was paid by cash, check or
  another way outside Onfire. There is no `payment_reference` and no payout from Onfire, so don't
  reconcile it against one.
- Money is a decimal string (`"2050.00"`). Parse it as a decimal, never a float.
- **Orders** (SKILL.md, "Orders: several items, paid in full or over time"). Store `items`,
  `fees` and, once the session completes, `payment_option`, `amount_due_today`,
  `total_over_time` and `schedule` from `checkout_session.*` events. On an order paid over
  time `amount` is the price in full, not what the payer will pay. Never fulfil an item, or an
  invoice line, with `removed_by_client: true`. An `invoice.*` event's `line_items` follow the
  same rule; its `amount` on an order paid over time is the total over time, and `invoice.paid`
  then reports only today's payment.
- **Installments.** Book each installment's money from `installment.paid` (`installment_number`,
  `amount`). On an order paid over time it is sent only for the `schedule` entries; the first
  installment is in today's payment, reported by `checkout_session.*` events. If today's
  payment fails, that arrives as `invoice.returned`, then `installment.cancelled` with `failure`
  set and no `installment_number`. An `installment.failed` with `failure.retries_exhausted: true` is the last attempt
  Onfire makes on its own; the plan can still continue. `installment.cancelled` ends the plan,
  whoever cancelled it (`cancelled_via`), including a practice voiding the plan from the Onfire
  partner portal: stop expecting further installments.

## Proving it: the vectors

`vectors/signature.json` has `tolerance_seconds` and a list of `cases`. Each case gives
`secret`, `header`, `body_base64` and `now`, and an `expected` result with `valid` and `reason`
(`ok`, `malformed_header`, `timestamp_outside_tolerance`, `signature_mismatch`).

Write a test in the developer's own test framework that, for every case, base64-decodes the
body, calls their verifier with the case's `now` (inject the clock; don't use wall time), and
asserts the result. If their verifier returns only true/false, assert `valid`. Then run the
`dedupe` block: deliver each entry in `deliveries` to the handler and assert exactly
`expected_processed_event_ids` were processed.

## Exercising the handler: the fixtures

`fixtures/<event type>.json` are real signed request bodies, one for every event type Onfire
sends, as the app that created the record receives them today: with the sharing gate open,
as it is for every practitioner since 2026-11-22, so invoice, Checkout Session, subscription
and installment events carry `client`. Each has its own `timestamp`. For every `invoice.*`,
`checkout_session.*`, `subscription.*` and `installment.*` event there are two more copies: `fixtures/other-app/` as another connected app receives it,
and `fixtures/gate-closed/` as the creating app received it while the gate was closed (no
`client`). The manifest's `sharing_gate` (`open` or `closed`) and `recipient`
(`creating_app` or `other_app`) say which is which. Test all three: an other-app event must
not change any record of yours, and a gate-closed one must still be processed.
`fixtures/manifest.json` gives each one's `header`, `timestamp` and `sha256`, the shared test
`secret`, and the body again as `body_base64`. Use `body_base64` if your tools might add a
trailing newline to a file. With the clock set to `timestamp` and the test secret configured,
POST each body to the handler with its header and assert the stored row and the resulting state
change.

The Checkout Session fixtures are a single item at quantity 1, so `payment_option`,
`amount_due_today` and `total_over_time` are null, `schedule` is empty and no line is
`removable`; the invoice fixtures have no `line_items`. To test an order paid over time or a
removed line, build the body from the worked example in Guide §6.4 and sign it in the test
yourself (`"{t}."` + body, HMAC-SHA256 with the test secret), alongside the fixtures, not in
place of them.

The test secret is published and only signs these files and your own test bodies. Never
configure it outside tests.
