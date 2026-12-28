"""Integration tests for all routes in Reflex."""

import os
import re
import subprocess
import sys
from collections import Counter
from pathlib import Path
from urllib.parse import urlsplit

import pytest
import reflex as rx
from reflex_base.components.component import BaseComponent
from reflex_site_shared.docs.markdown import render_docgen_document

from reflex_docs import sections
from reflex_docs.pages.docs.metadata import component_title_name, docs_metadata


@pytest.mark.parametrize(
    ("title", "expected"),
    [("Cli", "CLI"), ("Api Reference", "API Reference"), ("rx.html", "rx.html")],
)
def test_metadata_preserves_acronyms_and_code_identifiers(title, expected):
    """Normalize standalone acronyms without rewriting component names."""
    seo_title, _ = docs_metadata("/api-reference/cli/", title, None)
    assert seo_title.startswith(expected + " · ")


@pytest.mark.parametrize(
    ("path", "title", "expected"),
    [
        (
            "/enterprise/ag-grid/pivot-mode/",
            "Pivot Mode",
            "Pivot Mode · AG Grid · Enterprise · Reflex Docs",
        ),
        (
            "/ai/integrations/github/",
            "Github",
            "GitHub · Integrations · Platform · Reflex Docs",
        ),
        ("/hosting/logs/", "Logs", "Logs · Platform · Reflex Docs"),
        ("/platform/", "Platform Overview", "Platform Overview · Reflex Docs"),
        (
            "/workflows/overview/",
            "Workflows Overview",
            "Workflows Overview · Workflows · Reflex Docs",
        ),
        ("/ui/overview/", "Overview", "Overview · UI · Reflex Docs"),
    ],
)
def test_metadata_title_uses_the_shared_acronyms(path, title, expected):
    """Search titles spell acronyms like the breadcrumbs and sidebar."""
    seo_title, _ = docs_metadata(path, title, None)
    assert seo_title == expected


@pytest.mark.parametrize(
    ("components", "expected"),
    [
        (["rx.data_table"], "rx.data_table"),
        (["rx.input.slot"], "rx.input.slot"),
        (["rx.lucide.Icon"], "rx.icon"),
        (["rx.toast.provider"], "rx.toast"),
        (["rx.dialog.root", "rx.dialog.trigger", "rx.dialog.content"], "rx.dialog"),
        (["rx.text", "rx.text.em"], "rx.text"),
        (["rx.recharts.AreaChart", "rx.recharts.Area"], "rx.recharts.area_chart"),
        (["rx.recharts.GraphingTooltip"], "rx.recharts.graphing_tooltip"),
        (["rx.stack", "rx.hstack", "rx.vstack"], "rx.stack"),
        (["pyplot"], "pyplot"),
        (["rx.el.abbr", "rx.el.b"], None),
        (["rx.el.svg.circle", "rx.el.svg.rect"], None),
        ([], None),
    ],
)
def test_component_title_name(components, expected):
    """Library titles lead with the public name users call."""
    assert component_title_name(components) == expected


def test_metadata_component_title_keeps_breadcrumb_description():
    """A component name leads the title, not the generic description."""
    title, description = docs_metadata(
        "/library/overlay/dialog/", "Dialog", None, component_name="rx.dialog"
    )
    assert title == "rx.dialog: Python Dialog Component · Reflex Docs"
    assert description.startswith("Dialog · Overlay · Library: documentation")


@pytest.fixture
def routes_fixture():
    from reflex_docs.pages import routes

    yield routes


def test_unique_routes(routes_fixture):
    assert routes_fixture is not None

    paths = [route.path for route in routes_fixture if route.path]

    # Count occurrences of each path
    path_counts = Counter(paths)
    # Find duplicate paths
    duplicates = {path: count for path, count in path_counts.items() if count > 1}

    # Assert that there are no duplicates
    assert len(duplicates) == 0, f"Duplicate routes found: {duplicates}"

    print(f"Test passed. All {len(paths)} routes are unique.")


