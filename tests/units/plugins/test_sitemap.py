"""Unit tests for the sitemap plugin."""

import datetime
import logging
from collections.abc import Callable
from pathlib import Path, PureWindowsPath
from typing import Any
from unittest.mock import MagicMock, patch

import pytest
from reflex_base.plugins.sitemap import (
    SitemapLink,
    SitemapPlugin,
    configuration_with_loc,
    generate_index_xml,
    generate_links_for_sitemap,
    generate_xml,
    sitemap_index_task,
)

import reflex as rx
from reflex.app import UnevaluatedPage


def _sitemap_warnings(caplog: pytest.LogCaptureFixture) -> list[logging.LogRecord]:
    """Return the warnings the sitemap plugin itself emitted.

    Args:
        caplog: Pytest log capture fixture.

    Returns:
        The captured warning records logged by the sitemap plugin.
    """
    return [
        record
        for record in caplog.records
        if record.name == "reflex_base.plugins.sitemap"
        and record.levelno >= logging.WARNING
    ]


def test_generate_xml_empty_links():
    """Test generate_xml with an empty list of links."""
    xml_output = generate_xml([])
    expected = """<?xml version='1.0' encoding='utf-8'?>
<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9" />"""
    assert xml_output == expected


def test_generate_xml_single_link_loc_only():
    """Test generate_xml with a single link having only loc."""
    links: list[SitemapLink] = [{"loc": "https://example.com"}]
    xml_output = generate_xml(links)
    expected = """<?xml version='1.0' encoding='utf-8'?>
<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">
  <url>
    <loc>https://example.com</loc>
  </url>
</urlset>"""
    assert xml_output == expected


def test_generate_xml_multiple_links_all_fields():
    """Test generate_xml with multiple links having all fields."""
    now = datetime.datetime(2023, 6, 13, 12, 0, 0)
    links: list[SitemapLink] = [
        {
            "loc": "https://example.com/page1",
            "lastmod": now,
            "changefreq": "daily",
            "priority": 0.8,
        },
        {
            "loc": "https://example.com/page2",
            "lastmod": datetime.datetime(2023, 1, 1, 0, 0, 0),
            "changefreq": "weekly",
            "priority": 0.5,
        },
    ]
    xml_output = generate_xml(links)
    expected = """<?xml version='1.0' encoding='utf-8'?>
<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">
  <url>
    <loc>https://example.com/page1</loc>
    <changefreq>daily</changefreq>
    <lastmod>2023-06-13T12:00:00</lastmod>
    <priority>0.8</priority>
  </url>
  <url>
    <loc>https://example.com/page2</loc>
    <changefreq>weekly</changefreq>
    <lastmod>2023-01-01T00:00:00</lastmod>
    <priority>0.5</priority>
  </url>
</urlset>"""
    assert xml_output == expected


@patch("reflex_base.config.get_config")
def test_generate_links_for_sitemap_static_routes(
    mock_get_config: MagicMock, caplog: pytest.LogCaptureFixture
):
    """Test generate_links_for_sitemap with static routes.

    Args:
        mock_get_config: Mock for the get_config function.
        caplog: Pytest log capture fixture.
    """
    mock_get_config.return_value.frontend_path = ""
    mock_get_config.return_value.frontend_url = "https://example.com"

    def mock_component():
        return rx.text("Test")

    pages = [
        UnevaluatedPage(
            component=mock_component,
            route="index",
            title=None,
            description=None,
            image="favicon.ico",
            on_load=None,
            meta=[],
            context={},
        ),
        UnevaluatedPage(
            component=mock_component,
            route="about",
            title=None,
            description=None,
            image="favicon.ico",
            on_load=None,
            meta=[],
            context={},
        ),
        UnevaluatedPage(
            component=mock_component,
            route="contact",
            title=None,
            description=None,
            image="favicon.ico",
            on_load=None,
            meta=[],
            context={"sitemap": {"priority": 0.7, "changefreq": "monthly"}},
        ),
    ]
    links = generate_links_for_sitemap(pages, trailing_slash="preserve")
    assert len(links) == 3
    assert {"loc": "https://example.com/"} in links
    assert {"loc": "https://example.com/about"} in links
    assert {
        "loc": "https://example.com/contact",
        "priority": 0.7,
        "changefreq": "monthly",
    } in links
    assert not _sitemap_warnings(caplog)


