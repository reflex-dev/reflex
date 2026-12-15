"""Tests for the docs sidebar structure and prev/next chain."""

from pathlib import Path

import pytest


def test_mobile_navigation_auth_links_directly_to_enterprise_docs():
    """The shared mobile menu must not send readers through the legacy alias."""
    from reflex_site_shared.views.sidebar import solutions_panel

    rendered = str(solutions_panel())
    assert "/docs/enterprise/auth/overview/" in rendered
    assert "/docs/authentication/authentication-overview/" not in rendered


@pytest.mark.parametrize("label", ["APIs", "URLs"])
def test_ai_integration_group_and_page_use_matching_acronyms(label):
    """Keep plural acronyms consistent between sidebar groups and their pages."""
    from reflex_docs.templates.docpage.sidebar.sidebar_items.ai import (
        get_ai_builder_integrations,
    )

    group = next(item for item in get_ai_builder_integrations() if item.names == label)
    assert [child.names for child in group.children] == [label]


def test_backend_authentication_links_to_enterprise_auth():
    """The backend Authentication entry is a cross-reference to the enterprise auth docs."""
    from reflex_docs.templates.docpage.sidebar.sidebar_items.learn import backend

    auth = next(item for item in backend if item.names == "Authentication")
    assert [child.link for child in auth.children] == ["/enterprise/auth/overview/"]
    assert all(child.exclude_from_prev_next for child in auth.children)


def test_cross_reference_excluded_from_prev_next_chain():
    """The enterprise auth overview keeps its enterprise-section footer links."""
    from reflex_docs.templates.docpage.sidebar.sidebar import flat_items, get_prev_next

    links = [item.link for item in flat_items]
    assert links.count("/enterprise/auth/overview/") == 1

    prev, next_ = get_prev_next("/enterprise/auth/overview/")
    assert prev is not None and prev.link == "/enterprise/event-handler-api/"
    assert next_ is not None and next_.link == "/enterprise/auth/secure-by-default/"


def test_upgrade_guide_leads_the_changelog_section():
    """The upgrade guides sit, newest first, in an Upgrading accordion atop the Changelog section."""
    from reflex_docs.templates.docpage.sidebar.sidebar_items.learn import learn
    from reflex_docs.templates.docpage.sidebar.sidebar_items.reference import (
        changelog_items,
    )

    upgrading = changelog_items[0]
    assert upgrading.names == "Upgrading"
    assert [(child.names, child.link) for child in upgrading.children] == [
        ("Upgrading to 0.12", "/changelog/upgrading/upgrading-to-0-12/"),
        ("Upgrading to 0.11", "/changelog/upgrading/upgrading-to-0-11/"),
        ("Upgrading to 0.10", "/changelog/upgrading/upgrading-to-0-10/"),
    ]
    assert changelog_items[1].link == "/changelog/"

    getting_started = next(item for item in learn if item.names == "Getting Started")
    assert all("Upgrading" not in child.names for child in getting_started.children)


@pytest.mark.parametrize("active", [False, True])
def test_single_page_group_is_a_direct_link(active):
    """Single-page groups navigate directly and announce the selected page."""
    import reflex as rx

    from reflex_docs.templates.docpage.sidebar.sidebar import sidebar_item_comp
    from reflex_docs.templates.docpage.sidebar.state import SideBarItem

    group = SideBarItem(
        names="Webhooks",
        children=[SideBarItem(names="Webhooks", link="/ai/webhooks/")],
    )
    component = sidebar_item_comp(
        group,
        rx.Var.create("/ai/webhooks/" if active else "/ai/files/"),
    )
    rendered = str(component)
    link = component.children[0]
    assert link.class_name == (
        "flex min-h-8 w-auto ml-[1.5rem] items-center rounded-lg py-1 pl-4 "
        "text-foreground hover:!text-foreground transition-colors "
        "[&[aria-current=page]]:bg-accent focus-visible:outline-2 "
        "focus-visible:outline-offset-2 focus-visible:outline-ring"
    )
    assert 'jsx("details"' not in rendered
    assert 'jsx("summary"' not in rendered
    assert rendered.count('"Webhooks"') == 1
    assert 'to:"/ai/webhooks/"' in rendered
    assert '"aria-current":' in rendered
    assert '"page"' in rendered and '"false"' in rendered