def test_changelog_routes(routes_fixture):
    """Every discovered package changelog is served under /changelog/."""
    from reflex_docs.pages.docs import changelog_packages

    paths = {route.path for route in routes_fixture if route.path}

    assert changelog_packages["reflex"] == "/changelog/"
    assert "/changelog/reflex-base/" in paths
    for changelog_route in changelog_packages.values():
        assert changelog_route in paths


def test_ai_builder_routes_use_ai_prefix(routes_fixture):
    paths = {route.path for route in routes_fixture if route.path}

    assert "/ai/overview/best-practices/" in paths
    assert "/ai/integrations/agent-toolkit/" in paths
    assert "/ai/integrations/mcp-overview/" in paths
    assert "/ai/integrations/skills/" in paths
    assert "/ai/integrations/ai-onboarding/" not in paths
    assert "/ai-builder/overview/best-practices/" not in paths
    assert "/ai-builder/integrations/ai-onboarding/" not in paths
    assert "/ai-builder/integrations/agent-toolkit/" not in paths
    assert "/ai-builder/integrations/mcp-overview/" not in paths
    assert "/ai-builder/integrations/skills/" not in paths


def test_authentication_overview_moved_to_enterprise(routes_fixture):
    """The old authentication overview route is freed for its redirect to enterprise auth."""
    paths = {route.path for route in routes_fixture if route.path}

    assert "/authentication/authentication-overview/" not in paths
    assert "/enterprise/auth/overview/" in paths


def test_legacy_substate_redirects():
    """Legacy substate routes redirect to their State Structure replacements."""
    result = subprocess.run(
        [
            sys.executable,
            "-c",
            "from reflex_docs.reflex_docs import redirects\n"
            "print(dict(redirects)['/substates/overview/'])\n"
            "print(dict(redirects)['/substates/component-state/'])",
        ],
        cwd=Path(__file__).resolve().parents[1],
        env={**os.environ, "CI": "true"},
        capture_output=True,
        text=True,
        check=False,
        timeout=120,
    )
    assert result.returncode == 0, result.stderr[-2000:]
    assert result.stdout.splitlines()[-2:] == [
        "/state-structure/overview/",
        "/state-structure/component-state/",
    ]


def test_custom_components_routes_are_freed_for_their_redirects(routes_fixture):
    """The removed custom components pages give way to redirects to wrapping React."""
    paths = {route.path for route in routes_fixture if route.path}

    assert not {path for path in paths if path.startswith("/custom-components/")}
    assert "/wrapping-react/overview/" in paths


def test_custom_components_urls_redirect_to_wrapping_react():
    """Every removed custom components URL is registered as a redirect page."""
    result = subprocess.run(
        [
            sys.executable,
            "-c",
            "from reflex_docs.reflex_docs import app\n"
            "for route in ('custom-components', 'custom-components/overview', "
            "'custom-components/command-reference', "
            "'custom-components/prerequisites-for-publishing'):\n"
            "    page = app._unevaluated_pages[route]\n"
            "    assert '/wrapping-react/overview/' in str(page.on_load), route\n",
        ],
        cwd=Path(__file__).resolve().parents[1],
        capture_output=True,
        text=True,
        check=False,
        timeout=120,
    )
    assert result.returncode == 0, result.stderr[-2000:]