@patch("reflex_base.config.get_config")
def test_generate_links_for_sitemap_dynamic_routes(
    mock_get_config: MagicMock, caplog: pytest.LogCaptureFixture
):
    """Test generate_links_for_sitemap with dynamic routes.

    Args:
        mock_get_config: Mock for the get_config function.
        caplog: Pytest log capture fixture.
    """
    mock_get_config.return_value.frontend_path = ""
    mock_get_config.return_value.frontend_url = "https://sub.example.org"
    now = datetime.datetime(2023, 6, 13, 12, 0, 0)

    def mock_component():
        return rx.text("Test")

    pages = [
        UnevaluatedPage(
            component=mock_component,
            route="blog/[id]",
            title=None,
            description=None,
            image="favicon.ico",
            on_load=None,
            meta=[],
            context={
                "sitemap": {
                    "loc": "/custom-blog-path",
                    "lastmod": now,
                    "priority": 0.9,
                }
            },
        ),
        UnevaluatedPage(
            component=mock_component,
            route="products/[name]",
            title=None,
            description=None,
            image="favicon.ico",
            on_load=None,
            meta=[],
            context={},
        ),  # No sitemap config
        UnevaluatedPage(
            component=mock_component,
            route="user/[user_id]/profile",
            title=None,
            description=None,
            image="favicon.ico",
            on_load=None,
            meta=[],
            context={"sitemap": {"changefreq": "yearly"}},
        ),  # Has sitemap config but no loc
    ]
    links = generate_links_for_sitemap(pages, trailing_slash="preserve")
    assert len(links) == 1
    expected_link = {
        "loc": "https://sub.example.org/custom-blog-path",
        "lastmod": now,
        "priority": 0.9,
    }
    assert expected_link in links
    warnings = _sitemap_warnings(caplog)
    assert len(warnings) == 1
    assert (
        warnings[0].getMessage()
        == "Dynamic route 'user/[user_id]/profile' does not have a 'loc' in sitemap configuration. Skipping."
    )


@patch("reflex_base.config.get_config")
def test_generate_links_for_sitemap_404_route(
    mock_get_config: MagicMock, caplog: pytest.LogCaptureFixture
):
    """Test generate_links_for_sitemap with the 404 route.

    Args:
        mock_get_config: Mock for the get_config function.
        caplog: Pytest log capture fixture.
    """
    mock_get_config.return_value.frontend_path = ""
    mock_get_config.return_value.frontend_url = (
        "http://localhost:3000"  # deploy_url unset
    )

    def mock_component():
        return rx.text("404")

    pages = [
        UnevaluatedPage(
            component=mock_component,
            route="404",
            title=None,
            description=None,
            image="favicon.ico",
            on_load=None,
            meta=[],
            context={"sitemap": {"loc": "/custom-404", "priority": 0.1}},
        ),
        UnevaluatedPage(
            component=mock_component,
            route="404",
            title=None,
            description=None,
            image="favicon.ico",
            on_load=None,
            meta=[],
            context={"sitemap": {"priority": 0.2}},
        ),  # Has sitemap config but no loc
    ]
    links = generate_links_for_sitemap(pages, trailing_slash="preserve")
    assert len(links) == 1
    assert {"loc": "http://localhost:3000/custom-404", "priority": 0.1} in links
    warnings = _sitemap_warnings(caplog)
    assert len(warnings) == 1
    assert (
        warnings[0].getMessage()
        == "Route 404 '404' does not have a 'loc' in sitemap configuration. Skipping."
    )


@patch("reflex_base.config.get_config")
def test_generate_links_for_sitemap_opt_out(mock_get_config: MagicMock):
    """Test generate_links_for_sitemap with sitemap set to None.

    Args:
        mock_get_config: Mock for the get_config function.
    """
    mock_get_config.return_value.frontend_path = ""
    mock_get_config.return_value.frontend_url = (
        "http://localhost:3000"  # deploy_url unset
    )

    def mock_component():
        return rx.text("Unlisted")

    pages = [
        UnevaluatedPage(
            component=mock_component,
            route="unlisted",
            title=None,
            description=None,
            image="favicon.ico",
            on_load=None,
            meta=[],
            context={"sitemap": None},
        ),
        UnevaluatedPage(
            component=mock_component,
            route="listed",
            title=None,
            description=None,
            image="favicon.ico",
            on_load=None,
            meta=[],
            context={},
        ),
    ]
    links = generate_links_for_sitemap(pages, trailing_slash="preserve")
    assert len(links) == 1
    assert {"loc": "http://localhost:3000/listed"} in links


