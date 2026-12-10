# Not available

These don't exist in the partner API today. When asked for one, say so in a sentence, cite this
file, and offer the workaround. Don't search for an undocumented route, and don't write a call
that you expect to fail and then "handle" the error.

| Asked for | What to say | Workaround |
|---|---|---|
| **Invoice line items** | Onfire expresses an invoice's line items as its rate cards. Today an invoice carries exactly one, so there is no separate line-item endpoint. | The invoice's `rate_card_ref`, `rate_card_name` and `amount` are the whole charge. Model your side so an invoice can later hold more than one rate card. |
| **Event history** ("give me the events I missed") | There is no endpoint that lists past webhook events, and Onfire can't replay them on demand through the API. | Persist every event you receive (SKILL.md, "Persist every event"). For a gap, reconcile current state with `GET /api/v1/core/partner/invoices/` or retrieve the Checkout Session. |
| **Look up an invoice by `invoice_public_id`** | No read endpoint accepts it. | Store `invoice_id` (UUID) from the create response. Or look up by your own key: `GET /api/v1/core/partner/invoices/?external_invoice_ref=…`. Webhooks carry `external_invoice_ref`. |
| **Invoices your app didn't create, before the practitioner accepts the Partner Terms** | Available now. Before 2026-11-22, `?scope=all` was a 403 for a practitioner who hadn't accepted the Partner Terms, unless Onfire approved your app for it. Since then the Terms bind every practitioner (SKILL.md, "The Partner Terms"). | Use `?scope=all` on the invoice reads. If it is refused with 403, act on the `detail`: `The practitioner revoked this Connected App; they must connect it again` means the practitioner reconnects (SKILL.md, "Calling the API: token handling"); accepting Terms won't fix it. Only a refusal about the read-all scope or its approval means new Terms may not yet bind that practitioner: tell the user, who can ask the practitioner to accept them in the Onfire partner portal, and meanwhile list what your app created with `GET /api/v1/core/partner/invoices/`. |
| **Phone, billing address, `member_id` or pay link on a record you didn't create** | Only the app that created the record gets them. Another app gets the guest's name and email. | Ask the practitioner, or the app that created it. Identify the record by `invoice_id` (invoices) or `id` (Checkout Sessions). |
| **List Checkout Sessions** | There is no list endpoint (Guide §6.4). | Keep your own `client_reference_id` → `public_id` map from the create response. |
| **Register or change the webhook endpoint through the API** | Platform endpoints are set up by Onfire (Guide §7.1). | Email `partner@onfirehealth.com`. |
| **Void or refund an invoice** | Not available to Platforms. | It happens on Onfire's side (a void is done by the practitioner in the Onfire partner portal). You'll receive `invoice.voided` or `invoice.refunded`. |
| **Payments or orders** | Not available to Platforms. Their four write routes return 403 `Connected App tokens cannot call this endpoint`. | Create invoices and Checkout Sessions; payment status arrives as `invoice.*` and `checkout_session.*` webhooks. |
| **Set or override a price** | Prices come only from the practitioner's rate card (Guide §6.2, §6.4). | The practitioner changes the rate card. |
| **Guest or patient details beyond what a creating app supplied** | Onfire returns the guest details given when the record was created (name, email, and for the creating app phone and address). It has no patient record, history or clinical data to share. | The Platform is the source of the guest data it sent on create. Correlate with `external_client_ref`. |
| **Anything else** not in the endpoint table in SKILL.md | It isn't in the contract. | Ask Onfire at `partner@onfirehealth.com`. Don't improvise. |
