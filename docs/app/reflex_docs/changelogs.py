"""Discovery of package changelogs surfaced on the docs site.

The monorepo packages manage their changelogs with towncrier: the main
``reflex`` changelog lives at the repo root and each subpackage ships its own
under ``packages/<name>/CHANGELOG.md``. The ``reflex-enterprise`` package is
developed in a separate repo, so its changelog is read from the installed
distribution instead (it only appears once the published wheel ships a
``CHANGELOG.md``).
"""

import re
from dataclasses import dataclass
from importlib.metadata import PackageNotFoundError, distribution
from itertools import pairwise
from pathlib import Path

ENTERPRISE_PACKAGE = "reflex-enterprise"

# Towncrier writes each new release section directly after this marker, so
# everything above it is hand-written preamble that should not be published.
TOWNCRIER_MARKER = "<!-- towncrier release notes start -->"

# Packages published for building and releasing Reflex itself rather than for
# use in apps. Their changelogs are not published on the docs site.
UNPUBLISHED_CHANGELOGS = frozenset({
    "hatch-reflex-pyi",
    "reflex-docgen",
    "reflex-release",
})

# A release note that ends in a code sample gets its issue link appended to the
# closing fence, which then no longer closes the sample.
_LINK_AFTER_FENCE = re.compile(r"^([ \t]*)(`{3,}|~{3,})[ \t]+(\(\[#.*)$", re.MULTILINE)

# A code sample, whose lines can start like a heading, or a release's heading.
# The sample can open on the marker of a list item or quote.
_SAMPLE_OR_RELEASE = re.compile(
    r"^(?:[ \t>]|[-*+][ \t]|\d+[.)][ \t])*(?P<fence>`{3,}|~{3,})[^\n]*\n(?:.*?^[ \t>]*(?P=fence)[`~]*[ \t]*$|.*\Z)"
    r"|^(?P<release>## +)(?=\S)",
    re.MULTILINE | re.DOTALL,
)

# Agents truncate a document past 50,000 characters. This leaves room for each
# page's title, notices and complete links.
MAX_RELEASES_CHARS = 45_000


@dataclass(frozen=True)
class ReleaseGroup:
    """Consecutive releases of a changelog that share a page.

    Attributes:
        title: The page's title.
        span: The versions on the page, such as ``v0.9.0 to v0.8.2``.
        releases: The Markdown of the releases.
    """

    title: str
    span: str
    releases: str


def discover_repo_changelogs(repo_root: Path) -> dict[str, Path]:
    """Find the changelogs maintained in this repo.

    Args:
        repo_root: The repo checkout root (parent of the docs content tree).

    Returns:
        A mapping of package name to its CHANGELOG.md path — ``reflex`` for
        the repo-root changelog plus one entry per subpackage that ships one,
        except those in ``UNPUBLISHED_CHANGELOGS``.
    """
    changelogs: dict[str, Path] = {}
    root_changelog = repo_root / "CHANGELOG.md"
    if root_changelog.is_file():
        changelogs["reflex"] = root_changelog
    for pkg_changelog in (repo_root / "packages").glob("*/CHANGELOG.md"):
        if pkg_changelog.parent.name not in UNPUBLISHED_CHANGELOGS:
            changelogs[pkg_changelog.parent.name] = pkg_changelog
    return changelogs


def find_distribution_changelog(package: str) -> Path | None:
    """Locate the CHANGELOG.md shipped with an installed distribution.

    Args:
        package: The distribution name (e.g. ``reflex-enterprise``).

    Returns:
        The path to the installed CHANGELOG.md, or None when the distribution
        is not installed or does not ship one.
    """
    try:
        dist = distribution(package)
    except PackageNotFoundError:
        return None
    candidates = [file for file in dist.files or () if file.name == "CHANGELOG.md"]
    # Prefer the shallowest record — a wheel may also vendor third-party
    # changelogs deeper in its tree.
    for file in sorted(candidates, key=lambda file: len(file.parts)):
        path = Path(str(dist.locate_file(file)))
        if path.is_file():
            return path
    return None


def discover_changelogs(repo_root: Path) -> dict[str, Path]:
    """Find all package changelogs to publish on the docs site.

    Args:
        repo_root: The repo checkout root.

    Returns:
        A mapping of package name to CHANGELOG.md path, with ``reflex`` first
        and the remaining packages in alphabetical order.
    """
    changelogs = discover_repo_changelogs(repo_root)
    enterprise_changelog = find_distribution_changelog(ENTERPRISE_PACKAGE)
    if enterprise_changelog is not None:
        changelogs[ENTERPRISE_PACKAGE] = enterprise_changelog
    return {
        name: changelogs[name]
        for name in sorted(changelogs, key=lambda name: (name != "reflex", name))
    }


def changelog_page_title(package: str) -> str:
    """Return the display title for a package changelog page.

    Args:
        package: The package name.

    Returns:
        The page title.
    """
    return "Reflex Changelog" if package == "reflex" else f"{package} Changelog"


def normalize_changelog(source: str, title: str) -> str:
    """Give changelog markdown a canonical top-level heading.

    Towncrier-generated changelogs have no top-level heading, while
    Keep-a-Changelog files (e.g. reflex-enterprise) start with a generic
    ``# Changelog`` followed by prose explaining how the file is maintained.
    Drop everything up to and including the towncrier marker when present,
    then replace any existing H1 with *title* so every changelog page renders
    consistently. Issue links move off the closing fence of a code sample.

    Args:
        source: The raw changelog markdown.
        title: The canonical page title.

    Returns:
        The normalized markdown.
    """
    _, marker, releases = source.partition(TOWNCRIER_MARKER)
    if marker:
        source = releases
    lines = source.lstrip().splitlines()
    if lines and lines[0].startswith("# "):
        del lines[0]
    body = _LINK_AFTER_FENCE.sub(r"\1\2\n\n\1\3", "\n".join(lines).strip("\n"))
    return f"# {title}\n\n{body}\n" if body else f"# {title}\n"


def older_releases_name(package: str, index: int) -> str:
    """Return the name of a page that continues a changelog.

    Args:
        package: The package name.
        index: The page's position, counting the changelog page itself as 0.

    Returns:
        The last part of the page's route.
    """
    name = "older" if package == "reflex" else f"{package}-older"
    return name if index == 1 else f"{name}-{index}"


def split_changelog(source: str, limit: int = MAX_RELEASES_CHARS) -> list[ReleaseGroup]:
    """Split a changelog into pages short enough to read in one request.

    Args:
        source: The normalized changelog, starting with its title.
        limit: The most characters on a page. A longer release has its own.

    Returns:
        The groups of releases, newest first, or nothing without any release.
    """
    starts = [
        match.start()
        for match in _SAMPLE_OR_RELEASE.finditer(source)
        if match["release"]
    ]
    heading = source[: starts[0]] if starts else source
    releases = [source[start:end] for start, end in pairwise([*starts, len(source)])]
    title = heading.splitlines()[0].removeprefix("# ")
    pages: list[list[str]] = []
    size = 0
    for release in releases:
        if not pages or size + len(release) > limit:
            pages.append([])
            size = 0
        pages[-1].append(release)
        size += len(release)
    groups = []
    for index, page in enumerate(pages):
        newest, oldest = (
            release.split()[1].strip("[]") for release in (page[0], page[-1])
        )
        span = newest if newest == oldest else f"{newest} to {oldest}"
        groups.append(
            ReleaseGroup(f"{title}: {span}" if index else title, span, "".join(page))
        )
    return groups