@patch("reflex_base.config.get_config")
def test_generate_links_for_sitemap_loc_override(mock_get_config: MagicMock):
    """Test generate_links_for_sitemap with loc override in sitemap config.

    Args:
        mock_get_config: Mock for the get_config function.
    """
    mock_get_config.return_value.frontend_path = ""
    mock_get_config.return_value.frontend_url = "http://localhost:3000"

    def mock_component():
        return rx.text("Test")

    pages = [
        UnevaluatedPage(
            component=mock_component,
            route="features",
            title=None,
            description=None,
            image="favicon.ico",
            on_load=None,
            meta=[],
            context={"sitemap": {"loc": "https://override.com/features_page"}},
        ),
        UnevaluatedPage(
            component=mock_component,
            route="pricing",
            title=None,
            description=None,
            image="favicon.ico",
            on_load=None,
            meta=[],
            context={"sitemap": {"loc": "/custom_pricing"}},
        ),
    ]
    links = generate_links_for_sitemap(pages, trailing_slash="preserve")
    assert len(links) == 2
    assert {"loc": "https://override.com/features_page"} in links
    assert {"loc": "http://localhost:3000/custom_pricing"} in links


@patch("reflex_base.config.get_config")
def test_generate_links_for_sitemap_priority_clamping(mock_get_config: MagicMock):
    """Test that priority is clamped between 0.0 and 1.0.

    Args:
        mock_get_config: Mock for the get_config function.
    """
    mock_get_config.return_value.frontend_path = ""
    mock_get_config.return_value.frontend_url = "https://example.com"

    def mock_component():
        return rx.text("Test")

    pages = [
        UnevaluatedPage(
            component=mock_component,
            route="high_prio",
            title=None,
            description=None,
            image="favicon.ico",
            on_load=None,
            meta=[],
            context={"sitemap": {"priority": 1.5}},
        ),
        UnevaluatedPage(
            component=mock_component,
            route="low_prio",
            title=None,
            description=None,
            image="favicon.ico",
            on_load=None,
            meta=[],
            context={"sitemap": {"priority": -0.5}},
        ),
        UnevaluatedPage(
            component=mock_component,
            route="valid_prio",
            title=None,
            description=None,
            image="favicon.ico",
            on_load=None,
            meta=[],
            context={"sitemap": {"priority": 0.5}},
        ),
    ]
    links = generate_links_for_sitemap(pages, trailing_slash="preserve")
    expected_links = [
        {"loc": "https://example.com/high_prio", "priority": 1.0},
        {"loc": "https://example.com/low_prio", "priority": 0.0},
        {"loc": "https://example.com/valid_prio", "priority": 0.5},
    ]
    for expected_link in expected_links:
        assert expected_link in links


@patch("reflex_base.config.get_config")
def test_generate_links_for_sitemap_no_deploy_url(mock_get_config: MagicMock):
    """Test generate_links_for_sitemap when deploy_url is not set.

    ``Config.frontend_url`` then falls back to the local frontend origin, so the
    links are still absolute.

    Args:
        mock_get_config: Mock for the get_config function.
    """
    mock_get_config.return_value.frontend_path = ""
    mock_get_config.return_value.frontend_url = "http://localhost:3000"

    def mock_component():
        return rx.text("Test")

    pages = [
        UnevaluatedPage(
            component=mock_component,
            route="home",
            title=None,
            description=None,
            image="favicon.ico",
            on_load=None,
            meta=[],
            context={"sitemap": {"loc": "/home"}},
        ),
        UnevaluatedPage(
            component=mock_component,
            route="about",
            title=None,
            description=None,
            image="favicon.ico",
            on_load=None,
            meta=[],
            context={},
        ),  # No loc, should use route
        UnevaluatedPage(
            component=mock_component,
            route="index",
            title=None,
            description=None,
            image="favicon.ico",
            on_load=None,
            meta=[],
            context={},
        ),  # Special case for index
    ]
    links = generate_links_for_sitemap(pages, trailing_slash="preserve")
    assert len(links) == 3
    expected_links = [
        {"loc": "http://localhost:3000/home"},
        {"loc": "http://localhost:3000/about"},
        {"loc": "http://localhost:3000/"},
    ]
    for expected_link in expected_links:
        assert expected_link in links


