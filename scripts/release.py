#!/usr/bin/env python3
"""
Build a skill release from a git tag. Standard library and git only.

    python3 scripts/release.py onfire-partner-integration-v0.4.1            # into dist/
    python3 scripts/release.py onfire-partner-integration-v0.4.1 --out d/   # elsewhere

A release tag is `<skill>-v<MAJOR.MINOR.PATCH>`, and the version must be `metadata.version` in
that skill's SKILL.md **at the tagged commit**. Everything is built from the tagged commit, not
from the working tree, so the same tag always gives the same bytes.

Writes, into the output directory:
- `<skill>-<version>.zip`: the skill's folder, deterministic (sorted entries, fixed timestamps),
  with `.gitattributes` left out. Its one top-level folder is the skill's name;
- `<skill>-<version>.zip.sha256`;
- `notes.md`: the release notes, generated from the commit subjects that touched the skill (or
  SETUP.md) since the skill's previous release tag;
- `latest.json`: the newest release of **every** skill in the repository, read from the tags.
  The workflow passes `--published`, so only tags with a published release (and this one) count:
  a tag whose release run failed is never advertised. It is attached to each release, so
  https://github.com/OnFire-Health/onfire-agent-skills/releases/latest/download/latest.json
  always serves the current one. Each skill's zip is rebuilt from its own tag to fill in the
  checksum, which is why the build must be deterministic.

The release workflow (.github/workflows/release.yml) runs this on every pushed release tag, then
publishes the GitHub release with these files.
"""
import argparse
import hashlib
import io
import json
import re
import subprocess
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
REPO = "OnFire-Health/onfire-agent-skills"
TAG = re.compile(r"^(?P<skill>[a-z0-9-]+)-v(?P<version>\d+\.\d+\.\d+)$")
FIXED_TIME = (1980, 1, 1, 0, 0, 0)
EXCLUDE = {".gitattributes"}


def git(*args: str) -> bytes:
    return subprocess.run(["git", *args], cwd=ROOT, check=True, capture_output=True).stdout


def parse_tag(tag: str) -> tuple:
    match = TAG.match(tag)
    if not match:
        raise SystemExit(f"{tag!r} isn't a release tag: expected <skill>-v<MAJOR.MINOR.PATCH>")
    return match.group("skill"), match.group("version")


def version_key(version: str) -> tuple:
    return tuple(int(part) for part in version.split("."))


def skill_files(tag: str, skill: str) -> dict:
    """{path inside the skill folder: bytes} at *tag*."""
    prefix = f"skills/{skill}/"
    names = git("ls-tree", "-r", "-z", "--name-only", tag, "--", prefix).decode().split("\0")
    files = {}
    for name in sorted(n for n in names if n):
        rel = name[len(prefix):]
        if rel not in EXCLUDE:
            files[rel] = git("show", f"{tag}:{name}")
    if "SKILL.md" not in files:
        raise SystemExit(f"{tag} has no skills/{skill}/SKILL.md")
    return files


def skill_version(files: dict) -> str:
    match = re.search(r"^\s+version:\s*(\S+)\s*$", files["SKILL.md"].decode("utf-8"), re.M)
    if not match:
        raise SystemExit("SKILL.md frontmatter has no metadata.version")
    return match.group(1)


def zip_bytes(skill: str, files: dict) -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as zf:
        for rel, data in files.items():
            info = zipfile.ZipInfo(f"{skill}/{rel}", date_time=FIXED_TIME)
            info.create_system = 3  # Unix, whatever the host, so the bytes match on every OS
            info.external_attr = 0o644 << 16
            info.compress_type = zipfile.ZIP_DEFLATED
            zf.writestr(info, data)
    return buffer.getvalue()