def test_unpublished_changelogs_redirect_to_the_changelog_index(routes_fixture):
    """Tooling package changelogs get no page; their old URLs reach the index."""
    paths = {route.path for route in routes_fixture if route.path}
    assert "/changelog/" in paths
    assert "/changelog/reflex-base/" in paths
    for package in ("hatch-reflex-pyi", "reflex-docgen", "reflex-release"):
        assert f"/changelog/{package}/" not in paths

    result = subprocess.run(
        [
            sys.executable,
            "-c",
            "from reflex_docs.reflex_docs import redirects\n"
            "print(sorted(r for r in redirects if r[0].startswith('/changelog/')))",
        ],
        cwd=Path(__file__).resolve().parents[1],
        # reflex-enterprise exits before the app is built when not logged in.
        env={**os.environ, "CI": "true"},
        capture_output=True,
        text=True,
        check=False,
        timeout=120,
    )
    assert result.returncode == 0, result.stderr[-2000:]
    assert result.stdout.splitlines()[-1] == str([
        ("/changelog/hatch-reflex-pyi/", "/changelog/"),
        ("/changelog/reflex-docgen/", "/changelog/"),
        ("/changelog/reflex-release/", "/changelog/"),
    ])


def test_build_with_ai_and_cloud_landing_pages_redirect_to_platform():
    """The merged Platform section replaces the Build with AI and Cloud landing
    pages and two pages folded into fuller ones; their old URLs redirect.
    """
    result = subprocess.run(
        [
            sys.executable,
            "-c",
            "from reflex_docs.reflex_docs import app, redirects\n"
            "print('platform' in app._unevaluated_pages,"
            " [r for r in redirects if r[0] in ("
            "'/overview/', '/ai/', '/ai-builder/', '/hosting/overview/',"
            " '/ai/features/security-scanner/',"
            " '/ai-builder/features/security-scanner/',"
            " '/hosting/project-members/', '/hosting/adding-members/',"
            " '/hosting/projects/')])\n",
        ],
        cwd=Path(__file__).resolve().parents[1],
        # reflex-enterprise exits before the app is built when not logged in.
        env={**os.environ, "CI": "true"},
        capture_output=True,
        text=True,
        check=False,
        timeout=120,
    )
    assert result.returncode == 0, result.stderr[-2000:]
    assert result.stdout.splitlines()[-1] == " ".join((
        "True",
        str([
            ("/overview/", "/platform/"),
            ("/ai/", "/platform/"),
            ("/ai-builder/", "/platform/"),
            ("/hosting/overview/", "/platform/"),
            ("/ai/features/security-scanner/", "/hosting/security-scan/"),
            ("/ai-builder/features/security-scanner/", "/hosting/security-scan/"),
            ("/hosting/project-members/", "/ai/organization/project-access/"),
            ("/hosting/adding-members/", "/ai/organization/project-access/"),
            ("/hosting/projects/", "/ai/organization/project-access/"),
        ]),
    ))


def test_docs_route_descriptions_fit_search_snippet_length(routes_fixture):
    """Generated docs meta descriptions should not exceed the SEO snippet cap."""
    overlong = {
        route.path: len(route.description or "")
        for route in routes_fixture
        if route.description and len(route.description) > 155
    }

    assert overlong == {}


def test_docpage_footer_keeps_page_actions_and_utilities():
    """The page footers keep page actions without duplicating site navigation."""
    from reflex_docs.components.docpage.footer import docs_site_footer
    from reflex_docs.templates.docpage.docpage import docpage_feedback

    feedback = docpage_feedback.__wrapped__(
        rx.Var.create("/test"), rx.Var.create("https://example.com/edit")
    )
    pending: list[BaseComponent] = [docs_site_footer(), feedback]
    links = []
    cookie_buttons = []
    mode_buttons = []
    while pending:
        component = pending.pop()
        pending.extend(reversed(component.children))
        if component.tag in {"Link", "a"}:
            destination = component.to if component.tag == "Link" else component.href
            labels = [
                str(child.contents).strip('"')
                for child in component.children
                if child.tag is None
            ]
            links.append((str(destination).strip('"'), labels))
        elif component.tag == "button":
            attrs = component.custom_attrs
            if "data-cookie-settings" in attrs:
                cookie_buttons.append(str(component.children[0].contents).strip('"'))
            if "aria-pressed" in attrs and "aria-label" in attrs:
                mode_buttons.append(attrs["aria-label"])

    assert links == [
        (
            "https://github.com/reflex-dev/reflex/issues/new"
            "?template=documentation.md&labels=documentation"
            "&title=Issue%20with%20https://reflex.dev/docs/test"
            "&body=Path:%20https://reflex.dev/docs/test%0A%0A",
            ["Report an issue"],
        ),
        ("https://example.com/edit", ["Edit this page"]),
        ("https://status.reflex.dev", []),
    ]
    assert cookie_buttons == ["Cookie Preferences"]
    # The color theme switch lives in the docs header.
    assert mode_buttons == []