def test_group_with_nested_pages_remains_expandable():
    """One nested group must not hide its multiple destination pages."""
    import reflex as rx

    from reflex_docs.templates.docpage.sidebar.sidebar import sidebar_item_comp
    from reflex_docs.templates.docpage.sidebar.state import SideBarItem

    group = SideBarItem(
        names="Data",
        children=[
            SideBarItem(
                names="Databases",
                children=[
                    SideBarItem(names="Postgres", link="/postgres/"),
                    SideBarItem(names="SQLite", link="/sqlite/"),
                ],
            )
        ],
    )
    rendered = str(sidebar_item_comp(group, rx.Var.create("/postgres/")))
    assert rendered.count('jsx("details"') == 2
    assert 'href:"/postgres/"' in rendered
    assert 'href:"/sqlite/"' in rendered


@pytest.mark.parametrize("active", [False, True])
@pytest.mark.parametrize("title", ["AG Chart", "Overview", "Testing"])
def test_single_page_group_label_uses_foreground(title, active):
    """Direct-link labels must not inherit the link wrapper's muted color."""
    import reflex as rx

    from reflex_docs.templates.docpage.sidebar.sidebar import sidebar_item_comp
    from reflex_docs.templates.docpage.sidebar.state import SideBarItem

    component = sidebar_item_comp(
        SideBarItem(
            names=title,
            children=[SideBarItem(names="Overview", link="/enterprise/ag-chart/")],
        ),
        rx.Var.create("/enterprise/ag-chart/" if active else "/enterprise/testing/"),
    )
    label = component.children[0].children[0].children[0]
    assert label.tag == "p"
    classes = str(label.class_name).strip('"').split()
    assert "text-foreground" in classes
    assert "docs-sidebar-group-label" in classes


@pytest.mark.parametrize(
    ("stylesheet", "selector"),
    [
        ("docs-theme.css", ".docs-sidebar"),
        ("docs-header-theme.css", ".docs-sidebar-drawer"),
    ],
)
def test_inactive_sidebar_styles_use_foreground(stylesheet, selector):
    """Desktop and mobile theme overrides must keep inactive links readable."""
    css = (Path(__file__).parents[1] / "assets" / stylesheet).read_text()
    rule = css.split(
        f"{selector} a:where(:not([aria-current='page'], [aria-current='true'])) p {{",
        1,
    )[1].split("}", 1)[0]
    assert "color: var(--foreground)" in rule


def test_api_reference_groups_related_symbols():
    """The API reference section keeps related symbols adjacent."""
    from reflex_docs.templates.docpage.sidebar.sidebar_items.reference import (
        api_reference,
    )

    assert [item.names for item in api_reference] == [
        "App",
        "Config",
        "Environment Variables",
        "State",
        "StateManager",
        "Component",
        "ComponentState",
        "Event Triggers",
        "Special Events",
        "EventHandler",
        "EventSpec",
        "Event",
        "Var",
        "ImportVar",
        "Var System",
        "CLI",
        "Browser Storage",
        "Browser Javascript",
        "Plugins",
        "Utils",
        "Telemetry",
        "Observability",
    ]


def test_api_reference_section_order_places_every_page_once():
    """Every API reference page has exactly one explicit place in the section."""
    from reflex_docs.pages.docs import api_reference as pages
    from reflex_docs.pages.docs.apiref import section_order
    from reflex_docs.templates.docpage.sidebar.sidebar_items.reference import (
        api_reference,
    )

    paths = {route.path for route in vars(pages).values()}
    assert {f"/api-reference/{slug}/" for slug in section_order} == paths

    links = [item.link for item in api_reference]
    assert len(links) == len(set(links)) == len(paths)