@patch("reflex_base.config.get_config")
def test_generate_links_for_sitemap_deploy_url_trailing_slash(
    mock_get_config: MagicMock,
):
    """Test generate_links_for_sitemap with deploy_url having a trailing slash.

    Args:
        mock_get_config: Mock for the get_config function.
    """
    mock_get_config.return_value.frontend_path = ""
    mock_get_config.return_value.frontend_url = "https://example.com/"

    def mock_component():
        return rx.text("Test")

    pages = [
        UnevaluatedPage(
            component=mock_component,
            route="testpage",
            title=None,
            description=None,
            image="favicon.ico",
            on_load=None,
            meta=[],
            context={},
        ),
    ]
    links = generate_links_for_sitemap(pages, trailing_slash="preserve")
    assert len(links) == 1
    assert {"loc": "https://example.com/testpage"} in links


@patch("reflex_base.config.get_config")
def test_generate_links_for_sitemap_loc_leading_slash(mock_get_config: MagicMock):
    """Test generate_links_for_sitemap with loc having a leading slash.

    Args:
        mock_get_config: Mock for the get_config function.
    """
    mock_get_config.return_value.frontend_path = ""
    mock_get_config.return_value.frontend_url = "https://example.com"

    def mock_component():
        return rx.text("Test")

    pages = [
        UnevaluatedPage(
            component=mock_component,
            route="another",
            title=None,
            description=None,
            image="favicon.ico",
            on_load=None,
            meta=[],
            context={"sitemap": {"loc": "/another"}},
        ),
    ]
    links = generate_links_for_sitemap(pages, trailing_slash="preserve")
    assert len(links) == 1
    assert {"loc": "https://example.com/another"} in links


@patch("reflex_base.config.get_config")
def test_generate_links_for_sitemap_loc_full_url(mock_get_config: MagicMock):
    """Test generate_links_for_sitemap with loc being a full URL.

    Args:
        mock_get_config: Mock for the get_config function.
    """
    mock_get_config.return_value.frontend_path = ""
    mock_get_config.return_value.frontend_url = "https://example.com"

    def mock_component():
        return rx.text("Test")

    pages = [
        UnevaluatedPage(
            component=mock_component,
            route="external",
            title=None,
            description=None,
            image="favicon.ico",
            on_load=None,
            meta=[],
            context={"sitemap": {"loc": "http://othersite.com/page"}},
        ),
    ]
    links = generate_links_for_sitemap(pages, trailing_slash="preserve")
    assert len(links) == 1
    assert {"loc": "http://othersite.com/page"} in links


@patch("reflex_base.config.get_config")
def test_generate_links_trailing_slash_always(mock_get_config: MagicMock):
    """Test that trailing_slash='always' appends a slash to all URLs.

    Args:
        mock_get_config: Mock for the get_config function.
    """
    mock_get_config.return_value.frontend_path = ""
    mock_get_config.return_value.frontend_url = "https://example.com"

    def mock_component():
        return rx.text("Test")

    pages = [
        UnevaluatedPage(
            component=mock_component,
            route="index",
            title=None,
            description=None,
            image="favicon.ico",
            on_load=None,
            meta=[],
            context={},
        ),
        UnevaluatedPage(
            component=mock_component,
            route="about",
            title=None,
            description=None,
            image="favicon.ico",
            on_load=None,
            meta=[],
            context={},
        ),
        UnevaluatedPage(
            component=mock_component,
            route="contact",
            title=None,
            description=None,
            image="favicon.ico",
            on_load=None,
            meta=[],
            context={"sitemap": {"loc": "https://override.com/contact"}},
        ),
    ]
    links = generate_links_for_sitemap(pages, trailing_slash="always")
    assert len(links) == 3
    assert {"loc": "https://example.com/"} in links
    assert {"loc": "https://example.com/about/"} in links
    assert {"loc": "https://override.com/contact/"} in links