@pytest.mark.parametrize(
    ("source", "expected"),
    [
        (
            "docs/getting_started/introduction.md",
            "https://github.com/reflex-dev/reflex/edit/main/docs/getting_started/introduction.md",
        ),
        (
            "docs/library/forms/input-ll.md",
            "https://github.com/reflex-dev/reflex/edit/main/docs/library/forms/input-ll.md",
        ),
        (
            "CHANGELOG.md",
            "https://github.com/reflex-dev/reflex/edit/main/CHANGELOG.md",
        ),
        (
            "docs/app/reflex_docs/pages/docs/env_vars.py",
            "https://github.com/reflex-dev/reflex/edit/main/docs/app/reflex_docs/pages/docs/env_vars.py",
        ),
    ],
)
def test_github_edit_url_points_at_repo_source(source: str, expected: str):
    """The footer edit link must target the actual source file of the page."""
    from reflex_docs.templates.docpage.docpage import REPO_ROOT, github_edit_url

    assert (REPO_ROOT / source).is_file()
    assert github_edit_url(str(REPO_ROOT / source)) == expected


@pytest.mark.parametrize("use_venv", [False, True])
def test_github_edit_url_omits_uneditable_sources(tmp_path, use_venv: bool):
    """Installed or external sources must not offer a misleading edit action."""
    import sys

    from reflex_docs.templates.docpage.docpage import github_edit_url

    outside = (Path(sys.prefix) if use_venv else tmp_path) / "some_package" / "page.md"

    assert github_edit_url(str(outside)) == ""


def test_github_edit_url_without_source():
    """Pages with no known source file cannot offer a file edit action."""
    from reflex_docs.templates.docpage.docpage import github_edit_url

    assert github_edit_url(None) == ""


def test_github_edit_url_supports_preview_branch(monkeypatch):
    """A preview can edit new files on its branch before they exist on main."""
    from reflex_docs.templates.docpage.docpage import REPO_ROOT, github_edit_url

    monkeypatch.setenv("DOCS_GITHUB_REF", "codex/docs-editorial-refresh")
    assert github_edit_url(str(REPO_ROOT / "docs/platform/index.md")) == (
        "https://github.com/reflex-dev/reflex/edit/codex%2Fdocs-editorial-refresh/"
        "docs/platform/index.md"
    )


@pytest.mark.parametrize(
    ("name", "source"),
    [
        ("app", "reflex/app.py"),
        ("component", "packages/reflex-base/src/reflex_base/components/component.py"),
        ("componentstate", "reflex/state.py"),
        ("config", "packages/reflex-base/src/reflex_base/config.py"),
        ("event", "packages/reflex-base/src/reflex_base/event/__init__.py"),
        ("eventhandler", "packages/reflex-base/src/reflex_base/event/__init__.py"),
        ("eventspec", "packages/reflex-base/src/reflex_base/event/__init__.py"),
        ("state", "reflex/state.py"),
        ("statemanager", "reflex/istate/manager/__init__.py"),
        ("importvar", "packages/reflex-base/src/reflex_base/utils/imports.py"),
        ("var", "packages/reflex-base/src/reflex_base/vars/base.py"),
    ],
)
def test_api_reference_edit_links_target_documented_class(routes_fixture, name, source):
    """Generated API pages edit the class whose docstrings they display."""
    from reflex_docs.templates.docpage.docpage import doc_edit_hrefs

    assert doc_edit_hrefs[f"/api-reference/{name}/"] == (
        f"https://github.com/reflex-dev/reflex/edit/main/{source}"
    )


