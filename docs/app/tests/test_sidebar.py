"""Tests for the docs sidebar structure and prev/next chain."""

import inspect
from pathlib import Path

import pytest


def test_mobile_navigation_auth_links_directly_to_enterprise_docs():
    """The shared mobile menu must not send readers through the legacy alias."""
    from reflex_site_shared.views.sidebar import solutions_panel

    rendered = str(solutions_panel())
    assert "/docs/enterprise/auth/overview/" in rendered
    assert "/docs/authentication/authentication-overview/" not in rendered


def test_sidebar_instances_have_separate_ids():
    """The drawer and desktop rail can coexist without duplicate IDs."""
    from reflex_docs.templates.docpage.sidebar.sidebar import sidebar

    assert [
        sidebar(url="/platform/", mobile=mobile).custom_attrs["id"]
        for mobile in (False, True)
    ] == ["sidebar-container", "mobile-sidebar-container"]


def test_sidebar_labels_keep_acronyms():
    """Spell out API tasks and keep the short URL label."""
    from reflex_docs.templates.docpage.sidebar.sidebar import sidebar_label

    assert sidebar_label("/ai/urls/") == "URLs"
    assert sidebar_label("/ai/apis/") == "Call an External API"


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


def test_scaling_state_is_last_in_state_structure():
    """Scaling State closes the State Structure sidebar section."""
    from reflex_docs.templates.docpage.sidebar.sidebar_items.learn import backend

    state_structure = next(item for item in backend if item.names == "State Structure")
    assert state_structure.children[-1].names == "Scaling State"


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
        0,
        group,
        rx.Var.create([0, 0]),
        rx.Var.create("/ai/webhooks/" if active else "/ai/files/"),
    )
    rendered = str(component)
    link = component.children[0]
    assert link.class_name == "docs-nav-row"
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
    rendered = str(
        sidebar_item_comp(0, group, rx.Var.create([0, 0]), rx.Var.create("/postgres/"))
    )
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
        0,
        SideBarItem(
            names=title,
            children=[SideBarItem(names="Overview", link="/enterprise/ag-chart/")],
        ),
        rx.Var.create([]),
        rx.Var.create("/enterprise/ag-chart/" if active else "/enterprise/testing/"),
    )
    link = component.children[0]
    label = link.children[0]
    assert label.tag == "p"
    assert link.class_name == "docs-nav-row"
    assert label.class_name == "docs-sidebar-group-label"
    css = (Path(__file__).parents[1] / "assets/docs-theme.css").read_text()
    assert "color: var(--foreground);" in _css_rule(css, ".docs-nav .docs-nav-row")
    assert _css_rule(css, ".docs-nav :is(h3, p)").splitlines()[0] == "color: inherit;"


def test_inactive_sidebar_links_are_quieter_than_the_current_page():
    """Page links use the readable secondary color until they are current."""
    css = (Path(__file__).parents[1] / "assets/docs-theme.css").read_text()
    assert "color: var(--secondary-text);" in _css_rule(
        css, ".docs-nav :is(a, summary)"
    )
    assert _css_rule(css, ".docs-nav a[aria-current]:not([aria-current='false'])") == (
        "color: var(--foreground); font-weight: 500;"
    )