def release_tags(published=None, current=None) -> dict:
    """{skill: [(version, tag), ...]} for every release tag, oldest first.

    With *published* (a set of tags that have a GitHub release), only those tags and *current*
    count, so a tag whose release run failed is never advertised or treated as the newest.
    """
    found: dict = {}
    for tag in git("tag", "--list").decode().split():
        match = TAG.match(tag)
        if match and (published is None or tag in published or tag == current):
            found.setdefault(match.group("skill"), []).append((match.group("version"), tag))
    return {skill: sorted(tags, key=lambda vt: version_key(vt[0])) for skill, tags in found.items()}


def notes(skill: str, version: str, tag: str, previous) -> str:
    paths = [f"skills/{skill}", "SETUP.md"]
    span = f"{previous}..{tag}" if previous else tag
    subjects = git("log", "--no-merges", "--format=%s", span, "--", *paths).decode().splitlines()
    lines = [f"## {skill} {version}", ""]
    if previous:
        lines.append(f"Changes since {previous}:")
    else:
        lines.append("The first release from this repository.")
    lines.append("")
    lines += [f"- {subject}" for subject in subjects] or ["- No changes to the skill's files."]
    lines += [
        "",
        "**To update:** delete your old `" + skill + "` folder, copy the new one in its place, and "
        "start a new session. See SETUP.md.",
        "",
        f"**SHA-256 of `{skill}-{version}.zip`:** see `{skill}-{version}.zip.sha256`.",
    ]
    return "\n".join(lines) + "\n"


def latest(tags: dict) -> dict:
    out = {"schema": 1, "repository": f"https://github.com/{REPO}", "skills": {}}
    for skill, versions in sorted(tags.items()):
        version, tag = versions[-1]
        data = zip_bytes(skill, skill_files(tag, skill))
        out["skills"][skill] = {
            "version": version,
            "tag": tag,
            "released": git("log", "-1", "--format=%cI", tag).decode().strip(),
            "notes": f"https://github.com/{REPO}/releases/tag/{tag}",
            "zip": f"https://github.com/{REPO}/releases/download/{tag}/{skill}-{version}.zip",
            "sha256": hashlib.sha256(data).hexdigest(),
        }
    return out


def build(tag: str, out: Path, published=None) -> dict:
    skill, version = parse_tag(tag)
    try:
        git("rev-parse", "--verify", f"refs/tags/{tag}")
    except subprocess.CalledProcessError:
        raise SystemExit(f"there is no tag {tag}; tag the release commit first")
    files = skill_files(tag, skill)
    if skill_version(files) != version:
        raise SystemExit(f"{tag} says {version}, but SKILL.md at that tag says {skill_version(files)}")
    tags = release_tags(published, tag)
    earlier = [t for v, t in tags.get(skill, []) if version_key(v) < version_key(version)]
    out.mkdir(parents=True, exist_ok=True)
    name = f"{skill}-{version}.zip"
    data = zip_bytes(skill, files)
    digest = hashlib.sha256(data).hexdigest()
    (out / name).write_bytes(data)
    (out / f"{name}.sha256").write_text(f"{digest}  {name}\n")
    (out / "notes.md").write_text(notes(skill, version, tag, earlier[-1] if earlier else None))
    (out / "latest.json").write_text(json.dumps(latest(tags), indent=2) + "\n")
    return {"zip": out / name, "sha256": digest}


def main() -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or "").split("\n\n")[0])
    parser.add_argument("tag", help="the release tag, <skill>-v<version>")
    parser.add_argument("--out", type=Path, default=ROOT / "dist")
    parser.add_argument(
        "--published", type=Path,
        help="a file listing, one per line, the tags that have a published (not draft) GitHub release. Only "
             "those and TAG enter latest.json and the notes. Without it, every release tag counts",
    )
    args = parser.parse_args()
    published = None
    if args.published:
        published = {line.strip() for line in args.published.read_text().splitlines() if line.strip()}
    built = build(args.tag, args.out, published)
    print(f"{built['sha256']}  {built['zip'].name}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
