# Releasing a skill

A release is a git tag, `<skill>-v<MAJOR.MINOR.PATCH>`; for example
`onfire-partner-integration-v0.4.2`. Pushing it runs `.github/workflows/release.yml`, which:

1. runs `scripts/check_skill.py` at the tagged commit;
2. runs `scripts/release.py`, which builds from the tagged commit:
   - `<skill>-<version>.zip`, deterministic, so the same tag always gives the same checksum;
   - its `.sha256`;
   - release notes, from the subjects of the commits that changed the skill or `SETUP.md` since
     its previous release tag;
   - `latest.json`, the newest published release of every skill (a tag whose run failed is
     left out until its release is published);
3. publishes the GitHub release with the zip, the checksum and `latest.json`.

Release runs go one at a time. Push one tag and wait for its release before pushing the next:
GitHub keeps only one run waiting, so a third tag pushed at once has its run cancelled.

`https://github.com/OnFire-Health/onfire-agent-skills/releases/latest/download/latest.json`
always serves the newest `latest.json`. That is what an update check reads (IF-2.3).

## When to release

**After every sync pull request that changes the skill, and after every hand edit to it.** A sync
pull request from onfire-core opens after a production promotion, so the change it carries is
already live. Until it is released, people who install the skill have guidance that is out of
date for the API they are calling.

**The sync pull request carries the release.** Before merging it, push these to its branch
(`sync/onfire-core-<build>`; the next sync builds on reviewers' commits rather than overwriting
them):
- any `SKILL.md` or `reference/` edits the change needs (a new event family must be named in
  `SKILL.md`);
- the version bump.

Then tag the merge commit straight away. `main` should always hold a version that is ready to
release. CI doesn't enforce the bump or the event-family rule yet. Until it does, check both by
hand.

## Choosing the version

Choose by what the change does to an integration that was correct before it, never by the size
of the diff. Don't bump by rule, such as a patch for every sync: a patch tells installers there
is nothing to check.

| Bump | When | Examples |
|---|---|---|
| **Patch** | Nothing an integration does needs to change, and there is nothing new to use | Wording, clarifications, link fixes; fixtures regenerated with no change to any payload's keys or meaning |
| **Minor** | Something new that an existing integration can safely ignore | A new event family; a new optional request field or header; a new response or payload field; a new error code; new coverage in `SKILL.md` |
| **Breaking** | An integration that was correct before now does the wrong thing unless it changes | A field removed, renamed or retyped; a route moved; an event that now means something else; an error that now means something else; **new events that report money already reported** (0.6.0: checkout invoices send `invoice.paid` for a sale `checkout_session.payment_paid` already reported) |

**While the version is `0.x`, a breaking release is a minor bump**, and its release notes must
begin with `Breaking:` (see below). **The skill moves to `1.0.0` when Onfire decides the partner
interfaces are stable.** From then on a breaking release is a major bump.

**Reading a sync pull request.** Until the pull request summarises its own changes, check by hand:
- **New fixture files** are new event types: at least a minor.
- **A change to every fixture** usually means a payload changed shape. Decode a few bodies from
  `fixtures/manifest.json`, compare their keys, and look for keys that were removed or retyped.
- **Changes to the Guide:** look for removed sections, changed status codes or error codes, and
  words like "now", "every", "instead" or "no longer".
- **Then ask:** would a receiver or client that was correct before this do something wrong
  after it? If so, the release is breaking.

## Release notes

The notes are the subjects of the commits that changed the skill since the previous tag, newest
first. Sync commits read "Generated files from onfire-core …", which tells an installer nothing.
So **the version-bump commit is the last commit to touch the skill before the tag**, and its
subject says what changed, for the people who install it. On a breaking release it begins
`Breaking:` and names what an integration must change; for example:

```
Breaking: a checkout now also sends invoice.paid; record the sale once (0.6.0)
```

## Steps