def test_groups_open_for_any_descendant_of_the_initial_route():
    """Groups start open around the first route and are never closed by navigation."""
    from reflex_docs.templates.docpage.sidebar.sidebar import (
        SIDEBAR_URL,
        sidebar_item_comp,
    )
    from reflex_docs.templates.docpage.sidebar.state import SideBarItem

    group = SideBarItem(
        names="Data",
        children=[
            SideBarItem(
                names="Databases",
                children=[
                    SideBarItem(names="Postgres", link="/postgres/"),
                    SideBarItem(names="SQLite", link="/sqlite/"),
                ],
            ),
            SideBarItem(names="Files", link="/files/"),
        ],
    )
    details = sidebar_item_comp(group, SIDEBAR_URL).children[0]
    nested = details.children[1].children[1].children[0]
    assert str(details.open) == (
        '["/postgres/", "/sqlite/", "/files/"].includes(docsSidebarInitialUrl)'
    )
    assert str(nested.open) == (
        '["/postgres/", "/sqlite/"].includes(docsSidebarInitialUrl)'
    )


def test_workflow_sidebar_labels_match_page_headings():
    """Building Workflows labels spell each page the way its heading does."""
    from reflex_docs.templates.docpage.sidebar.sidebar import get_prev_next
    from reflex_docs.templates.docpage.sidebar.sidebar_items.learn import (
        get_sidebar_items_workflows,
    )

    building = next(
        item
        for item in get_sidebar_items_workflows()
        if item.names == "Building Workflows"
    )
    assert [(child.names, child.link) for child in building.children] == [
        ("Defining Workflows", "/workflows/defining-workflows/"),
        ("Steps", "/workflows/steps/"),
        ("Runs", "/workflows/runs/"),
        ("Events", "/workflows/events/"),
        ("Schedules", "/workflows/schedules/"),
        ("Fan-Out", "/workflows/fan-out/"),
        ("Concurrency", "/workflows/concurrency/"),
    ]
    _, next_ = get_prev_next("/workflows/schedules/")
    assert next_ is not None and next_.names == "Fan-Out"


def test_utility_methods_list_exception_handlers():
    """Exception Handlers is reachable from the Utility Methods group."""
    from reflex_docs.templates.docpage.sidebar.sidebar_items.learn import backend

    utility = next(item for item in backend if item.names == "Utility Methods")
    assert [(child.names, child.link) for child in utility.children] == [
        ("Router Attributes", "/utility-methods/router-attributes/"),
        ("Lifespan Tasks", "/utility-methods/lifespan-tasks/"),
        ("Exception Handlers", "/utility-methods/exception-handlers/"),
        ("Other Methods", "/utility-methods/other-methods/"),
    ]


def test_cloud_sidebar_opens_with_the_cloud_overview():
    """The Cloud overview leads the Cloud sidebar and its prev/next chain."""
    from reflex_docs.templates.docpage.sidebar.sidebar import get_prev_next
    from reflex_docs.templates.docpage.sidebar.sidebar_items.learn import hosting

    assert [(child.names, child.link) for child in hosting[0].children] == [
        ("Overview", "/hosting/overview/")
    ]
    prev, next_ = get_prev_next("/hosting/deploy-quick-start/")
    assert prev is not None
    assert (prev.alt_name_for_next_prev, prev.link) == (
        "Cloud Overview",
        "/hosting/overview/",
    )
    assert next_ is not None and next_.link == "/hosting/project-members/"