@pytest.mark.parametrize(
    ("name", "source"),
    [
        ("login", "reflex/reflex.py"),
        ("deploy", "packages/reflex-hosting-cli/src/reflex_cli/v2/deploy.py"),
        ("apps", "packages/reflex-hosting-cli/src/reflex_cli/v2/apps.py"),
        ("providers", "packages/reflex-hosting-cli/src/reflex_cli/v2/providers.py"),
        ("projects", "packages/reflex-hosting-cli/src/reflex_cli/v2/project.py"),
        ("secrets", "packages/reflex-hosting-cli/src/reflex_cli/v2/secrets.py"),
        ("scan", "packages/reflex-hosting-cli/src/reflex_cli/v2/scan.py"),
        ("regions", "packages/reflex-hosting-cli/src/reflex_cli/v2/vmtypes_regions.py"),
        ("vmtypes", "packages/reflex-hosting-cli/src/reflex_cli/v2/vmtypes_regions.py"),
        ("config", "packages/reflex-hosting-cli/src/reflex_cli/v2/vmtypes_regions.py"),
    ],
)
def test_cloud_cli_edit_links_target_command_help(routes_fixture, name, source):
    """CLI references edit the callbacks supplying their command help."""
    from reflex_docs.templates.docpage.docpage import doc_edit_hrefs

    assert doc_edit_hrefs[f"/hosting/cli/{name}/"] == (
        f"https://github.com/reflex-dev/reflex/edit/main/{source}"
    )


def test_markdown_doc_routes_edit_their_own_source(routes_fixture):
    """Every markdown-backed route's footer edit link is its real source file."""
    import sys

    from reflex_docs.pages.docs import doc_markdown_sources
    from reflex_docs.templates.docpage.docpage import REPO_ROOT, doc_edit_hrefs

    edit_prefix = "https://github.com/reflex-dev/reflex/edit/main/"
    venv = Path(sys.prefix).resolve()
    for route, actual in doc_markdown_sources.items():
        if route.endswith("-ll"):
            # Low-level sources are served for the copy button, not as routes.
            continue
        actual_path = Path(actual).resolve()
        if not actual_path.is_relative_to(REPO_ROOT) or actual_path.is_relative_to(
            venv
        ):
            # Docs shipped inside installed packages are not editable on GitHub.
            continue
        assert doc_edit_hrefs.get(route) == (
            edit_prefix + actual_path.relative_to(REPO_ROOT).as_posix()
        ), route


def _doc_markdown_files():
    """Every markdown file that backs a docs route, as (virtual, actual) pairs."""
    from reflex_docs.pages.docs import all_docs

    return sorted(all_docs.items())


# Link strings handed to `rx.link(href=...)`, `rx.redirect(...)` and friends inside
# ```python blocks are resolved by React Router, which prepends the `/docs`
# basename. Writing `/docs/...` there produces `/docs/docs/...`, which 404s.
_ROUTER_LINK_IN_PYTHON_BLOCK = re.compile(r"[\"'](/docs/[^\"']*)[\"']")
# `python test` blocks are not rendered: their paths are expected URLs, not links.
_PYTHON_BLOCK = re.compile(
    r"^```python(?![^\n]*\btest\b)[^\n]*\n(.*?)^```", re.MULTILINE | re.DOTALL
)


def test_python_block_links_do_not_repeat_docs_basename():
    """Router links inside ```python blocks must be relative to the /docs basename.

    `rx.link(href="/docs/x")` renders a ReactRouterLink whose `to` is joined with
    the router basename, yielding `/docs/docs/x`. The href must be written `/x`.
    """
    offenders: dict[str, list[str]] = {}
    for virtual, actual in _doc_markdown_files():
        text = Path(actual).read_text(encoding="utf-8")
        bad = [
            link
            for block in _PYTHON_BLOCK.findall(text)
            for link in _ROUTER_LINK_IN_PYTHON_BLOCK.findall(block)
        ]
        if bad:
            offenders[virtual] = sorted(set(bad))

    assert offenders == {}, (
        "Router links inside ```python blocks must omit the /docs basename "
        f"(they render as /docs/docs/...): {offenders}"
    )