@patch("reflex_base.config.get_config")
def test_generate_links_trailing_slash_never(mock_get_config: MagicMock):
    """Test that trailing_slash='never' strips trailing slashes from all URLs.

    Args:
        mock_get_config: Mock for the get_config function.
    """
    mock_get_config.return_value.frontend_path = ""
    mock_get_config.return_value.frontend_url = "https://example.com"

    def mock_component():
        return rx.text("Test")

    pages = [
        UnevaluatedPage(
            component=mock_component,
            route="index",
            title=None,
            description=None,
            image="favicon.ico",
            on_load=None,
            meta=[],
            context={},
        ),
        UnevaluatedPage(
            component=mock_component,
            route="about",
            title=None,
            description=None,
            image="favicon.ico",
            on_load=None,
            meta=[],
            context={},
        ),
        UnevaluatedPage(
            component=mock_component,
            route="docs",
            title=None,
            description=None,
            image="favicon.ico",
            on_load=None,
            meta=[],
            context={"sitemap": {"loc": "https://override.com/docs/"}},
        ),
    ]
    links = generate_links_for_sitemap(pages, trailing_slash="never")
    assert len(links) == 3
    # index route becomes "/" which stripped is "" — but rstrip("/") on "https://example.com/" strips the path slash
    assert {"loc": "https://example.com"} in links
    assert {"loc": "https://example.com/about"} in links
    assert {"loc": "https://override.com/docs"} in links


@patch("reflex_base.config.get_config")
def test_generate_links_trailing_slash_never_no_deploy_url_index(
    mock_get_config: MagicMock,
):
    """Test that trailing_slash='never' with no deploy_url strips the index slash.

    Args:
        mock_get_config: Mock for the get_config function.
    """
    mock_get_config.return_value.frontend_path = ""
    mock_get_config.return_value.frontend_url = "http://localhost:3000"

    def mock_component():
        return rx.text("Test")

    pages = [
        UnevaluatedPage(
            component=mock_component,
            route="index",
            title=None,
            description=None,
            image="favicon.ico",
            on_load=None,
            meta=[],
            context={},
        ),
        UnevaluatedPage(
            component=mock_component,
            route="about",
            title=None,
            description=None,
            image="favicon.ico",
            on_load=None,
            meta=[],
            context={},
        ),
    ]
    links = generate_links_for_sitemap(pages, trailing_slash="never")
    assert len(links) == 2
    assert {"loc": "http://localhost:3000"} in links
    assert {"loc": "http://localhost:3000/about"} in links


def test_configuration_with_loc_relative_index_keeps_slash():
    """Without a base URL, trailing_slash='never' must not turn '/' into ''."""
    link = configuration_with_loc(
        config={}, deploy_url=None, loc="/", trailing_slash="never"
    )
    assert link == {"loc": "/"}


@patch("reflex_base.config.get_config")
def test_generate_links_trailing_slash_preserve(mock_get_config: MagicMock):
    """Test that trailing_slash='preserve' does not modify URLs.

    Args:
        mock_get_config: Mock for the get_config function.
    """
    mock_get_config.return_value.frontend_path = ""
    mock_get_config.return_value.frontend_url = "https://example.com"

    def mock_component():
        return rx.text("Test")

    pages = [
        UnevaluatedPage(
            component=mock_component,
            route="about",
            title=None,
            description=None,
            image="favicon.ico",
            on_load=None,
            meta=[],
            context={},
        ),
        UnevaluatedPage(
            component=mock_component,
            route="docs",
            title=None,
            description=None,
            image="favicon.ico",
            on_load=None,
            meta=[],
            context={"sitemap": {"loc": "/docs/"}},
        ),
    ]
    links = generate_links_for_sitemap(pages, trailing_slash="preserve")
    assert len(links) == 2
    # No slash added to about
    assert {"loc": "https://example.com/about"} in links
    # Existing trailing slash preserved on docs
    assert {"loc": "https://example.com/docs/"} in links


@patch("reflex_base.config.get_config")
@pytest.mark.parametrize("frontend_path", ["/docs", "/guide/docs/"])
def test_default_sitemap_locations_include_frontend_path(
    mock_get_config, frontend_path
):
    """Mounted apps must advertise their public home and article URLs."""
    mock_get_config.return_value.frontend_url = "https://example.com"
    mock_get_config.return_value.frontend_path = frontend_path
    pages = [MagicMock(route=route, context={}) for route in ("index", "intro")]
    links = generate_links_for_sitemap(pages, trailing_slash="always")
    base = "https://example.com/" + frontend_path.strip("/")
    assert links == [{"loc": base + "/"}, {"loc": base + "/intro/"}]