def test_integrations_are_grouped_with_legacy_cards_last():
    """Integration cards sit in category groups; superseded cards close the list."""
    from reflex_docs.templates.docpage.sidebar.sidebar_items.ai import (
        get_ai_builder_integrations,
    )

    groups = {
        item.names: [child.link.split("/")[-2] for child in item.children]
        for item in get_ai_builder_integrations()
    }
    assert groups == {
        "Overview": ["overview"],
        "AI Models": [
            "anthropic",
            "cartesia",
            "cohere",
            "gemini",
            "groq",
            "hugging-face",
            "openai",
            "perplexity",
            "replicate",
            "roboflow",
            "together",
        ],
        "Authentication": [
            "auth0",
            "clerk",
            "custom-oidc",
            "google",
            "keycloak",
            "microsoft-entra-id",
            "okta",
        ],
        "Data Infrastructure": [
            "atlan",
            "aws",
            "bigquery",
            "box",
            "clay",
            "database",
            "databricks",
            "google-docs",
            "google-drive",
            "google-sheets",
            "google-slides",
            "hubspot",
            "mongodb",
            "notion",
            "onedrive",
            "snowflake",
            "supabase",
        ],
        "Communication": [
            "circleback",
            "gmail",
            "google-calendar",
            "nooks",
            "outlook-calendar",
            "outlook-mail",
            "resend",
            "twilio",
            "zoom",
        ],
        "Developer Tools": [
            "aggrid",
            "agno",
            "github",
            "http-api",
            "jira",
            "linear",
            "lucid",
            "private-http-api",
        ],
        "Payments": ["stripe"],
        "Python Libraries": ["python-libraries"],
        "APIs": ["apis"],
        "Webhooks": ["webhooks"],
        "URLs": ["urls"],
        "Databases": ["database"],
        "Files": ["files"],
        "Images": ["images"],
        "Figma": ["figma"],
        "Legacy": ["azure-auth", "descope", "google-auth", "okta-auth"],
    }
    assert list(groups)[-1] == "Legacy"


def test_every_integration_card_is_in_the_sidebar():
    """Each integration page that has a card is listed in the Integrations sidebar."""
    from reflex_docs.pages.integrations.integration_list import get_integration_path
    from reflex_docs.templates.docpage.sidebar.sidebar_items.ai import (
        get_ai_builder_integrations,
    )

    listed = {
        child.link
        for item in get_ai_builder_integrations()
        for child in item.children
        if child.link.startswith("/ai/integrations/")
    }
    cards = {next(iter(card.values()))["path"] for card in get_integration_path()}
    assert listed == cards | {"/ai/integrations/overview/"}


@pytest.mark.parametrize(
    ("url", "section"),
    [
        ("/wrapping-react/library-and-tags/", "framework"),
        ("/docs/library/forms/button/low/", "components"),
        ("/changelog/reflex-hosting-cli/", "api-reference"),
        ("/hosting/overview/", "cloud"),
    ],
)
def test_sidebar_picks_the_route_section_on_the_client(url, section):
    """The persistent sidebar picks the section the build assigns to the route."""
    import json
    import subprocess

    import reflex as rx

    from reflex_docs import sections
    from reflex_docs.templates.docpage.sidebar.sidebar import _normalize_route_js

    route = rx.Var(_normalize_route_js(json.dumps(url)), _var_type=str).to(str)
    script = "process.stdout.write(" + str(sections.docs_section_var(route)) + ");"
    result = subprocess.run(
        ["node", "-e", script], capture_output=True, text=True, check=True
    )
    assert result.stdout == section


def _category_labels(component) -> list[str]:
    """Collect sidebar category names, including those in every conditional branch.

    Args:
        component: The root of a rendered component tree.

    Returns:
        The name of each category link, in tree order.
    """
    label = getattr(component, "custom_attrs", {}).get("aria-label")
    labels = [label.removeprefix("Navigate to ")] if label else []
    for child in (
        *getattr(component, "children", ()),
        *(
            branch
            for branch in (
                getattr(component, "comp1", None),
                getattr(component, "comp2", None),
            )
            if branch is not None
        ),
    ):
        labels.extend(_category_labels(child))
    return labels


def test_sidebar_categories_use_the_navbar_section_names():
    """No sidebar repeats a one-item Cloud category above its Cloud heading, and the
    guides' category is named Framework like its navbar tab.
    """
    from reflex_docs.templates.docpage.sidebar.sidebar import sidebar_comp

    assert _category_labels(sidebar_comp.__wrapped__()) == [
        "Build with AI",
        "AI Builder",
        "Agent Toolkit",
        "Framework",
        "Components",
        "API Reference",
        "Enterprise",
    ]