@pytest.mark.parametrize("frontend_path", ["", "/docs"])
@pytest.mark.parametrize(
    "asset_name", ["scaling-architecture.svg", "scaling-job-lifecycle.svg"]
)
def test_scaling_full_size_links_match_the_displayed_assets(
    monkeypatch, frontend_path, asset_name
):
    """Full-size diagram links must not add the router basename a second time."""
    docs_app = Path(__file__).resolve().parent.parent
    monkeypatch.chdir(docs_app)
    config = rx.Config(app_name="asset_links", frontend_path=frontend_path)
    monkeypatch.setattr("reflex.assets.get_config", lambda: config)
    body, _ = render_docgen_document(
        "docs/hosting/scaling.md", docs_app.parent / "hosting/scaling.md"
    )
    pending: list[BaseComponent] = [body]
    images = []
    links = []
    while pending:
        component = pending.pop()
        pending.extend(component.children)
        if component.tag == "img" and asset_name in str(getattr(component, "src", "")):
            images.append(component)
        elif component.tag in {"a", "Link"} and asset_name in str(component):
            links.append(component)

    assert len(images) == len(links) == 1
    image_url = str(getattr(images[0], "src", "")).strip('"')
    link = links[0]
    if link.tag == "Link":
        destination = str(link.to).strip('"')
        assert urlsplit(destination).path == f"/hosting/{asset_name}", (
            "React Router adds frontend_path to the destination; "
            f"an already-prefixed asset URL would repeat it: {destination}"
        )
    else:
        assert urlsplit(str(link.href).strip('"')).path == urlsplit(image_url).path
    assert urlsplit(image_url).path == f"{frontend_path}/hosting/{asset_name}"


# Router links that survive the basename check still have to name a real page.
# A path reached through `href=`, `to=` or `rx.redirect(...)` is navigation and is
# always checked. Bare path literals are checked only when their first segment is a
# real docs section, because docs code also contains paths that are not site links
# at all — API route decorators, stylesheet paths, dynamic-route patterns.
_NAVIGATION_LINK = re.compile(r"""(?:href=|to=|rx\.redirect\()\s*["'](/[^"'\s]*)["']""")
_ANY_PATH_LITERAL = re.compile(r"""["'](/[^"'\s]*)["']""")


def test_python_block_links_resolve_to_real_routes(routes_fixture):
    """Python block links must name a registered docs route or an existing asset.

    `test_doc_links.py` validates prose links off the markdown AST, which ignores
    fenced code blocks by design — so links written in ```python blocks are checked
    here instead.
    """
    known = {route.path.rstrip("/") for route in routes_fixture if route.path}
    asset_root = Path(__file__).resolve().parent.parent / "assets"
    asset_paths = {
        "/" + asset.relative_to(asset_root).as_posix()
        for asset in asset_root.rglob("*")
        if asset.is_file()
    }
    sections = {path.split("/")[1] for path in known if path.count("/") > 1}

    def is_broken(link: str, navigation: bool) -> bool:
        path = link.split("#")[0].rstrip("/")
        segments = path.split("/")
        if len(segments) < 3 or path in known or path in asset_paths:
            return False
        # A misspelled section (/enterprize/...) still has to fail, so navigation
        # is validated whatever its first segment says.
        return navigation or segments[1] in sections

    broken: dict[str, list[str]] = {}
    for virtual, actual in _doc_markdown_files():
        text = Path(actual).read_text(encoding="utf-8")
        bad = []
        for block in _PYTHON_BLOCK.findall(text):
            navigation = set(_NAVIGATION_LINK.findall(block))
            bad += [
                link
                for link in _ANY_PATH_LITERAL.findall(block)
                if is_broken(link, link in navigation)
            ]
        if bad:
            broken[virtual] = sorted(set(bad))

    assert broken == {}, f"Router links point at routes that do not exist: {broken}"


