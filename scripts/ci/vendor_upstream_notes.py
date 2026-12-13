#!/usr/bin/env python3
"""Vendor upstream Flutter release notes as markdown in this repository.

A new Flutter ``major.minor`` line is documented by the generated series page
in ``flutter/website``; a patch or hotfix release of the same line is
documented by the section for that tag in ``flutter/flutter``'s root
``CHANGELOG.md``. Fetching the markdown from those repositories keeps the
vendored copy readable offline instead of scraping the rendered docs site.

The import is advisory: a missing page, an unexpected section, or network
failure logs a warning and leaves the existing docs.flutter.dev pointer in
place, so an ``autorelease`` bump is never blocked by upstream publishing.
"""

from __future__ import annotations

import argparse
import re
import sys
import urllib.error
import urllib.request
from datetime import date
from pathlib import Path
from urllib.parse import urljoin

FLUTTER_CHANGELOG_URL = "https://raw.githubusercontent.com/flutter/flutter/{tag}/CHANGELOG.md"
WEBSITE_NOTES_URL = (
    "https://raw.githubusercontent.com/flutter/website/main/sites/docs/src/"
    "content/release/release-notes/release-notes-{series}.0.md"
)
REPO_URL = "https://github.com/GeneralKaos666/flutter-for-termux"

SERIES_RE = re.compile(r"(\d+\.\d+)(?:\.\d+)?")
FRONT_MATTER_RE = re.compile(r"\A---\s*\n.*?\n---\s*\n", re.DOTALL)
MD_LINK_RE = re.compile(r"\[[^\]]+\]\(([^)\s]+\.md(?:#[^)]+)?)\)")


class VendorResult:
    """What ``vendor`` did, for the CLI and the tests."""

    __slots__ = ("outcome", "source", "path")

    def __init__(self, outcome: str, source: str, path: Path | None = None) -> None:
        self.outcome = outcome
        self.source = source
        self.path = path


def series_of(tag: str) -> str:
    """Return the ``major.minor`` series for a tag like ``3.47.7``."""
    match = SERIES_RE.fullmatch(tag.strip())
    if not match:
        raise ValueError(f"cannot derive a major.minor series from tag '{tag}'")
    return match.group(1)


def release_kind(tag: str, previous_tag: str) -> str:
    """Return ``series`` for a new line, ``hotfix`` for a patch in it."""
    if not previous_tag:
        return "hotfix"
    return "hotfix" if series_of(tag) == series_of(previous_tag) else "series"


def source_url(tag: str, kind: str) -> str:
    """Return the upstream markdown URL for this release and kind."""
    if kind == "series":
        return WEBSITE_NOTES_URL.format(series=series_of(tag))
    return FLUTTER_CHANGELOG_URL.format(tag=tag)


def strip_front_matter(text: str) -> str:
    """Drop a Hugo/Jekyll YAML block so the body starts at the first heading."""
    return FRONT_MATTER_RE.sub("", text, count=1).lstrip("\n").rstrip() + "\n"


def extract_changelog_section(tag: str, text: str) -> str:
    """Return the body of ``### [<tag>](...)`` from flutter/flutter's changelog.

    The heading is matched exactly, so ``3.47.7`` cannot select
    ``3.47.70``. The body ends at the next ``##`` or ``###`` heading.
    """
    heading = re.compile(rf"(?m)^### \[{re.escape(tag)}\]\([^)]*\)\s*$")
    match = heading.search(text)
    if not match:
        return ""
    rest = text[match.end() :]
    end = re.search(r"(?m)^(?:##|###)\s", rest)
    body = rest[: end.start()] if end else rest
    return body.strip()


def absolutize_md_links(text: str, source: str) -> str:
    """Resolve relative markdown links against the upstream file URL.

    ``check_repo.py`` validates relative ``.md`` links in this repository, and
    an upstream page's links are meaningful only relative to its own tree.
    """

    def replace(match: re.Match[str]) -> str:
        target = match.group(1)
        if "://" in target or target.startswith(("#", "/")):
            return match.group(0)
        return match.group(0).replace(target, urljoin(source, target), 1)

    return MD_LINK_RE.sub(replace, text)


def repo_safety_problem(text: str) -> str:
    """Return why ``check_repo.py`` would reject this text, or ``""``."""
    if text.count("```") % 2:
        return "unbalanced code fence"
    for char in text:
        if ord(char) < 32 and char not in "\r\t\n":
            return f"control character U+{ord(char):04X}"
    for match in MD_LINK_RE.finditer(text):
        target = match.group(1)
        if "://" not in target and not target.startswith(("#", "/")):
            return f"relative .md link: {target}"
    return ""


def vendor_filename(tag: str, kind: str) -> str:
    """Return the vendored file name for this release."""
    if kind == "series":
        return f"flutter-{series_of(tag)}.0.md"
    return f"flutter-{tag}.md"


