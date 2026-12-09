# Security

## Reporting a vulnerability

Email **partner@onfirehealth.com** with "Security" in the subject. Please don't open a public
issue. Include what you found, how to reproduce it, and how to reach you. We'll acknowledge your
report and keep you updated while we look into it.

This covers the skills in this repository, and anything in them that would lead an integration
to handle Onfire data, credentials or webhooks insecurely. For Onfire's service itself, use the
same address.

## The test signing secret is public on purpose

`whsec_onfire_TEST_fixtures_only_never_a_real_endpoint_secret` (and its `_rotated` variant) in
`fixtures/manifest.json` and `vectors/signature.json` signs the test fixtures and vectors only.
It has never been a real endpoint's secret and grants no access to anything. Please don't report
it.

## Your own secrets

Never commit your Onfire `client_secret`, access tokens or webhook signing secret, and never
paste them into an issue or an agent prompt you share. If one is exposed, write to
partner@onfirehealth.com to have it replaced.
