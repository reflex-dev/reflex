"""Tests for package changelog discovery and normalization."""

import re
from pathlib import Path, PurePosixPath

import pytest

from reflex_docs.changelogs import (
    ENTERPRISE_PACKAGE,
    TOWNCRIER_MARKER,
    UNPUBLISHED_CHANGELOGS,
    ReleaseGroup,
    changelog_page_title,
    discover_changelogs,
    discover_repo_changelogs,
    find_distribution_changelog,
    normalize_changelog,
    older_releases_name,
    split_changelog,
)

REPO_ROOT = Path(__file__).resolve().parents[3]


class _FakeDist:
    """Minimal stand-in for importlib.metadata.Distribution."""

    def __init__(self, files, root):
        self._files = files
        self._root = root

    @property
    def files(self):
        return self._files

    def locate_file(self, file):
        return self._root / file


def test_discover_repo_changelogs(tmp_path):
    """Repo discovery picks up the root changelog and one per subpackage."""
    (tmp_path / "CHANGELOG.md").write_text("## v1.0.0\n")
    foo = tmp_path / "packages" / "foo"
    foo.mkdir(parents=True)
    (foo / "CHANGELOG.md").write_text("## v0.1.0\n")
    (tmp_path / "packages" / "bar").mkdir()

    changelogs = discover_repo_changelogs(tmp_path)

    assert changelogs == {
        "reflex": tmp_path / "CHANGELOG.md",
        "foo": foo / "CHANGELOG.md",
    }


def test_discover_repo_changelogs_skips_tooling_packages(tmp_path):
    """Packages used only to build and release Reflex get no changelog page."""
    (tmp_path / "CHANGELOG.md").write_text("## v1.0.0\n")
    for name in ("reflex-otel", *UNPUBLISHED_CHANGELOGS):
        package = tmp_path / "packages" / name
        package.mkdir(parents=True)
        (package / "CHANGELOG.md").write_text("## v0.1.0\n")

    assert discover_repo_changelogs(tmp_path) == {
        "reflex": tmp_path / "CHANGELOG.md",
        "reflex-otel": tmp_path / "packages" / "reflex-otel" / "CHANGELOG.md",
    }
    assert {
        "hatch-reflex-pyi",
        "reflex-docgen",
        "reflex-release",
    } == UNPUBLISHED_CHANGELOGS


def test_discover_repo_changelogs_real_repo():
    """The docs app reaches up to the actual repo root for changelogs."""
    changelogs = discover_repo_changelogs(REPO_ROOT)

    assert changelogs["reflex"] == REPO_ROOT / "CHANGELOG.md"
    assert "reflex-base" in changelogs
    assert all(path.is_file() for path in changelogs.values())


def test_discover_changelogs_orders_reflex_first(tmp_path, monkeypatch):
    """The reflex changelog sorts first; the rest are alphabetical."""
    (tmp_path / "CHANGELOG.md").write_text("## v1.0.0\n")
    for pkg in ("reflex-zeta", "reflex-alpha"):
        pkg_dir = tmp_path / "packages" / pkg
        pkg_dir.mkdir(parents=True)
        (pkg_dir / "CHANGELOG.md").write_text("## v0.1.0\n")
    enterprise = tmp_path / "enterprise-changelog.md"
    enterprise.write_text("# Changelog\n")
    monkeypatch.setattr(
        "reflex_docs.changelogs.find_distribution_changelog",
        lambda package: enterprise,
    )

    changelogs = discover_changelogs(tmp_path)

    assert list(changelogs) == [
        "reflex",
        "reflex-alpha",
        ENTERPRISE_PACKAGE,
        "reflex-zeta",
    ]
    assert changelogs[ENTERPRISE_PACKAGE] == enterprise


def test_discover_changelogs_skips_missing_enterprise(tmp_path, monkeypatch):
    """No enterprise entry when the installed distribution has no changelog."""
    (tmp_path / "CHANGELOG.md").write_text("## v1.0.0\n")
    monkeypatch.setattr(
        "reflex_docs.changelogs.find_distribution_changelog",
        lambda package: None,
    )

    assert ENTERPRISE_PACKAGE not in discover_changelogs(tmp_path)


def test_find_distribution_changelog_not_installed():
    assert find_distribution_changelog("definitely-not-a-real-package-xyz") is None


def test_find_distribution_changelog_found(tmp_path, monkeypatch):
    """The changelog is located through the distribution's file records."""
    changelog = tmp_path / "reflex_enterprise" / "CHANGELOG.md"
    changelog.parent.mkdir()
    changelog.write_text("# Changelog\n")
    files = [
        PurePosixPath("reflex_enterprise/__init__.py"),
        PurePosixPath("reflex_enterprise/CHANGELOG.md"),
    ]
    monkeypatch.setattr(
        "reflex_docs.changelogs.distribution",
        lambda package: _FakeDist(files, tmp_path),
    )

    assert find_distribution_changelog(ENTERPRISE_PACKAGE) == changelog