def test_docpage_footer_issue_link_names_the_public_docs_url():
    """The `Report an issue` link must report the real page URL, not the app path."""
    from reflex_docs.templates.docpage.docpage import DOCS_PROD_BASE, docpage_feedback

    rendered = str(
        docpage_feedback.__wrapped__(
            rx.Var.create("/vars/base-vars/"), rx.Var.create("https://example.com")
        ).render()
    )

    assert f"{DOCS_PROD_BASE}/vars/base-vars/" in rendered
    # The bare app-relative path would name a URL that 404s.
    assert "Issue%20with%20/vars/base-vars/" not in rendered


# Prose links are plain anchors, so they keep the /docs prefix that python-block
# links must omit.
_MARKDOWN_DOCS_LINK = re.compile(r"\]\((/docs/[^)\s#]*)")


def test_markdown_docs_links_resolve_to_real_routes(routes_fixture):
    """Every `](/docs/...)` link in the docs markdown must hit a route or a packaged asset.

    `test_doc_links.py` checks prose links far more thoroughly, off the markdown
    AST — but only against a sitemap that has to be built first, so it is marked
    `xfail(run=False)` when the sitemap is missing. `docs_tests.yml` runs pytest
    without building, and `integration_tests.yml` — the one workflow that builds
    and passes `--runxfail` — sets `paths-ignore: ["**/*.md"]`. A markdown-only PR
    therefore triggers neither. This check needs no build, so it is the one that
    runs on a docs-only change.
    """
    known = {route.path.rstrip("/") for route in routes_fixture if route.path}

    assets = Path(__file__).parents[1] / "assets/platform-guides"
    known.update(
        f"/platform-guides/{file.name}" for file in assets.iterdir() if file.is_file()
    )
    broken: dict[str, list[str]] = {}
    for virtual, actual in _doc_markdown_files():
        text = Path(actual).read_text(encoding="utf-8")
        # Links inside ```python blocks are covered by the tests above.
        prose = _PYTHON_BLOCK.sub("", text)
        bad = [
            link
            for link in _MARKDOWN_DOCS_LINK.findall(prose)
            if not link.startswith(sections.XY_DOCS_URL)
            and link.removeprefix("/docs").rstrip("/") not in known
        ]
        if bad:
            broken[virtual] = sorted(set(bad))

    assert broken == {}, f"Markdown links point at routes that do not exist: {broken}"


def test_docs_do_not_link_to_retired_demo_apps():
    """Docs must not point readers at demo deployments that no longer exist.

    These `*.reflex.run` demos were taken down; the links 404ed for readers.
    """
    retired = ("aggrid.reflex.run", "map.reflex.run", "customer-data-app.reflex.run")

    offenders: dict[str, list[str]] = {}
    for virtual, actual in _doc_markdown_files():
        text = Path(actual).read_text(encoding="utf-8")
        found = [host for host in retired if host in text]
        if found:
            offenders[virtual] = found

    assert offenders == {}, f"Docs link to retired demo apps: {offenders}"


def test_docs_titles_and_descriptions_are_unique(routes_fixture):
    """Search snippets distinguish pages in different product sections."""
    for attr in ("title", "description"):
        values = [
            (route.seo_title or route.title) if attr == "title" else route.description
            for route in routes_fixture
        ]
        duplicates = {
            value: count
            for value, count in Counter(values).items()
            if value and count > 1
        }
        assert duplicates == {}, (attr, duplicates)


