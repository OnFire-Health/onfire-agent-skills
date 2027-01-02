# Setting up the Onfire partner-integration skill

`onfire-partner-integration` is an agent skill that helps your coding agent (Claude Code, Codex
or similar) build your Platform's Onfire integration: connecting practitioners over OAuth, reading
rate cards, creating invoices and Checkout Sessions, and receiving webhooks. It lives in
[OnFire-Health/onfire-agent-skills](https://github.com/OnFire-Health/onfire-agent-skills), under
`skills/onfire-partner-integration/`.

The skill knows the API. It can't create your credentials, register your redirect URL or approve a
connection; those steps are yours and Onfire's. Do steps 1–3 before asking the agent for a
working connection.

The full API contract is the
[Onfire Platform Integration Guide](https://onfirehealth.com/developers/platform-connection)
(also bundled with the skill). This file only covers what you need to get the skill working.

## 1. Your credentials, and your login redirect URL

Onfire's welcome email gives you a **production** Connected App (Guide §3): a `client_id`, and a
one-time link to the `client_secret`. Open the link once, when you're ready to store the secret,
and put it straight into your secret store. If the link has expired or was opened by someone
else, ask Onfire for a new secret.

**Reply with your login redirect URL (required).** This is the **HTTPS** URL on your application
that receives the practitioner's return after consent, e.g.
`https://app.yourcompany.com/oauth/onfire/callback`. Onfire registers it against your client.
OAuth delivers the authorization code **only** to a registered URL, so no connection can be
completed, or tested, until this is in place. It must:

- use HTTPS and be publicly reachable (not `localhost`);
- match exactly, character for character, trailing slash included, with no wildcards;
- be a route your code handles: it receives `code` and `state` and completes the token exchange.

To test from a laptop, use a tunnel with a **fixed** hostname and register that hostname; a
tunnel whose URL changes each run won't match the registration. If the URL changes, ask Onfire to
update it (Guide §12).

**Staging, if you want it.** You can ask Onfire for a staging Connected App to build and test
against first. It comes with its own credentials, its own registered redirect URL (send one for
staging too) and a test practitioner login. Staging **does not contain your production data**:
you create sample data there yourself, for example rate cards, by signing in to the staging
partner portal as the test practitioner. On production, every invoice you create sends a real
payment link to a real email address.

Your webhook receiver URL comes later (step 5).

## 2. Store the configuration where your code reads it

Keep these in your normal configuration and secret store (environment variables, a git-ignored
`.env`, or your secrets manager), one set per environment:

| Setting | Production | Staging |
|---|---|---|
| API base | `https://api.onfirehealth.com` | `https://api-stage.onfirehealth.com` |
| Authorize URL | `https://partner.onfirehealth.com/oauth/authorize` | `https://staging-partner.onfirehealth.com/oauth/authorize` |
| Token URL | `https://login-partner.onfirehealth.com/v1/public/project-live-4f6f7856-c03b-4ea7-b0bd-2a479a0b01f4/oauth2/token` | `https://login-staging-partner.onfirehealth.com/v1/public/project-test-51833b68-1bab-4bf9-b670-544c5785af15/oauth2/token` |
| Client ID | From Onfire | From Onfire |
| Client secret | From Onfire (**secret**) | From Onfire (**secret**) |
| Redirect URI | The redirect URL you registered, exactly | The same, for staging |
| Webhook signing secret | `whsec_…` from Onfire, once your receiver is registered (**secret**) | The same, for staging |

Values are from the Guide, §2. Credentials, redirect URLs and secrets are per environment and
don't mix: a staging client against a production Token URL fails with `invalid_client`.

**Don't paste secrets into the agent's chat.** Tell the agent which variable names hold them.
The skill reads secrets from configuration and won't ask for them. If a secret ends up in a
chat, ask Onfire to rotate it.

## 3. Install the skill

The skill is one folder, `onfire-partner-integration/`, with `SKILL.md` at its top. Copy it
intact from the repository's latest release, not from `main`, which can hold changes not yet
released. For Claude Code, from your project's root (the same commands install and update; each
step runs only if the one before it worked):

```
dir=$(mktemp -d) &&
git clone --quiet https://github.com/OnFire-Health/onfire-agent-skills.git "$dir" &&
tag=$(git -C "$dir" tag --list 'onfire-partner-integration-v*' --sort=-v:refname | head -n 1) &&
[ -n "$tag" ] &&
git -C "$dir" checkout --quiet "$tag" &&
rm -rf .claude/skills/onfire-partner-integration &&
mkdir -p .claude/skills &&
cp -R "$dir/skills/onfire-partner-integration" .claude/skills/ &&
echo "Installed $tag"
```

Each [release](https://github.com/OnFire-Health/onfire-agent-skills/releases) also has the folder
as a zip, `onfire-partner-integration-<version>.zip`, with its SHA-256 beside it, for agents that
take an upload.

- **Claude Code:** put the folder in your repository at `.claude/skills/onfire-partner-integration/`
  (shared with your team through git) or in `~/.claude/skills/` (just you). Start a new session;
  `/onfire-partner-integration` should appear, and the agent loads it on its own for Onfire work.
- **Codex:** put the folder at `.agents/skills/onfire-partner-integration/` in your repository.
- **Other agents:** put the folder wherever your agent loads skills from (see its
  documentation). If your agent doesn't support skills, tell it at the start of a session:
  "Read `onfire-partner-integration/SKILL.md` and follow it for all Onfire work."

The Guide is bundled as Markdown (`reference/platform-integration-guide.md`), so the agent can
read it without web access.

**Updating.** The skill's version is `metadata.version` in `SKILL.md`. Releases are listed at
https://github.com/OnFire-Health/onfire-agent-skills/releases, each with what changed. When your
agent starts Onfire work with network access, it checks for a newer version and tells you if there
is one. It never updates the skill without asking. To update,
**delete the old folder first**, then copy the new one in its place (files a release drops would
otherwise linger), and start a new session.

## 4. Build and test the connection

Ask your agent in plain terms, in your own codebase. For example:

> Using the Onfire skill, add a "Connect Onfire" flow for practitioners: the authorize redirect,
> our callback at /oauth/onfire/callback, the token exchange, and storing tokens per
> practitioner. Read config from the ONFIRE_* environment variables.

The agent writes the code in your stack. Then **you** complete one real connection, because
consent needs a person:

1. Deploy (or tunnel) so your registered redirect URL is live.
2. Start the connect flow and open the Onfire consent page in a browser signed in as a
   practitioner (on staging, the test practitioner). Approve.
3. Your callback exchanges the code for tokens. Confirm your app then calls
   `GET /api/partner/v1/me` and stores the practitioner's `partner_public_id`
   (`prt_…`).
4. Ask the agent to list that practitioner's rate cards. If they come back, the connection works.

Creating an invoice **emails a real payment link** to the guest address, on production and on
staging. Use an address you control.

## 5. Receive webhooks

Payment status reaches you by webhook (Guide §7). Ask the agent to build the receiver; the skill
requires it to pass the signature test vectors shipped with the skill before calling it done. Then:

1. Deploy the receiver at a public **HTTPS** URL. It must answer `POST` directly, with no login,
   redirect or bot check in front.
2. Send that URL to partners@onfirehealth.com. If you use Checkout Sessions, ask for
   `checkout_session.payment_processing` and `checkout_session.payment_paid` **by name**; by
   default you only get `invoice.*`. If your payers can pay an order over time, ask for the
   `installment.*` events by name too: each installment's money arrives only on
   `installment.paid`.
3. Store the `whsec_…` signing secret Onfire sends back, and ask Onfire for a test delivery
   (`webhook.ping`).

Webhooks registered in the partner portal's **Settings → Developer** page belong to the
practitioner, not to you. Once Onfire registers your endpoint, your Platform's events go only
there. Until it does, events for the invoices and Checkout Sessions you create go to the
practitioner's own portal webhook, if they have one, so register yours before creating anything
for a real practitioner.

## Good to know

- **Guest name and email on every invoice, under the Partner Terms.**
  The API returns the invoices your Platform created by default. With `?scope=all` it returns
  all the practitioner's invoices, with the guest's name and email on those made in the portal
  or by another Platform, and your webhook endpoint also receives their events. Onfire's
  Partner Terms allow this, and they have applied to every practitioner since 2026-11-22. The skill explains how to tell your records from others'. Rate
  cards are different: you always see all of the practitioner's active ones.
- **Your invoice and checkout keys are your own.** `external_invoice_ref` and
  `client_reference_id` are unique per practitioner within your Platform. Reusing an
  `external_invoice_ref` returns the original invoice. Reusing a `client_reference_id` returns
  the original Checkout Session only when the request body is identical; otherwise you get a
  409. Resend the same body when you retry. Another Platform connected
  to the same practitioner can use the same values without colliding.
- **There's no event history endpoint.** Store every webhook you receive; your table is the
  history.
- The skill's `reference/not-available.md` lists other things the API doesn't do yet, and
  what to do instead.

## Troubleshooting

Codes are the `error.code` in the response body. An integration that calls the older `/api/v1/…`
paths gets the same errors as text in `detail`; `reference/original-paths.md` matches them up.

| Symptom | Likely cause |
|---|---|
| Consent completes but your callback never receives a code | The redirect URL isn't registered, or doesn't match exactly (scheme, host, path). Check with Onfire. |
| `invalid_client` from the Token URL | Wrong `client_id`/`client_secret`, or credentials for a different environment than the Token URL. |
| 404 when exchanging the code | You called the API base instead of the Token URL. |
| 401 `token_refused` on a documented endpoint | Usually a token from another environment. Check that the Token URL and the API base are for the same environment (both staging or both production). If they match, Onfire may have suspended the integration; it emails your contact when it does. Write to partners@onfirehealth.com. |
| 403 `connection_revoked` on `?scope=all` | The practitioner revoked your app, whether or not they've accepted the Partner Terms. They must connect it again; then use a token from that new consent. |
| 403 on `?scope=all` with a `read_all_…` code | Before 2026-11-22, this meant the practitioner hadn't accepted the Partner Terms. They now apply to everyone, so it shouldn't happen. Read your own invoices, and write to partners@onfirehealth.com. |
| 429 `rate_limited` | Over a rate limit: 120 requests a minute per practitioner on each endpoint, or, from one IP address, 100 failed authentications or 600 requests in all a minute. Wait for `Retry-After`, spread calls out, and use webhooks rather than polling. |
| `invalid_grant` on exchange | The code was already used, expired, or the `redirect_uri` sent doesn't match the registered one. |
| 403 `insufficient_scope` | The token lacks the scope named in `param`. Reconnect with `scope=payment-connection offline_access`, or with the scope it names. A write scope needs an admin of the practice to consent. |
| No refresh token in the token response | `offline_access` was missing from the scope. |
| Invoice list is empty | Expected until your Platform creates invoices (see "Good to know"). |
| Webhook signature never verifies | Your framework parsed the JSON before you verified it. Verify the raw request bytes. |

## Adding an environment

Production and staging each have their own client, redirect URL and webhook signing secret. To
add staging later, or another redirect URL, email partners@onfirehealth.com. Keep the two
environments' configuration separate (step 2).

## Contact

partners@onfirehealth.com: credentials, staging access, redirect and webhook URLs, secret
rotation, test deliveries.