def test_find_distribution_changelog_prefers_shallowest_record(tmp_path, monkeypatch):
    """Vendored changelogs deeper in the tree don't shadow the package one."""
    vendored = tmp_path / "reflex_enterprise" / "vendor" / "lib" / "CHANGELOG.md"
    vendored.parent.mkdir(parents=True)
    vendored.write_text("# Vendored\n")
    changelog = tmp_path / "reflex_enterprise" / "CHANGELOG.md"
    changelog.write_text("# Changelog\n")
    files = [
        PurePosixPath("reflex_enterprise/vendor/lib/CHANGELOG.md"),
        PurePosixPath("reflex_enterprise/CHANGELOG.md"),
    ]
    monkeypatch.setattr(
        "reflex_docs.changelogs.distribution",
        lambda package: _FakeDist(files, tmp_path),
    )

    assert find_distribution_changelog(ENTERPRISE_PACKAGE) == changelog


def test_find_distribution_changelog_no_file_records(monkeypatch):
    """Distributions without file records (files is None) are skipped."""
    monkeypatch.setattr(
        "reflex_docs.changelogs.distribution",
        lambda package: _FakeDist(None, Path("/nonexistent")),
    )

    assert find_distribution_changelog(ENTERPRISE_PACKAGE) is None


def test_find_distribution_changelog_stale_record(tmp_path, monkeypatch):
    """A recorded changelog that is missing on disk is ignored."""
    files = [PurePosixPath("reflex_enterprise/CHANGELOG.md")]
    monkeypatch.setattr(
        "reflex_docs.changelogs.distribution",
        lambda package: _FakeDist(files, tmp_path),
    )

    assert find_distribution_changelog(ENTERPRISE_PACKAGE) is None


def test_changelog_page_title():
    assert changelog_page_title("reflex") == "Reflex Changelog"
    assert changelog_page_title("reflex-base") == "reflex-base Changelog"


def test_normalize_changelog_towncrier():
    """Towncrier changelogs (no H1) get the canonical title prepended."""
    source = "## v0.9.4 (2026-06-03)\n\n### Features\n\n- A change.\n"

    assert normalize_changelog(source, "Reflex Changelog") == (
        "# Reflex Changelog\n\n## v0.9.4 (2026-06-03)\n\n### Features\n\n- A change.\n"
    )


def test_normalize_changelog_replaces_existing_h1():
    """Keep-a-Changelog files have their generic H1 replaced."""
    source = "# Changelog\n\n## [0.9.0] - 2026-06-09\n\n### Changed\n\n- A change.\n"

    assert normalize_changelog(source, "reflex-enterprise Changelog") == (
        "# reflex-enterprise Changelog\n\n"
        "## [0.9.0] - 2026-06-09\n\n### Changed\n\n- A change.\n"
    )


def test_normalize_changelog_drops_towncrier_preamble():
    """Everything up to and including the towncrier marker is dropped."""
    source = (
        "# Changelog\n\n"
        "All notable changes to this project are documented in this file.\n\n"
        "Unreleased changes live as news fragments under `news/`.\n\n"
        f"{TOWNCRIER_MARKER}\n\n"
        "## v0.9.4 (2026-08-14)\n\n### Features\n\n- A change.\n"
    )

    assert normalize_changelog(source, "reflex-enterprise Changelog") == (
        "# reflex-enterprise Changelog\n\n"
        "## v0.9.4 (2026-08-14)\n\n### Features\n\n- A change.\n"
    )


def test_normalize_changelog_marker_only_preamble():
    """A changelog that is nothing but preamble renders as just its title."""
    source = f"# Changelog\n\nNothing released yet.\n\n{TOWNCRIER_MARKER}\n"

    assert (
        normalize_changelog(source, "reflex-base Changelog")
        == "# reflex-base Changelog\n"
    )


@pytest.mark.parametrize("fence", ["```", "~~~"])
def test_normalize_changelog_closes_code_sample_before_issue_link(fence: str):
    """An issue link appended to a closing fence must not leave it open."""
    source = (
        f"## v0.9.4 (2026-08-14)\n\n- A change:\n\n  {fence}python\n  go()\n"
        f"  {fence} ([#239](https://example.com/239))\n- Another.\n"
    )

    assert normalize_changelog(source, "reflex-enterprise Changelog") == (
        "# reflex-enterprise Changelog\n\n## v0.9.4 (2026-08-14)\n\n- A change:\n\n"
        f"  {fence}python\n  go()\n  {fence}\n\n  ([#239](https://example.com/239))\n"
        "- Another.\n"
    )