def test_routes_have_specific_descriptions(routes_fixture):
    """Published pages must not fall back to the generic documentation snippet."""
    from reflex_docs.pages.docs.metadata import (
        GENERIC_DESCRIPTION_TEMPLATE,
        truncate_meta_description,
    )

    failures = [
        route.path
        for route in routes_fixture
        if route.description
        == truncate_meta_description(
            GENERIC_DESCRIPTION_TEMPLATE.format(
                subject=(route.seo_title or route.title).removesuffix(" · Reflex Docs")
            )
        )
    ]
    assert not failures, failures


@pytest.mark.parametrize(
    ("path", "expected"),
    [
        ("/library/", "Python UI Component Library · Reflex Docs"),
        (
            "/library/tables-and-data-grids/",
            "Tables And Data Grids Component Library · Reflex Docs",
        ),
        (
            "/library/tables-and-data-grids/data-table/",
            "rx.data_table: Python Data Table Component · Reflex Docs",
        ),
        (
            "/library/overlay/dialog/",
            "rx.dialog: Python Dialog Component · Reflex Docs",
        ),
        ("/library/data-display/icon/", "rx.icon: Python Icon Component · Reflex Docs"),
        (
            "/library/graphing/charts/areachart/",
            "rx.recharts.area_chart: Python Area Chart Component · Reflex Docs",
        ),
        (
            "/library/forms/select/low/",
            "rx.select: Python Select (Low Level) Component · Reflex Docs",
        ),
        (
            "/library/forms/input/low/",
            "rx.input.slot: Python Input (Low Level) Component · Reflex Docs",
        ),
        ("/library/html/text/", "Text · HTML · Library · Reflex Docs"),
        (
            "/library/dynamic-rendering/foreach/",
            "Foreach · Dynamic Rendering · Library · Reflex Docs",
        ),
    ],
)
def test_library_route_titles(routes_fixture, path, expected):
    """Published library pages carry the final title search engines see."""
    titles = {route.path: route.seo_title or route.title for route in routes_fixture}
    assert titles[path] == expected


@pytest.mark.parametrize(
    ("path", "expected"),
    [
        ("/api-reference/app/", "rx.App API Reference · Reflex Docs"),
        ("/api-reference/state/", "rx.State API Reference · Reflex Docs"),
        ("/api-reference/var/", "rx.Var API Reference · Reflex Docs"),
        ("/api-reference/eventhandler/", "rx.EventHandler API Reference · Reflex Docs"),
        ("/api-reference/eventspec/", "rx.event.EventSpec API Reference · Reflex Docs"),
        ("/api-reference/statemanager/", "StateManager API Reference · Reflex Docs"),
    ],
)
def test_api_reference_route_titles(routes_fixture, path, expected):
    """API reference titles lead with the public name users type into search."""
    titles = {route.path: route.seo_title or route.title for route in routes_fixture}
    assert titles[path] == expected


def test_api_reference_index_links_every_page(routes_fixture):
    """The API reference index describes each page of the section exactly once."""
    from reflex_docs.pages.docs.api_reference_index import API_REFERENCE_GROUPS
    from reflex_docs.pages.docs.apiref import section_order

    slugs = [slug for pages in API_REFERENCE_GROUPS.values() for slug in pages]
    assert sorted(slugs) == sorted(section_order)
    assert all(all(pages.values()) for pages in API_REFERENCE_GROUPS.values())

    routes = {route.path: route for route in routes_fixture}
    index = routes["/api-reference/"]
    assert index.title == "Python API Reference · Reflex Docs"
    (toc, _), body = index.component.__wrapped__()
    rendered = str(body)
    assert [text for _, text in toc[1:]] == [*API_REFERENCE_GROUPS, "Changelog"]
    links = re.findall(r'to:"([^"]+)"', rendered)
    assert set(links) <= set(routes)
    assert {f"/api-reference/{slug}/" for slug in slugs} <= set(links)
    assert "/changelog/" in links
    assert any(link.startswith("/changelog/upgrading/") for link in links)