def _css_rule(css: str, selectors: str) -> str:
    """Find the declarations of the stylesheet rule with exactly these selectors.

    Args:
        css: The stylesheet source.
        selectors: The rule's complete selector list, one selector per line.

    Returns:
        The rule's declarations, stripped of surrounding whitespace.
    """
    rules = {
        head.strip(): body.strip()
        for head, sep, body in (rule.partition("{") for rule in css.split("}"))
        if sep
    }
    return rules[selectors]


@pytest.mark.parametrize(
    ("stylesheet", "selector"),
    [
        ("docs-theme.css", ".docs-sidebar"),
        ("docs-header-theme.css", ".docs-sidebar-drawer"),
    ],
)
def test_group_labels_outweigh_page_links(stylesheet, selector):
    """Collapsible and direct-link group labels are heavier than page links."""
    css = (Path(__file__).parents[1] / "assets" / stylesheet).read_text()
    assert _css_rule(css, f"{selector} p,\n{selector} h3,\n{selector} summary") == (
        "font-weight: 400;"
    )
    assert _css_rule(
        css, f"{selector} summary p,\n{selector} .docs-sidebar-group-label"
    ) == ("font-weight: 500;")


@pytest.mark.parametrize(
    ("items_name", "title", "landing", "aria_current"),
    [
        (
            "frontend",
            "User Interface",
            "/ui/overview/",
            '((url?.valueOf?.() === "/ui/overview/"?.valueOf?.()) ? "page" : "false")',
        ),
        (
            "backend",
            "State",
            "/state/overview/",
            '((url?.valueOf?.() === "/state/overview/"?.valueOf?.()) ? "page" : "false")',
        ),
        (
            "workflows",
            "Workflows",
            "/workflows/overview/",
            '((url?.valueOf?.() === "/workflows/overview/"?.valueOf?.()) ? "page" : "false")',
        ),
        (
            "learn",
            "Onboarding",
            "/getting-started/introduction/",
            '(false ? "page" : "false")',
        ),
    ],
)
def test_section_heading_is_current_only_on_a_landing_page_without_a_leaf(
    items_name, title, landing, aria_current
):
    """A section whose landing page has no leaf marks its heading as the current page.

    A landing page that also has a leaf keeps the leaf as the only current link.
    """
    import reflex as rx

    from reflex_docs.templates.docpage.sidebar.sidebar import create_sidebar_section
    from reflex_docs.templates.docpage.sidebar.sidebar_items import learn

    section = create_sidebar_section(
        title,
        landing,
        getattr(learn, items_name),
        rx.Var("url", _var_type=str),
    )
    heading = section.children[0]
    assert str(heading.custom_attrs["aria-current"]) == aria_current
    assert heading.class_name == (
        "relative mb-2 flex h-8 w-full items-center justify-start rounded-lg "
        "pl-[2.5rem] focus-visible:outline-2 focus-visible:outline-offset-2 "
        "focus-visible:outline-ring [&[aria-current=page]]:bg-accent "
        "[&[aria-current=page]]:pl-[3.5rem] [&[aria-current=page]]:before:absolute "
        "[&[aria-current=page]]:before:-bottom-1 [&[aria-current=page]]:before:-top-1 "
        "[&[aria-current=page]]:before:left-[2.5rem] [&[aria-current=page]]:before:w-px "
        "[&[aria-current=page]]:before:bg-primary-hover "
        "[&[aria-current=page]_h2]:text-foreground"
    )
    assert str(heading.children[0].children[0].children[0].contents) == f'"{title}"'


def test_section_rows_leave_out_the_landing_page_entry():
    """The landing page entry feeds the prev/next chain, not the section's rows."""
    import reflex as rx

    from reflex_docs.templates.docpage.sidebar.sidebar import create_sidebar_section
    from reflex_docs.templates.docpage.sidebar.sidebar_items.learn import backend

    section = create_sidebar_section(
        "State",
        "/state/overview/",
        backend,
        rx.Var("url", _var_type=str),
    )
    assert backend[0].names == "State Overview"
    assert len(section.children[1].children) == len(backend) - 1