def _pre_compile_context(
    add_save_task: Callable[..., None], unevaluated_pages: list
) -> dict[str, Any]:
    """Build the context the compiler hands a plugin's pre_compile.

    Args:
        add_save_task: Records each save task the plugin adds.
        unevaluated_pages: The app's pages.

    Returns:
        The pre_compile keyword arguments.
    """
    return {
        "add_save_task": add_save_task,
        "add_modify_task": lambda *args: None,
        "radix_themes_plugin": None,
        "unevaluated_pages": unevaluated_pages,
    }


@patch("reflex_base.config.get_config")
@pytest.mark.parametrize(
    ("frontend_path", "base"),
    [("", "https://example.com"), ("/docs/", "https://example.com/docs")],
)
def test_sitemap_plugin_writes_its_path_and_index(mock_get_config, frontend_path, base):
    """The sitemap goes to its configured path, and the index lists it before the others."""
    mock_get_config.return_value.frontend_url = "https://example.com"
    mock_get_config.return_value.frontend_path = frontend_path
    plugin = SitemapPlugin(
        path="/sitemaps/site.xml",
        index_path="sitemap.xml",
        index_sitemaps=["https://cms.example.com/sitemap.xml", "/legacy.xml"],
    )
    written = []

    plugin.pre_compile(
        **_pre_compile_context(
            lambda task, *args: written.append(task(*args)),
            [MagicMock(route="about", context={})],
        )
    )

    assert plugin.file_path == Path("public/sitemaps/site.xml")
    assert written == [
        (
            str(Path("public/sitemaps/site.xml")),
            generate_xml([{"loc": f"{base}/about"}]),
        ),
        (
            str(Path("public/sitemap.xml")),
            (
                "<?xml version='1.0' encoding='utf-8'?>\n"
                '<sitemapindex xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
                "  <sitemap>\n"
                f"    <loc>{base}/sitemaps/site.xml</loc>\n"
                "  </sitemap>\n"
                "  <sitemap>\n"
                "    <loc>https://cms.example.com/sitemap.xml</loc>\n"
                "  </sitemap>\n"
                "  <sitemap>\n"
                "    <loc>https://example.com/legacy.xml</loc>\n"
                "  </sitemap>\n"
                "</sitemapindex>"
            ),
        ),
    ]


@patch("reflex_base.config.get_config")
def test_sitemap_index_escapes_the_sitemap_path(mock_get_config):
    """The index reaches a sitemap whose file name has URL delimiters in it."""
    mock_get_config.return_value.frontend_url = "https://example.com"
    mock_get_config.return_value.frontend_path = ""

    assert sitemap_index_task(Path("public/index.xml"), "maps/site map#1.xml", []) == (
        str(Path("public/index.xml")),
        generate_index_xml(["https://example.com/maps/site%20map%231.xml"]),
    )


@patch("reflex_base.config.get_config")
def test_sitemap_plugin_lists_extra_links_after_the_pages(mock_get_config):
    """Extra links follow the pages' as given, a path made absolute against deploy_url."""
    mock_get_config.return_value.frontend_url = "https://example.com"
    mock_get_config.return_value.frontend_path = ""
    plugin = SitemapPlugin(
        trailing_slash="always",
        extra_links=[
            {"loc": "/blog/feed"},
            {
                "loc": "https://cms.example.com/news",
                "changefreq": "daily",
                "priority": 2.0,
            },
        ],
    )
    written = []

    plugin.pre_compile(
        **_pre_compile_context(
            lambda task, *args: written.append(task(*args)),
            [MagicMock(route="about", context={})],
        )
    )

    assert written == [
        (
            str(Path("public/sitemap.xml")),
            (
                "<?xml version='1.0' encoding='utf-8'?>\n"
                '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
                "  <url>\n"
                "    <loc>https://example.com/about/</loc>\n"
                "  </url>\n"
                "  <url>\n"
                "    <loc>https://example.com/blog/feed</loc>\n"
                "  </url>\n"
                "  <url>\n"
                "    <loc>https://cms.example.com/news</loc>\n"
                "    <changefreq>daily</changefreq>\n"
                "    <priority>1.0</priority>\n"
                "  </url>\n"
                "</urlset>"
            ),
        ),
    ]


