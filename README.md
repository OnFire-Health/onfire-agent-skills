# Onfire agent skills

Agent skills for building on [Onfire Health](https://onfirehealth.com). A skill is a folder of
instructions and reference files that a coding agent (Claude Code, Codex, GitHub Copilot and
others that read the [Agent Skills](https://agentskills.io) format) loads when the task calls
for it.

| Skill | For | What it does |
|---|---|---|
| [`onfire-partner-integration`](skills/onfire-partner-integration/SKILL.md) | Developers at a Platform integrating with Onfire's partner API | Connects practitioners over OAuth, reads rate cards, creates and reads invoices and Checkout Sessions, and receives and verifies Onfire webhooks. Ships the Platform Integration Guide, signed webhook fixtures and signature test vectors |

## Install

Copy the skill's folder, `skills/<skill>/`, from the latest
[release](https://github.com/OnFire-Health/onfire-agent-skills/releases) into your agent's skills
directory. Each release also has the folder as a zip, with its SHA-256, for agents that take an
upload.

- **Claude Code:** `.claude/skills/onfire-partner-integration/` in your project, or
  `~/.claude/skills/` for every project.
- **Codex:** `.agents/skills/onfire-partner-integration/`.

Then start a new session. [`SETUP.md`](SETUP.md) covers the credentials and configuration the
skill needs before it can make a working connection.

## The API contract

The skill follows the
[Onfire Platform Integration Guide](https://onfirehealth.com/developers/platform-connection),
bundled as `skills/onfire-partner-integration/reference/platform-integration-guide.md`. The
API reference is at [onfirehealth.com/developers](https://onfirehealth.com/developers).

The webhook fixtures, signature vectors and the bundled Guide are generated from Onfire's
server and arrive here by pull request. Don't edit them by hand: the fixtures are signed bytes.

## Questions, problems and security

- **A problem with the skill, or a question about it:** open an
  [issue](https://github.com/OnFire-Health/onfire-agent-skills/issues). See
  [`CONTRIBUTING.md`](CONTRIBUTING.md).
- **Your integration, credentials or account:** partners@onfirehealth.com.
- **A security issue:** see [`SECURITY.md`](SECURITY.md). Please don't open a public issue.

## Releases

Each skill is released by a git tag, `<skill>-v<version>`, with a zip, its SHA-256 and the
release notes. [`RELEASING.md`](RELEASING.md) has the steps.

## Licence

[Apache-2.0](LICENSE). Copyright 2026 Onfire Health.