def test_api_reference_groups_related_symbols():
    """The API reference section keeps related symbols adjacent."""
    from reflex_docs.templates.docpage.sidebar.sidebar_items.reference import (
        api_reference,
    )

    assert [item.names for item in api_reference] == [
        "API Reference",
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

    index, *links = [item.link for item in api_reference]
    assert index == "/api-reference/"
    assert len(links) == len(set(links)) == len(paths)


@pytest.mark.parametrize(
    ("url", "expected"),
    [
        ("/changelog/", "/changelog/"),
        ("/changelog/older/", "/changelog/"),
        ("/docs/changelog/older-3/", "/changelog/"),
        ("/changelog/reflex-base/", "/changelog/reflex-base/"),
        ("/changelog/reflex-base-older/", "/changelog/reflex-base/"),
        ("/changelog/reflex-base-older-2/", "/changelog/reflex-base/"),
        ("/library/forms/button/low/", "/library/forms/button/"),
    ],
)
def test_continued_pages_select_the_row_they_continue(url, expected):
    """Pages without a row of their own keep their place in the sidebar."""
    from reflex_docs.templates.docpage.sidebar.sidebar import normalize_url

    assert normalize_url(url) == expected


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


def test_platform_sidebar_starts_with_threads():
    """The first three steps lead into threads before app-specific guides."""
    from reflex_docs.templates.docpage.sidebar.sidebar import (
        calculate_index,
        get_prev_next,
        platform_items,
    )

    guides, integrations, admin = platform_items
    assert [group.names for group in guides.children] == [
        "Onboarding",
        "Threads",
        "Data & Context",
        "Apps",
        "Automations",
        "Deployments",
        "Observability",
        "Developer Tools",
    ]
    onboarding, threads, data, apps, automations, *_ = guides.children
    assert [group.names for group in onboarding.children] == ["Getting Started"]
    start = onboarding.children[0]
    assert [(item.names, item.link) for item in start.children] == [
        ("Platform Overview", "/platform/"),
        ("Connect Data & Context", "/platform/connect-data/"),
        ("Start Your First Thread", "/platform/first-thread/"),
        ("Onboard Your Team", "/platform/onboard-team/"),
    ]
    questions, agent = threads.children
    assert [questions.names, agent.names] == [
        "Asking Questions",
        "Working with the Agent",
    ]
    assert [item.names for item in questions.children] == [
        "How Threads Work",
        "Working with Threads",
        "Prompting Tips",
        "Attachments",
    ]
    assert [item.names for item in agent.children] == [
        "Planning",
        "Agent Tools",
        "Controls & Collaboration",
        "Schedule a Thread",
    ]
    assert [item.names for item in data.children] == [
        "Data Sources",
        "Company Context",
        "Databases",
        "Files & References",
        "APIs & Webhooks",
    ]
    assert apps.children[0].children[0].link == "/ai/overview/tutorial/"
    assert [item.names for item in integrations.children] == ["Integration Catalog"]
    assert [item.names for item in admin.children[0].children] == [
        "Organization",
        "Projects",
        "Members & Teams",
        "Identity & Provisioning",
        "Billing & Usage",
    ]
    assert [item.names for item in guides.children[-1].children] == [
        "Agent Toolkit",
        "Generations API",
        "CLI Reference",
    ]
    assert calculate_index(platform_items, "/ai/integrations/mcp-overview/") == [
        0,
        7,
        0,
        2,
    ]
    assert calculate_index(platform_items, "/ai/integrations/openai/") == [1, 0, 1, 6]
    sequence = [*start.children, *questions.children[:2]]
    for previous, item, following in zip(
        sequence, sequence[1:], sequence[2:], strict=False
    ):
        assert get_prev_next(item.link) == (previous, following)
    assert get_prev_next(agent.children[-2].link)[1] == data.children[0].children[0]
    assert (
        get_prev_next(automations.children[0].children[0].link)[1].link
        == "/ai/app-lifecycle/deploy-app/"
    )


def test_platform_sidebar_lists_every_platform_page_once():
    """Cover local Markdown, packaged integrations and generated CLI reference pages."""
    from reflex_docs.pages.docs import all_docs, cloud_cliref, doc_route_from_path
    from reflex_docs.templates.docpage.sidebar.sidebar import flat_items

    pages = {
        doc_route_from_path(path)
        for path in all_docs
        if path.startswith(("docs/ai_builder/", "docs/hosting/", "docs/platform/"))
    } | {route.path for route in cloud_cliref.pages}
    listed = [
        item.link
        for item in flat_items
        if item.link.startswith(("/ai/", "/hosting/", "/platform/"))
    ]
    assert sorted(listed) == sorted(pages)


def test_every_integration_card_is_in_the_sidebar():
    """List all integration cards once, including the separate database guide."""
    from reflex_docs.pages.integrations.integration_list import get_integration_path
    from reflex_docs.templates.docpage.sidebar.sidebar import platform_items

    data = platform_items[0].children[2]
    databases = next(item for item in data.children if item.names == "Databases")
    catalog = platform_items[1].children[0]
    assert [item.names for item in catalog.children] == [
        "Browse Integrations",
        "AI Models",
        "Authentication",
        "Data Platforms",
        "Documents & Storage",
        "Sales & CRM",
        "Email & Calendars",
        "Developer Tools",
        "Stripe",
        "Legacy Integrations",
    ]
    listed = [databases.children[0].link] + [
        child.link for item in catalog.children for child in item.children
    ]
    cards = [next(iter(card.values()))["path"] for card in get_integration_path()]
    assert sorted(listed) == sorted([*cards, "/ai/integrations/overview/"])


@pytest.mark.parametrize(
    ("url", "section"),
    [
        ("/wrapping-react/library-and-tags/", "framework"),
        ("/docs/library/forms/button/low/", "components"),
        ("/changelog/reflex-hosting-cli/", "api-reference"),
        ("/hosting/deploy-quick-start/", "platform"),
    ],
)
def test_sidebar_receives_the_route_section(url, section):
    """The sidebar picks its content from the section computed at build time."""
    from reflex_docs.templates.docpage.sidebar.sidebar import sidebar

    rendered = sidebar(url=url).children[0]
    assert str(rendered.section) == f'"{section}"'


def _category_labels(component) -> list[str]:
    """Collect sidebar category names, including those in every conditional branch.

    Args:
        component: The root of a rendered component tree.

    Returns:
        The name of each category link, in tree order.
    """
    label = getattr(component, "custom_attrs", {}).get("aria-label")
    labels = (
        [label.removeprefix("Navigate to ")]
        if label and label.startswith("Navigate to ")
        else []
    )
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
    """Both product tabs use the same category navigation."""
    import reflex as rx

    from reflex_docs.templates.docpage.sidebar.sidebar import sidebar_comp

    params = inspect.signature(sidebar_comp.__wrapped__).parameters
    args = {name: rx.Var.create([]) for name in params}
    args["url"] = rx.Var.create("/platform/")
    args["section"] = rx.Var.create("platform")

    assert _category_labels(sidebar_comp.__wrapped__(**args)) == [
        "Platform",
        "Integrations",
        "Administration",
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


def test_group_labels_outweigh_page_links():
    """Collapsible and direct-link group labels are darker than page links."""
    css = (Path(__file__).parents[1] / "assets/docs-theme.css").read_text()
    assert _css_rule(css, ".docs-nav .docs-nav-row").splitlines() == [
        "justify-content: space-between;",
        "  gap: 8px;",
        "  padding: 0;",
        "  background: none;",
        "  color: var(--foreground);",
        "  cursor: pointer;",
    ]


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
        rx.Var.create([0]),
        rx.Var("url", _var_type=str),
    )
    heading = section.children[0]
    assert str(heading.custom_attrs["aria-current"]) == aria_current
    assert heading.class_name == "docs-nav-caption"
    assert str(heading.children[0].children[0].contents) == f'"{title}"'


def test_section_rows_leave_out_the_landing_page_entry():
    """The landing page entry feeds the prev/next chain, not the section's rows."""
    import reflex as rx

    from reflex_docs.templates.docpage.sidebar.sidebar import create_sidebar_section
    from reflex_docs.templates.docpage.sidebar.sidebar_items.learn import backend

    section = create_sidebar_section(
        "State",
        "/state/overview/",
        backend,
        rx.Var.create([0]),
        rx.Var("url", _var_type=str),
    )
    assert backend[0].names == "State Overview"
    assert len(section.children[1].children) == len(backend) - 1


def test_platform_pager_stays_within_the_platform_tab():
    """The first Platform guide must not link back to a Framework recipe."""
    from reflex_docs.templates.docpage.sidebar.sidebar import flat_items, get_prev_next

    platform_pages = [
        item
        for item in flat_items
        if item.link.startswith(("/platform/", "/ai/", "/hosting/"))
    ]
    assert get_prev_next("/platform/") == (None, platform_pages[1])
    assert get_prev_next(platform_pages[-1].link) == (platform_pages[-2], None)


def test_older_releases_have_the_pager_of_their_changelog():
    """Every page that continues a changelog leads on to the same neighbors."""
    from reflex_docs.templates.docpage.sidebar.sidebar import get_prev_next

    for changelog, older in (
        ("/changelog/", "/changelog/older"),
        ("/changelog/reflex-base/", "/changelog/reflex-base-older"),
    ):
        links = get_prev_next(changelog)
        assert links != (None, None)
        for route in (f"{older}/", f"{older}-2/", f"{older}-3/"):
            assert get_prev_next(route) == links