def test_sitemap_plugin_defaults_to_sitemap_xml():
    """Without options the plugin writes only public/sitemap.xml."""
    plugin = SitemapPlugin()
    tasks = []

    plugin.pre_compile(
        **_pre_compile_context(lambda task, *args: tasks.append(task), [])
    )

    assert (plugin.file_path, plugin.index_path, len(tasks)) == (
        Path("public/sitemap.xml"),
        None,
        1,
    )


def test_sitemap_plugin_normalizes_paths():
    """Dot segments and repeated slashes are dropped from both paths."""
    plugin = SitemapPlugin(path="./sitemaps//site.xml", index_path="/./index.xml/")

    assert (plugin.path, plugin.index_path, plugin.file_path) == (
        "sitemaps/site.xml",
        "index.xml",
        Path("public/sitemaps/site.xml"),
    )


@pytest.mark.parametrize(
    ("kwargs", "message"),
    [
        ({"path": "/"}, "SitemapPlugin path must name a file."),
        ({"path": "./"}, "SitemapPlugin path must name a file."),
        ({"index_path": "/"}, "SitemapPlugin index_path must name a file."),
        (
            {"path": "../sitemap.xml"},
            "SitemapPlugin path must stay in the public directory, got '../sitemap.xml'.",
        ),
        (
            {"index_path": "sitemaps/../../index.xml"},
            (
                "SitemapPlugin index_path must stay in the public directory, "
                "got 'sitemaps/../../index.xml'."
            ),
        ),
        (
            {"path": "sitemaps\\..\\..\\sitemap.xml"},
            (
                "SitemapPlugin path must stay in the public directory, "
                "got 'sitemaps\\\\..\\\\..\\\\sitemap.xml'."
            ),
        ),
        (
            {"index_path": "C:/index.xml"},
            "SitemapPlugin index_path must stay in the public directory, got 'C:/index.xml'.",
        ),
        (
            {"index_sitemaps": ["https://cms.example.com/sitemap.xml"]},
            "SitemapPlugin index_sitemaps requires index_path.",
        ),
        (
            {"index_path": "/sitemap.xml"},
            (
                "SitemapPlugin index_path must name a file other than the sitemap "
                "'sitemap.xml', got 'sitemap.xml'."
            ),
        ),
        (
            {"path": "./sitemap.xml", "index_path": "sitemap.xml"},
            (
                "SitemapPlugin index_path must name a file other than the sitemap "
                "'sitemap.xml', got 'sitemap.xml'."
            ),
        ),
        (
            {"path": "/./maps/", "index_path": "maps/index.xml"},
            "SitemapPlugin cannot use 'maps' and 'maps/index.xml' as files because one is a directory of the other.",
        ),
        (
            {"path": "maps/site.xml", "index_path": "maps"},
            "SitemapPlugin cannot use 'maps/site.xml' and 'maps' as files because one is a directory of the other.",
        ),
    ],
)
def test_sitemap_plugin_rejects_paths(kwargs, message):
    """A path naming no file or leaving public, or a misconfigured index, is an error."""
    with pytest.raises(ValueError) as err:
        SitemapPlugin(**kwargs)
    assert str(err.value) == message


def test_sitemap_path_prefix_can_be_part_of_a_directory_name():
    """Only complete directory components conflict with files."""
    plugin = SitemapPlugin(path="maps", index_path="maps-other/index.xml")
    assert plugin.index_path == "maps-other/index.xml"


@pytest.mark.parametrize(
    ("index_path", "message"),
    [
        (
            "maps/index.xml",
            "SitemapPlugin cannot use 'Maps' and 'maps/index.xml' as files because one is a directory of the other.",
        ),
        (
            "maps",
            "SitemapPlugin index_path must name a file other than the sitemap 'Maps', got 'maps'.",
        ),
    ],
)
def test_windows_sitemap_conflicts(index_path, message):
    """Windows path comparisons ignore case while URLs retain their spelling."""
    with (
        patch("reflex_base.plugins.sitemap.Path", PureWindowsPath),
        pytest.raises(ValueError) as err,
    ):
        SitemapPlugin(path="Maps", index_path=index_path)
    assert str(err.value) == message