def render_vendored(
    tag: str,
    kind: str,
    body: str,
    source: str,
    imported: str,
) -> str:
    """Build the vendored markdown file with provenance at the top."""
    if kind == "series":
        title = f"# Flutter {series_of(tag)} upstream release notes"
    else:
        title = f"# Flutter {tag} upstream hotfix notes"
    return (
        f"{title}\n\n"
        f"Upstream source: {source}\n\n"
        f"Imported: {imported} by `scripts/ci/vendor_upstream_notes.py`.\n\n"
        f"{body.strip()}\n"
    )


def add_vendored_link(
    text: str,
    *,
    tag: str,
    kind: str,
    url: str,
    imported: str,
) -> tuple[str, str]:
    """Add the local link under the series heading; returns (text, outcome).

    Outcome is ``added``, ``already-present``, or ``no-unreleased-section``.
    """
    if url in text:
        return text, "already-present"
    series = series_of(tag)
    label = f"Flutter {series} release notes" if kind == "series" else f"Flutter {tag} hotfix notes"
    entry = f"- Vendored upstream notes: [{label}]({url}) (imported {imported})."
    heading = f"### Upstream Flutter {series}"
    heading_match = re.search(rf"(?m)^{re.escape(heading)}\s*$", text)
    if heading_match:
        insert_at = heading_match.end()
        return text[:insert_at] + "\n" + entry + text[insert_at:], "added"
    match = re.search(r"(?m)^## \[Unreleased\]\s*$", text)
    if not match:
        return text, "no-unreleased-section"
    block = f"{heading}\n{entry}\n"
    return text[: match.end()] + "\n\n" + block + text[match.end() :], "added"


def fetch_text(url: str, timeout: float = 30.0) -> str | None:
    """Fetch a UTF-8 document, logging and returning ``None`` on failure."""
    try:
        with urllib.request.urlopen(url, timeout=timeout) as response:
            return response.read().decode("utf-8")
    except (urllib.error.URLError, OSError, UnicodeDecodeError) as exc:
        print(f"warning: could not fetch {url}: {exc}", file=sys.stderr)
        return None


def repo_link_path(target: Path, repo_root: Path) -> str:
    """Return the repository-relative path used in the changelog link."""
    try:
        return target.resolve().relative_to(repo_root.resolve()).as_posix()
    except ValueError:
        return target.as_posix().lstrip("/")


def vendor(
    *,
    tag: str,
    previous_tag: str,
    output_dir: Path,
    changelog: Path,
    fetch=fetch_text,
    imported: str = "",
    repo_url: str = REPO_URL,
    repo_root: Path = Path("."),
) -> VendorResult:
    """Fetch, validate, and write one release's upstream notes.

    Never raises for upstream content problems; the caller can treat every
    outcome but ``vendored`` as a warning.
    """
    kind = release_kind(tag, previous_tag)
    source = source_url(tag, kind)
    text = fetch(source)
    if text is None:
        return VendorResult("fetch-failed", source)
    body = strip_front_matter(text) if kind == "series" else extract_changelog_section(tag, text)
    if not body.strip():
        return VendorResult("section-missing", source)
    body = absolutize_md_links(body, source)
    problem = repo_safety_problem(body)
    if problem:
        return VendorResult(f"unsafe: {problem}", source)
    target = output_dir / vendor_filename(tag, kind)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(
        render_vendored(tag, kind, body, source, imported or date.today().isoformat()),
        encoding="utf-8",
    )
    if changelog.is_file():
        url = f"{repo_url}/blob/main/{repo_link_path(target, repo_root)}"
        old = changelog.read_text(encoding="utf-8")
        new, outcome = add_vendored_link(
            old,
            tag=tag,
            kind=kind,
            url=url,
            imported=imported or date.today().isoformat(),
        )
        if outcome == "added":
            changelog.write_text(new, encoding="utf-8")
    return VendorResult("vendored", source, target)


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Vendor upstream Flutter release notes into docs/releases/upstream"
    )
    parser.add_argument("--tag", required=True, help="New Flutter tag, e.g. 3.50.0")
    parser.add_argument(
        "--previous-tag",
        default="",
        help="Previous Flutter tag; a new major.minor selects the series notes",
    )
    parser.add_argument(
        "--output-dir",
        default="docs/releases/upstream",
        help="Directory for the vendored markdown files",
    )
    parser.add_argument(
        "--changelog",
        default="docs/releases/CHANGELOG.md",
        help="Changelog that receives the local link",
    )
    parser.add_argument("--today", default="", help="Import date (defaults to today UTC)")
    parser.add_argument("--repo-url", default=REPO_URL, help="Repository URL for links")
    args = parser.parse_args()
    result = vendor(
        tag=args.tag,
        previous_tag=args.previous_tag,
        output_dir=Path(args.output_dir),
        changelog=Path(args.changelog),
        imported=args.today,
        repo_url=args.repo_url,
    )
    print(f"{result.outcome}: {result.source}")
    if result.path is not None:
        print(f"wrote {result.path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
