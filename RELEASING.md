# Releasing a skill

A release is a git tag, `<skill>-v<MAJOR.MINOR.PATCH>`; for example
`onfire-partner-integration-v0.4.2`. Pushing it runs `.github/workflows/release.yml`, which:

1. runs `scripts/check_skill.py` at the tagged commit;
2. runs `scripts/release.py`, which builds from the tagged commit:
   - `<skill>-<version>.zip`, deterministic, so the same tag always gives the same checksum;
   - its `.sha256`;
   - release notes, from the subjects of the commits that changed the skill or `SETUP.md` since
     its previous release tag;
   - `latest.json`, the newest release of every skill;
3. publishes the GitHub release with the zip, the checksum and `latest.json`.

`https://github.com/OnFire-Health/onfire-agent-skills/releases/latest/download/latest.json`
always serves the newest `latest.json`. That is what an update check reads (IF-2.3).

## Steps

1. Bump `metadata.version` in the skill's `SKILL.md` (semantic versioning: a patch for a
   correction, a minor for new coverage, a major when an integration must change).
2. Merge to `main`. Write commit subjects for the people who install the skill: they become the
   release notes.
3. Tag the merge commit and push the tag:

   ```
   git tag onfire-partner-integration-v0.4.2 origin/main
   git push origin onfire-partner-integration-v0.4.2
   ```

4. Check the release page. To try a build locally first: `python3 scripts/release.py <tag>`
   (it writes to `dist/`, which git ignores).

The tag's version must match `SKILL.md` at that commit, or the build refuses. Never move or
delete a published tag: the checksum people verified against would no longer match.