def test_split_changelog_groups_whole_releases():
    """Pages hold as many whole releases as fit, and older pages say which."""
    v3, v2, v1 = (f"## [v{version}] (2026-01-01)\n\n- A.\n\n" for version in (3, 2, 1))
    source = f"# Reflex Changelog\n\n{v3}{v2}{v1}"

    assert split_changelog(source, len(v2 + v1)) == [
        ReleaseGroup("Reflex Changelog", "v3 to v2", v3 + v2),
        ReleaseGroup("Reflex Changelog: v1", "v1", v1),
    ]
    assert split_changelog(source) == [
        ReleaseGroup("Reflex Changelog", "v3 to v1", v3 + v2 + v1)
    ]
    assert split_changelog("# Reflex Changelog\n") == []


@pytest.mark.parametrize("fence", ["```", "~~~"])
def test_split_changelog_ignores_headings_in_code_samples(fence: str):
    """A comment in a sample is not a release, even after a shorter fence."""
    release = (
        f"## v1 (2026-01-01)\n\n{fence}python\n## Run\ngo()\n{fence}\n\n"
        f"{fence}{fence[0]}md\n{fence}\n## Run\n{fence}\n## Stop\n{fence}{fence[0]}\n\n- A.\n"
    )
    assert split_changelog(f"# Reflex Changelog\n\n{release}", 1) == [
        ReleaseGroup("Reflex Changelog", "v1", release)
    ]


@pytest.mark.parametrize("marker", ["- ", "* ", "1. ", "> ", "- > "])
def test_split_changelog_reads_samples_that_open_on_a_list_marker(marker: str):
    """The closing fence of such a sample does not open another one."""
    indent = "> " if marker == "> " else " " * len(marker)
    v2 = f"## v2\n\n{marker}```python\n{indent}go()\n{indent}```\n\n"
    v1 = "## v1\n\n- A.\n"
    assert split_changelog(f"# Reflex Changelog\n\n{v2}{v1}", 1) == [
        ReleaseGroup("Reflex Changelog", "v2", v2),
        ReleaseGroup("Reflex Changelog: v1", "v1", v1),
    ]


def test_split_changelog_ignores_a_heading_without_a_version():
    """An empty heading names no release."""
    release = "## v1 (2026-01-01)\n\n- A.\n\n## \n\n- B.\n"
    assert split_changelog(f"# Reflex Changelog\n\n{release}", 1) == [
        ReleaseGroup("Reflex Changelog", "v1", release)
    ]


def test_split_changelog_keeps_the_preamble_out_of_titles():
    """Only the heading names a page, whatever prose follows it."""
    v2, v1 = (f"## [{version}] (2026-01-01)\n\n- A.\n\n" for version in (2, 1))
    source = f"# reflex-enterprise Changelog\n\nAll changes are listed.\n\n{v2}{v1}"
    assert split_changelog(source, 1) == [
        ReleaseGroup("reflex-enterprise Changelog", "2", v2),
        ReleaseGroup("reflex-enterprise Changelog: 1", "1", v1),
    ]


def test_older_releases_name():
    """Continuation pages sit beside the package changelogs."""
    assert [
        older_releases_name(package, index)
        for package in ("reflex", "reflex-base")
        for index in (1, 2)
    ] == ["older", "older-2", "reflex-base-older", "reflex-base-older-2"]


def test_older_releases_have_their_own_pages():
    """Every group of a long changelog has a page, titled by its versions."""
    from reflex_docs.pages.docs import _docs_dir, doc_routes

    pages = {route.path: route for route in doc_routes}
    for package, path in discover_changelogs(_docs_dir.parent).items():
        title = changelog_page_title(package)
        _, *older = split_changelog(normalize_changelog(path.read_text(), title))
        for index, group in enumerate(older, 1):
            route = f"/changelog/{older_releases_name(package, index)}/"
            assert pages[route].title == f"{group.title} · Changelog · Reflex Docs"
            assert pages[route].description == (
                f"Read the {package} release notes for {group.span}, including new "
                "features, bug fixes, and breaking changes."
            )


def test_changelog_pages_link_to_each_other():
    """Every page of a long changelog links to the served route of the others."""
    from reflex_docs.pages.docs import _docs_dir, doc_routes

    pages = {route.path: route for route in doc_routes}
    for package, path in discover_changelogs(_docs_dir.parent).items():
        title = changelog_page_title(package)
        groups = split_changelog(normalize_changelog(path.read_text(), title))
        if len(groups) < 2:
            continue
        main = "/changelog/" if package == "reflex" else f"/changelog/{package}/"
        routes = [
            main,
            *(
                f"/changelog/{older_releases_name(package, index)}/"
                for index in range(1, len(groups))
            ),
        ]
        links = [
            (f"/docs{route}", group.span)
            for route, group in zip(routes, groups, strict=True)
        ]
        spans = "|".join(re.escape(group.span) for group in groups)
        for index, route in enumerate(routes):
            rendered = str(pages[route].component())
            assert re.findall(rf'href:"([^"]*)"\}},"({spans})"\)', rendered) == [
                *links[:index],
                *links[index + 1 :],
            ]