1. Bump `metadata.version` in the skill's `SKILL.md`, choosing the bump as
   [Choosing the version](#choosing-the-version) says. Make it the last commit to touch the skill,
   with a subject written as [Release notes](#release-notes) says.
2. Merge to `main` through a pull request (pushing to `main` directly is blocked; see
   [Protected branches and tags](#protected-branches-and-tags)). Write commit subjects for the
   people who install the skill: they become the release notes.
3. Tag the merge commit and push the tag:

   ```
   git tag onfire-partner-integration-v0.4.2 origin/main
   git push origin onfire-partner-integration-v0.4.2
   ```

4. Check the release page. To try a build locally first: `python3 scripts/release.py <tag>`
   (it writes to `dist/`, which git ignores).

The tag's version must match `SKILL.md` at that commit, or the build refuses.

## Protected branches and tags

Two repository rulesets enforce the rules below. **Nobody can bypass either one, admins included**,
and everyone with access to this repository is an admin, so these rulesets are the only thing that
stops a mistake. They are listed under **Settings → Rules → Rulesets**.

| Ruleset | Applies to | What it blocks |
|---|---|---|
| `main: PR and check required` | `main` | Pushing to `main` except through a pull request; merging before the `skills` check (`check.yml`) passes; force-pushes; deleting `main`. No approval is required, because `CODEOWNERS` names James for every file and GitHub doesn't let anyone approve their own pull request. |
| `release tags: no delete or move` | Every tag matching `*-v*.*.*`: the release tags, and the pattern `release.yml` runs on | Deleting a release tag, and moving it to another commit. Creating a new tag is allowed. |

**Why the tags are locked.** A release tag is a promise: the zip built from it, and the SHA-256
published beside it, never change. People who install the skill verify that checksum, and
`SETUP.md`'s install command checks out the newest tag. If a published tag were moved or deleted,
the zip on the release page would no longer match the code at the tag, and installs would silently
pick up different code. **Never move or delete a tag that has a published release.** If a published
release is wrong, fix it on `main` and release the next patch version; the bad release stays, and
its notes can say what replaced it.

## If a release run fails

A tag whose release run failed has no published release, so nobody has verified a checksum against
it. But a failed tag left in place is what `SETUP.md`'s install command would pick, because it takes
the newest tag, so it has to go. Deleting it is the **one** case where an admin turns the tag
ruleset off.

**A deleted tag's version is never used again.** `SETUP.md`'s install command doesn't check for a
published release, so someone may have installed the failed tag while it existed. If the same
version were then tagged on different code, two different skills would carry one version number,
and nobody could tell which they have. So the fix is always released as the next patch version.

**First, check whether you need to delete anything.**

1. Open the failed run (**Actions → release**) and read why it failed.
2. If the cause was outside the tagged commit (a GitHub outage, a runner or network failure, a run
   cancelled because three tags were pushed at once), **don't delete the tag: re-run the job**
   (**Re-run jobs** on the run page, or `gh run rerun <run-id>`). The tag stays where it is and the
   release is built from the same commit. Stop here if the re-run passes.
3. If the tagged commit itself is wrong (the version in `SKILL.md` doesn't match the tag, `check_skill.py`
   fails, the build is broken), the tag has to be deleted and the fix released under a new tag.

**Confirm the tag has no published release** before touching it. This must print `release not found`:

```
gh release view <tag> --repo OnFire-Health/onfire-agent-skills
```

If it shows a release, **stop**. The tag is published and must not be deleted. If that release is
missing its zip or checksum (the run failed while uploading), open an issue and agree with another
admin what to do before changing anything.

**Delete the tag.** Do these steps together, without pushing anything else in between, so the tags
are unprotected for a minute or two at most:

1. **Turn the tag ruleset off.** In **Settings → Rules → Rulesets**, open
   `release tags: no delete or move`, set **Enforcement status** to **Disabled** and save. Or:

   ```
   gh api -X PUT repos/OnFire-Health/onfire-agent-skills/rulesets/29499385 -f enforcement=disabled
   ```

2. **Delete the failed tag**, on GitHub and locally:

   ```
   git push origin :refs/tags/<tag>
   git tag -d <tag>
   ```

3. **Turn the ruleset back on straight away**, before fixing anything: set **Enforcement status** back
   to **Active** and save. Or:

   ```
   gh api -X PUT repos/OnFire-Health/onfire-agent-skills/rulesets/29499385 -f enforcement=active
   ```

4. **Check it is on.** This must print `active`:

   ```
   gh api repos/OnFire-Health/onfire-agent-skills/rulesets/29499385 --jq .enforcement
   ```

   Also check the tag is gone: `git ls-remote --tags origin <tag>` prints nothing.

**Then fix and release again, under the next patch version.** Fix the cause in a pull request that
also bumps `metadata.version` in `SKILL.md` to the next patch version (for example, after a failed
`v0.4.2`, release `v0.4.3`). Merge it and tag the merge commit. **Never reuse the deleted tag's
version**, even though no release was published under it: see above. Say in the fix's pull request
which version was skipped and why, so the gap in the release list is explained.

**Leave a record.** Every change to a ruleset is kept in the ruleset's **History** (open the ruleset,
then **History**) and in the organization's audit log (`repository_ruleset.update`). Also comment on
the pull request or issue for the fix: which tag was deleted, why, when the ruleset was turned off
and back on, and who did it. Anyone who later sees the ruleset's history can then find out why.

**Never** turn the ruleset off for anything else: not to move a tag to a newer commit, not to
replace a published release, not to tidy up old tags. If you think you need to, release the next
version instead, or ask another admin first.

If the ruleset's id ever changes (it was deleted and re-created), update the id `29499385` in this
file. `gh api repos/OnFire-Health/onfire-agent-skills/rulesets` lists the current ids.
