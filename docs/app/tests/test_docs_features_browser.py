"""Browser regressions for imported docs features; set REFLEX_DOCS_PREVIEW_URL."""

import os
import re
from pathlib import Path
from urllib.parse import quote

import pytest
from playwright.sync_api import Page, expect

PREVIEW_URL = os.environ.get("REFLEX_DOCS_PREVIEW_URL", "")
pytestmark = pytest.mark.skipif(
    not PREVIEW_URL, reason="Requires a running docs preview"
)


@pytest.mark.parametrize("width", [320, 390, 500, 768, 1440])
@pytest.mark.parametrize("color_mode", ["light", "dark"])
def test_context_menu_callout_title_has_room_for_code_chips(
    page: Page, width: int, color_mode: str
):
    """Wrapped callout lines clear code chips and keep the disclosure usable."""
    page.set_viewport_size({"width": width, "height": 1000})
    page.add_init_script(f"localStorage.setItem('theme', '{color_mode}')")
    page.goto(
        f"{PREVIEW_URL}/docs/library/overlay/context-menu/", wait_until="networkidle"
    )
    expect(page.locator("html")).to_have_class(re.compile(rf"\b{color_mode}\b"))
    callout = page.locator(".docs-callout").filter(has_text="DIRECT child")
    trigger = callout.get_by_role("button", name=re.compile("DIRECT child"))
    page.evaluate("document.fonts.ready")
    trigger.scroll_into_view_if_needed()
    expect(trigger).to_have_attribute("aria-expanded", "false")
    padding = "24px" if width >= 480 else "16px"
    item = callout.locator(".AccordionItem")
    for side in ("top", "right", "bottom", "left"):
        expect(item).to_have_css(f"padding-{side}", padding)
    geometry = trigger.evaluate("""el => {
        const chips = [...el.querySelectorAll('code')];
        const rects = chips.flatMap(chip => [...chip.getClientRects()]);
        const title = chips[0].parentElement;
        const bounds = title.getBoundingClientRect();
        const lineHeight = parseFloat(getComputedStyle(title).lineHeight);
        return {
            lineHeight,
            titleHeight: bounds.height,
            iconsAlignWithFirstLine: [...el.querySelectorAll('svg')].every(icon => {
                const rect = icon.getBoundingClientRect();
                return rect.top >= bounds.top && rect.bottom <= bounds.top + lineHeight + 1;
            }),
            chipHeight: Math.max(...rects.map(rect => rect.height)),
            fits: rects.every(rect => {
                const bounds = el.getBoundingClientRect();
                return rect.left >= bounds.left && rect.right <= bounds.right;
            }),
        };
    }""")
    assert geometry["lineHeight"] >= geometry["chipHeight"] + 2
    assert geometry["fits"]
    assert geometry["iconsAlignWithFirstLine"]
    if width >= 500:
        assert geometry["titleHeight"] <= geometry["lineHeight"] * 2 + 1
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    trigger.focus()
    page.keyboard.press("Enter")
    expect(trigger).to_have_attribute("aria-expanded", "true")
    expect(
        callout.get_by_text("The code below for example is not allowed:")
    ).to_be_visible()
    page.keyboard.press("Enter")
    expect(trigger).to_have_attribute("aria-expanded", "false")


@pytest.mark.parametrize("width", [390, 1440])
def test_ag_chart_loads_without_visiting_ag_grid(page: Page, width: int):
    """A direct visit renders the standalone chart on mobile and desktop."""
    errors = []
    page.on("pageerror", lambda error: errors.append(str(error)))
    page.set_viewport_size({"width": width, "height": 1000})
    page.goto(f"{PREVIEW_URL}/docs/enterprise/ag-chart/", wait_until="domcontentloaded")
    chart = page.locator(".docs-demo-preview canvas").first
    expect(chart).to_be_visible()
    # Keep collecting script errors through load, even if the canvas appeared early.
    page.wait_for_load_state("load", timeout=60_000)
    expect(page.get_by_text("Application Error", exact=False)).to_have_count(0)
    assert not errors


@pytest.mark.parametrize("width", [390, 768, 1440])
def test_docs_reading_typography_is_consistent(page: Page, width: int):
    """Editorial type is consistent without overriding live-example headings."""
    page.set_viewport_size({"width": width, "height": 1000})
    page.goto(f"{PREVIEW_URL}/docs/getting-started/introduction/")
    paragraph = (
        page.locator("p").filter(has_text="State holds the app's mutable data").first
    )
    expect(paragraph).to_have_css("font-family", re.compile(r"^Geist(?:,|$)"))
    expect(paragraph).to_have_css("font-weight", "400")
    guide_color = paragraph.evaluate("""el => {
        const sample = document.createElement("span");
        sample.style.color = "color-mix(in srgb, var(--foreground) 72%, var(--background))";
        el.append(sample);
        const color = getComputedStyle(sample).color;
        sample.remove();
        return color;
    }""")
    expect(paragraph).to_have_css("color", guide_color)
    link = paragraph.locator("a").first
    for property_name in ("font-size", "font-weight", "line-height", "letter-spacing"):
        expected = link.evaluate(
            "(el, name) => getComputedStyle(el.parentElement).getPropertyValue(name)",
            property_name,
        )
        expect(link).to_have_css(property_name, expected)
    heading_size = "30px" if width >= 640 else "26px"
    heading = page.get_by_role("heading", name="Goals", exact=True)
    expect(heading).to_have_css("font-size", "24px")
    expect(heading).to_have_css("font-family", re.compile(r"^Geist(?:,|$)"))
    expect(heading).to_have_css("font-weight", "500")
    live_heading = (
        page
        .get_by_role("button", name="Increment", exact=True)
        .locator("..")
        .get_by_role("heading")
    )
    expect(live_heading).to_have_css("font-weight", "700")
    page.goto(f"{PREVIEW_URL}/docs/api-reference/app/")
    expect(page.get_by_role("heading", name="Fields", exact=True)).to_have_css(
        "font-size", heading_size
    )
    if width >= 1024:
        action = page.get_by_role("link", name="Report an issue", exact=True)
        expect(action).to_have_css("border-radius", "8px")
        expect(action).to_have_css("font-weight", "525")
        expect(action).to_have_css("font-family", re.compile(r"^Geist(?:,|$)"))


def test_sidebar_labels_match_reading_text_color(page: Page):
    """Sidebar navigation uses foreground while section captions recede."""
    page.set_viewport_size({"width": 1440, "height": 1000})
    page.goto(f"{PREVIEW_URL}/docs/getting-started/introduction/")
    expect(
        page.get_by_role("link", name="Navigate to Components").locator("h3")
    ).to_have_css("color", "rgb(10, 10, 10)")
    expect(page.locator("summary").filter(has_text="Getting Started")).to_have_css(
        "color", "rgb(10, 10, 10)"
    )
    expect(
        page.get_by_role("link", name="Installation", exact=True).locator("p")
    ).to_have_css("color", "rgb(10, 10, 10)")
    expect(page.get_by_role("heading", name="Onboarding", exact=True)).to_have_css(
        "color", "rgb(107, 107, 107)"
    )


@pytest.mark.parametrize("width", [390, 1440])
def test_enterprise_sidebar_links_match_group_color(page: Page, width: int):
    """Inactive links match group labels in the desktop sidebar and mobile drawer."""
    page.set_viewport_size({"width": width, "height": 1000})
    page.goto(f"{PREVIEW_URL}/docs/enterprise/testing/")
    if width < 1024:
        page.get_by_role("button", name="Open documentation navigation").click()
        sidebar = page.get_by_role("dialog")
    else:
        sidebar = page.locator(".docs-sidebar")
    expect(sidebar).to_be_visible()
    grid_label = sidebar.get_by_text("AG Grid", exact=True)
    expect(grid_label).to_have_css("color", "rgb(10, 10, 10)")
    grid_label.click()
    for href in (
        "/docs/enterprise/overview/",
        "/docs/enterprise/ag-grid/",
        "/docs/enterprise/ag-chart/",
    ):
        label = sidebar.locator(f'a[href="{href}"] p')
        expect(label).to_be_visible()
        expect(label).to_have_css("color", "rgb(10, 10, 10)")


@pytest.mark.parametrize(
    ("path", "source"),
    [
        ("/getting-started/introduction/", "docs/getting_started/introduction.md"),
        ("/getting-started/installation/", "docs/getting_started/installation.md"),
        ("/library/data-display/avatar/", "docs/library/data-display/avatar.md"),
        ("/library/", "docs/app/reflex_docs/pages/docs/library.py"),
        ("/api-reference/app/", "reflex/app.py"),
        ("/api-reference/config/", "packages/reflex-base/src/reflex_base/config.py"),
        (
            "/hosting/cli/deploy/",
            "packages/reflex-hosting-cli/src/reflex_cli/v2/deploy.py",
        ),
        ("/hosting/cli/apps/", "packages/reflex-hosting-cli/src/reflex_cli/v2/apps.py"),
        ("/platform/", "docs/platform/index.md"),
        ("/ai/overview/best-practices/", "docs/ai_builder/overview/best_practices.md"),
        ("/enterprise/components/", "docs/enterprise/components.md"),
        ("/changelog/", "CHANGELOG.md"),
    ],
)
def test_edit_page_navigates_to_source(page: Page, path: str, source: str):
    """Footer actions navigate to the exact source without the docs basename."""
    ref = quote(os.environ.get("DOCS_GITHUB_REF") or "main", safe="")
    expected = f"https://github.com/reflex-dev/reflex/edit/{ref}/{source}"
    page.set_viewport_size({"width": 1440, "height": 1000})
    page.goto(f"{PREVIEW_URL}/docs{path}")
    edit = page.get_by_role("link", name="Edit this page", exact=True)
    expect(edit).to_have_attribute("href", expected)
    # Verify browser navigation without depending on GitHub login or rate limits.
    page.route("https://github.com/**", lambda route: route.fulfill(body="GitHub"))
    edit.click()
    expect(page).to_have_url(expected)


def test_packaged_changelog_has_no_misleading_edit_link(page: Page):
    """An installed changelog without public source retains its issue action."""
    page.set_viewport_size({"width": 1440, "height": 1000})
    page.goto(f"{PREVIEW_URL}/docs/changelog/reflex-enterprise/")
    expect(
        page.get_by_role("heading", name="reflex-enterprise Changelog", exact=True)
    ).to_be_visible()
    expect(page.get_by_role("link", name="Edit this page", exact=True)).to_have_count(0)
    expect(page.get_by_role("link", name="Report an issue", exact=True)).to_have_count(
        1
    )


def test_agent_file_links_respect_docs_mount(page: Page):
    """The router adds the docs prefix exactly once to agent-file links."""
    page.goto(f"{PREVIEW_URL}/docs/getting-started/introduction/")
    expect(page.locator('a[href="/docs/llms.txt"]')).to_have_count(1)
    page.get_by_role("button", name="Copy page options").click()
    link = page.get_by_role("link", name="llms-full.txt", exact=False)
    expect(link).to_have_attribute("href", "/docs/llms-full.txt")
    response = page.request.get(f"{PREVIEW_URL}/docs/llms-full.txt")
    assert response.status == 200
    assert "# Reflex Documentation" in response.text()


@pytest.mark.parametrize("width", [375, 1440])
def test_platform_overview_choices_and_landing_actions(page: Page, width: int):
    """Both homepage actions and the Platform overview's build choices navigate
    using one docs prefix.
    """
    page.set_viewport_size({"width": width, "height": 1000})
    page.goto(f"{PREVIEW_URL}/docs/")
    page.locator(".docs-hero").get_by_role("link", name="Platform", exact=True).click()
    expect(page).to_have_url(f"{PREVIEW_URL}/docs/platform/")
    for label, destination in (
        ("Connect your data and company context", "/docs/platform/connect-data/"),
        ("Start your first thread", "/docs/platform/first-thread/"),
        ("Onboard your team", "/docs/platform/onboard-team/"),
        ("Threads", "/docs/ai/overview/what-is-reflex-build/"),
        ("Data & Context", "/docs/ai/features/integration-shortcut/"),
        ("Apps", "/docs/ai/overview/tutorial/"),
        ("Automations", "/docs/ai/features/workflows/"),
        ("Deployments", "/docs/ai/app-lifecycle/deploy-app/"),
        ("Administration", "/docs/ai/organization/overview/"),
    ):
        page.goto(f"{PREVIEW_URL}/docs/platform/")
        choice = page.locator("main article").get_by_role(
            "link", name=label, exact=True
        )
        expect(choice).to_have_attribute("href", destination)
        choice.focus()
        page.keyboard.press("Enter")
        expect(page).to_have_url(f"{PREVIEW_URL}{destination}")
    page.goto(f"{PREVIEW_URL}/docs/")
    page.get_by_role("link", name="Python Framework", exact=True).click()
    expect(page).to_have_url(f"{PREVIEW_URL}/docs/getting-started/introduction/")


def test_integration_cards_have_single_link_and_hydrate(page: Page):
    """Cards avoid nested interactive markup and keep their filter working."""
    errors = []
    page.on("pageerror", lambda error: errors.append(str(error)))
    page.goto(f"{PREVIEW_URL}/docs/ai/integrations/overview/", wait_until="networkidle")
    cards = page.locator("a.group").filter(has_text="Learn more")
    total = cards.count()
    assert total > 0
    expect(cards.locator("a, button")).to_have_count(0)
    page.get_by_role("button", name="Authentication", exact=True).click()
    expect(cards.filter(visible=True)).not_to_have_count(total)
    assert not errors


@pytest.mark.parametrize("width", [375, 1440])
def test_treemap_preview_loads_with_reserved_space(page: Page, width: int):
    """Bundled preview artwork loads inside a stable aspect-ratio card."""
    page.set_viewport_size({"width": width, "height": 1000})
    page.goto(f"{PREVIEW_URL}/docs/library/graphing/charts/")
    image = page.locator('img[src*="/charts/light/treemap.svg"]')
    image.scroll_into_view_if_needed()
    expect(image).to_be_visible()
    page.wait_for_function(
        "[...document.images].some(el => el.src.includes('/charts/light/treemap.svg') && el.complete && el.naturalWidth > 0)"
    )
    assert (
        image.locator("..").evaluate("el => getComputedStyle(el).aspectRatio")
        == "320 / 232"
    )


@pytest.mark.parametrize("width", [1024, 1440])
def test_platform_overview_keeps_desktop_content_gutters(page: Page, width: int):
    """The Platform overview's article keeps its gutter beside the sidebar."""
    page.set_viewport_size({"width": width, "height": 1000})
    page.goto(f"{PREVIEW_URL}/docs/platform/")
    article = page.locator("main article")
    expect(article).to_be_visible()
    padding = article.locator("../..").evaluate(
        "element => parseFloat(getComputedStyle(element).paddingLeft)"
    )
    assert padding >= 32
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")


def test_platform_sidebar_uses_framework_layout(page: Page):
    """Both tabs share category icons, section headings, groups and selected leaves."""
    page.set_viewport_size({"width": 1440, "height": 1000})
    sidebar = page.locator("#sidebar-container")
    layouts = []
    for path, count in (("getting-started/introduction", 4), ("platform", 3)):
        page.goto(f"{PREVIEW_URL}/docs/{path}/")
        expect(sidebar.locator("h3")).to_have_count(count)
        expect(sidebar.locator("a[aria-label] svg")).to_have_count(count)
        expect(sidebar.locator("details[open] > summary")).to_have_text(
            "Getting Started"
        )
        layouts.append(
            sidebar.evaluate("""el => ["h3", "h2", "summary", 'a[aria-current="page"] p'].map(selector => {
            const item = el.querySelector(selector);
            const bounds = item.getBoundingClientRect();
            const style = getComputedStyle(item);
            return [bounds.left, bounds.height, style.fontSize, style.fontWeight, style.color];
        })""")
        )
    assert layouts[0] == layouts[1]
    expect(sidebar.locator("h3")).to_have_text([
        "Platform",
        "Integrations",
        "Administration",
    ])
    expect(sidebar.locator("h2").last).to_have_text("Developer Tools")
    expect(sidebar.locator("details[open] a")).to_have_text([
        "Platform Overview",
        "Connect Data & Context",
        "Start Your First Thread",
        "Onboard Your Team",
    ])
    expect(sidebar.get_by_role("heading", name="Threads", exact=True)).to_be_visible()
    sidebar.get_by_text("Asking Questions", exact=True).click()
    sidebar.get_by_role("link", name="Working with Threads").click()
    expect(page).to_have_url(f"{PREVIEW_URL}/docs/ai/features/apps-and-threads/")
    expect(sidebar.locator('a[aria-current="page"]')).to_have_text(
        "Working with Threads"
    )


@pytest.mark.parametrize("width", [375, 1440])
@pytest.mark.parametrize(
    ("route", "category", "group", "guide"),
    [
        ("ai/integrations/openai", "Integrations", "AI Models", "OpenAI"),
        (
            "ai/integrations/mcp-overview",
            "Platform",
            "Agent Toolkit",
            "Reflex MCP Overview",
        ),
    ],
)
def test_platform_sidebar_opens_nested_guides(
    page: Page, width: int, route: str, category: str, group: str, guide: str
):
    """A deep link opens the right category and group in both layouts."""
    page.set_viewport_size({"width": width, "height": 1000})
    page.goto(f"{PREVIEW_URL}/docs/{route}/")
    if width < 1024:
        page.get_by_role("button", name="Open documentation navigation").click()
        nav = page.get_by_role("dialog")
    else:
        nav = page.locator("#sidebar-container")
    expect(nav.locator('a[aria-current="true"]')).to_have_text(category)
    expect(nav.locator("details[open] > summary")).to_have_text([group])
    expect(nav.locator('a[aria-current="page"]')).to_have_text(guide)
    current = nav.locator('a[aria-current="page"]')
    expect(current).to_be_in_viewport()
    if width < 1024:
        page.keyboard.press("Escape")
        expect(nav).to_be_hidden()
        page.get_by_role("button", name="Open documentation navigation").click()
        expect(current).to_be_in_viewport()


def test_platform_sidebar_automation_shortcuts(page: Page):
    """Every shortcut has a matching heading on the automations page."""
    page.set_viewport_size({"width": 1440, "height": 1000})
    page.goto(f"{PREVIEW_URL}/docs/ai/features/workflows/")
    nav = page.locator("#sidebar-container")
    expect(nav.get_by_role("heading", name="Automations", exact=True)).to_be_visible()
    expect(nav.locator('a[aria-current="page"]')).to_have_text("Automation Overview")
    expect(page.locator("article h1")).to_have_text("Automations and Triggers")
    links = nav.locator('a[href*="#"]')
    expect(links).to_have_count(10)
    assert (
        links.evaluate_all("""els => els.filter(link =>
        !document.getElementById(link.hash.slice(1))).map(link => link.hash)""")
        == []
    )
    nav.get_by_text("Monitor Automations", exact=True).click()
    nav.get_by_role("link", name="Retries", exact=True).click()
    expect(page).to_have_url(f"{PREVIEW_URL}/docs/ai/features/workflows/#retries")
    expect(page.locator("#retries")).to_be_in_viewport()


def test_sidebar_offsets_follow_navbar_and_announcement(page: Page):
    """The sidebar begins below the navbar with and without the announcement."""
    page.set_viewport_size({"width": 1440, "height": 1000})
    page.goto(f"{PREVIEW_URL}/docs/platform/")
    sidebar = page.locator(".docs-sidebar")
    expect(sidebar).to_be_visible()
    for dismiss in (False, True):
        if dismiss:
            page.get_by_role("button", name="Dismiss announcement").click()
            expect(
                page.get_by_role("button", name="Dismiss announcement")
            ).to_have_count(0)
        header_bottom = page.locator("header").evaluate(
            "element => element.getBoundingClientRect().bottom"
        )
        expect(sidebar).to_have_css("top", f"{header_bottom:g}px")
        sidebar_top = sidebar.evaluate(
            "element => parseFloat(getComputedStyle(element).top)"
        )
        height = sidebar.evaluate("element => element.getBoundingClientRect().height")
        assert abs(height + sidebar_top - 1000) <= 1


@pytest.mark.parametrize("width", [375, 1440])
def test_sidebar_announces_current_page(page: Page, width: int):
    """Only the current leaf is announced as the current page."""
    page.set_viewport_size({"width": width, "height": 1000})
    page.goto(f"{PREVIEW_URL}/docs/getting-started/installation/")
    if width < 1024:
        page.get_by_role("button", name="Open documentation navigation").click()
        sidebar = page.get_by_role("dialog")
    else:
        sidebar = page.locator(".docs-sidebar")
    expect(
        sidebar.get_by_role("link", name="Installation", exact=True)
    ).to_have_attribute("aria-current", "page")
    expect(sidebar.locator('a[aria-current="page"]')).to_have_count(1)
    expect(
        sidebar.get_by_role("link", name="Introduction", exact=True)
    ).not_to_have_attribute("aria-current", "page")


def test_single_page_sidebar_links_keep_neutral_hover_color(page: Page):
    """Direct sidebar links must not inherit the old purple anchor hover color."""
    page.set_viewport_size({"width": 1440, "height": 1000})
    page.goto(
        f"{PREVIEW_URL}/docs/ai/integrations/stripe/", wait_until="domcontentloaded"
    )
    page.add_style_tag(content="* { transition: none !important; }")
    sidebar = page.locator("#sidebar-container")
    for label in ("Stripe", "Browse Integrations"):
        link = sidebar.get_by_role("link", name=label, exact=True)
        link.hover()
        expect(link.locator("p")).to_have_css("color", "rgb(10, 10, 10)")


@pytest.mark.parametrize("width", [390, 1440])
def test_single_page_sidebar_link_has_selected_background(page: Page, width: int):
    """The active direct link has a neutral highlight that follows navigation."""
    page.set_viewport_size({"width": width, "height": 1000})
    page.emulate_media(color_scheme="light")
    page.goto(f"{PREVIEW_URL}/docs/ai/integrations/stripe/")
    if width < 1024:
        page.get_by_role("button", name="Open documentation navigation").click()
        sidebar = page.get_by_role("dialog")
    else:
        sidebar = page.locator("#sidebar-container")
    selected = sidebar.get_by_role("link", name="Stripe", exact=True)
    expect(selected).to_have_attribute("aria-current", "page")
    expect(selected).to_have_css("background-color", "rgb(245, 245, 245)")
    expect(selected.locator("p")).to_have_css("color", "rgb(10, 10, 10)")
    inactive = sidebar.get_by_role("link", name="Browse Integrations", exact=True)
    expect(inactive).to_have_css("background-color", "rgba(0, 0, 0, 0)")
    inactive.click()
    if width < 1024:
        page.get_by_role("button", name="Open documentation navigation").click()
    expect(
        sidebar.get_by_role("link", name="Browse Integrations", exact=True)
    ).to_have_css("background-color", "rgb(245, 245, 245)")
    expect(sidebar.get_by_role("link", name="Stripe", exact=True)).to_have_css(
        "background-color", "rgba(0, 0, 0, 0)"
    )


def test_sidebar_click_preserves_scroll_position(page: Page):
    """Selecting a visible page must not recenter the scrollable sidebar."""
    page.set_viewport_size({"width": 1440, "height": 1000})
    page.goto(f"{PREVIEW_URL}/docs/platform/", wait_until="networkidle")
    sidebar = page.locator("#sidebar-container")
    target = sidebar.get_by_role("link", name="Start Your First Thread", exact=True)
    # Bring the link into view as a reader would, so the click itself needs no
    # scrolling; how far down it sits depends on the sections above it.
    target.scroll_into_view_if_needed()
    before = target.evaluate(
        """el => el.closest('[class*="overflow-y-scroll"]').scrollTop"""
    )
    target.click()
    expect(target).to_have_attribute("aria-current", "page")
    target.evaluate("""el => new Promise(resolve => {
        const scroller = el.closest('[class*="overflow-y-scroll"]');
        let previous = scroller.scrollTop;
        let stableFrames = 0;
        function check() {
            const current = scroller.scrollTop;
            stableFrames = current === previous ? stableFrames + 1 : 0;
            previous = current;
            if (stableFrames >= 3) resolve();
            else requestAnimationFrame(check);
        }
        requestAnimationFrame(check);
    })""")
    after = target.evaluate(
        "el => el.closest('[class*=\"overflow-y-scroll\"]').scrollTop"
    )
    assert abs(after - before) <= 1


def test_sidebar_persists_across_navigation(page: Page):
    """Navigating keeps the same sidebar element, its scroll offset and open groups."""
    page.set_viewport_size({"width": 1440, "height": 700})
    page.goto(f"{PREVIEW_URL}/docs/changelog/reflex-components-dataeditor/")
    sidebar = page.locator(".docs-sidebar-scroll")
    target = sidebar.locator(
        'a[href="/docs/changelog/reflex-components-react-player/"]'
    )
    expect(target).to_be_visible()
    # Scroll the target into view ourselves so the click needs no scrolling.
    target.scroll_into_view_if_needed()
    scroll_top = sidebar.evaluate("""el => {
        el.dataset.persisted = "yes";
        return el.scrollTop;
    }""")
    assert scroll_top > 0
    target.click()
    expect(page).to_have_url(
        f"{PREVIEW_URL}/docs/changelog/reflex-components-react-player/"
    )
    expect(target).to_have_attribute("aria-current", "page")
    assert sidebar.evaluate("el => [el.dataset.persisted, el.scrollTop]") == [
        "yes",
        scroll_top,
    ]


def test_sidebar_reveals_current_page_when_it_becomes_visible(page: Page):
    """A sidebar that mounted hidden scrolls to the current page once shown.

    Regression test: below the desktop breakpoint the sidebar is hidden, so its
    route effect had nothing to measure, and widening the window left the
    current page out of view.
    """
    page.set_viewport_size({"width": 800, "height": 700})
    page.goto(
        f"{PREVIEW_URL}/docs/changelog/reflex-components-react-player/",
        wait_until="networkidle",
    )
    current = page.locator('#sidebar-container a[aria-current="page"]')
    expect(current).to_be_hidden()
    page.set_viewport_size({"width": 1440, "height": 700})
    expect(current).to_be_in_viewport()


def test_hand_opened_sidebar_group_survives_navigation(page: Page):
    """A group the reader expanded stays open after visiting and leaving it."""
    page.set_viewport_size({"width": 1440, "height": 1000})
    page.goto(f"{PREVIEW_URL}/docs/getting-started/introduction/")
    sidebar = page.locator(".docs-sidebar-scroll")
    tutorials = sidebar.locator("details").filter(
        has=page.locator("summary", has_text="Tutorials")
    )
    expect(tutorials).not_to_have_attribute("open", "")
    tutorials.locator("summary").click()
    expect(tutorials).to_have_attribute("open", "")
    tutorial = tutorials.locator('a[href="/docs/getting-started/dashboard-tutorial/"]')
    tutorial.click()
    expect(tutorial).to_have_attribute("aria-current", "page")
    introduction = sidebar.get_by_role("link", name="Introduction", exact=True)
    introduction.click()
    expect(introduction).to_have_attribute("aria-current", "page")
    expect(tutorials).to_have_attribute("open", "")


def test_long_active_sidebar_label_stays_on_one_line(page: Page):
    """A long selected label truncates instead of wrapping past its highlight."""
    page.set_viewport_size({"width": 1440, "height": 1000})
    page.goto(f"{PREVIEW_URL}/docs/changelog/reflex-components-react-player/")
    label = page.locator(
        '.docs-sidebar a[aria-current="page"] p',
        has_text="reflex-components-react-player",
    )
    expect(label).to_be_visible()
    expect(label).to_have_css("white-space", "nowrap")
    expect(label).to_have_css("text-overflow", "ellipsis")
    expect(label).to_have_attribute("title", "reflex-components-react-player")
    assert label.evaluate("el => el.getBoundingClientRect().height") == 24


def test_unknown_route_serves_docs_recovery_page(page: Page):
    """Unknown URLs render the registered docs recovery page and stay unindexed."""
    page.goto(f"{PREVIEW_URL}/docs/not-a-real-docs-page/")
    expect(
        page.get_by_role("heading", name="Page not found", exact=True)
    ).to_be_visible()
    expect(page.get_by_role("link", name="Back to docs", exact=True)).to_have_attribute(
        "href", "/docs/"
    )
    expect(page.locator('meta[name="robots"]')).to_have_attribute("content", "noindex")


@pytest.mark.parametrize(
    "path",
    [
        "library/graphing/general/legend",
        "library/graphing/general/axis",
        "library/graphing/charts/areachart",
        "library/graphing/charts/barchart",
        "library/graphing/charts/linechart",
        "library/graphing/charts/radarchart",
        "library/graphing/charts/scatterchart",
        "library/graphing/charts/composedchart",
    ],
)
@pytest.mark.parametrize(
    ("color_mode", "foreground"),
    [("light", "rgb(10, 10, 10)"), ("dark", "rgb(245, 245, 245)")],
)
def test_recharts_legend_labels_use_reading_color(
    page: Page, path: str, color_mode: str, foreground: str
):
    """Legend labels use the theme foreground; only their icons carry the series color."""
    page.emulate_media(color_scheme=color_mode)
    page.add_init_script(f"localStorage.setItem('theme', '{color_mode}')")
    page.goto(f"{PREVIEW_URL}/docs/{path}/")
    expect(page.locator("html")).to_have_class(re.compile(rf"\b{color_mode}\b"))
    labels = page.locator(".recharts-legend-item-text")
    expect(labels.first).to_be_visible()
    colors = labels.evaluate_all("els => els.map(el => getComputedStyle(el).color)")
    assert colors == [foreground] * len(colors)


@pytest.mark.parametrize("width", [390, 1440])
def test_prop_type_chips_stay_inside_their_column(page: Page, width: int):
    """A long prop type, such as a dict of unions, wraps inside the Type column."""
    page.set_viewport_size({"width": width, "height": 1000})
    page.goto(f"{PREVIEW_URL}/docs/library/data-display/code-block/")
    row = page.locator("tr").filter(
        has=page.locator("code", has_text=re.compile(r"^custom_style$"))
    )
    expect(row).to_have_count(1)
    expected = "dict[str, str | Var | Color]"
    if width < 640:
        chip = row.locator("th span")
        expect(chip).to_have_text(expected)
    else:
        chip = row.get_by_role("button", name=expected, exact=True)
        chip.focus()
        expect(
            page.locator("code:visible").filter(has_text=expected).last
        ).to_be_visible()
    assert chip.evaluate("""el => {
        const cell = el.closest('td, th').getBoundingClientRect();
        const bounds = el.getBoundingClientRect();
        return bounds.right <= cell.right + 0.5 && el.scrollWidth <= el.clientWidth + 1;
    }""")

    # Large literal sets must work without hover on both touch and keyboard.
    languages = (
        page
        .locator("tr")
        .filter(has=page.locator("code", has_text=re.compile(r"^language$")))
        .locator("details[data-type-details]")
    )
    languages.locator("summary").focus()
    page.keyboard.press("Enter")
    expect(languages.locator("code")).to_contain_text('"python"')
    assert languages.evaluate("el => el.scrollWidth <= el.clientWidth + 1")
    page.keyboard.press("Enter")
    expect(languages.locator("code")).to_be_hidden()


@pytest.mark.parametrize("focus", ["summary", "link"])
def test_escape_closes_mobile_menu(page: Page, focus: str):
    """Escape closes the open mobile menu from its toggle or a link inside it.

    Focus returns to the toggle, since a focused link would otherwise be hidden.
    """
    page.set_viewport_size({"width": 390, "height": 900})
    page.goto(f"{PREVIEW_URL}/docs/")
    menu = page.locator("details.docs-navbar-menu")
    toggle = menu.locator("summary")
    toggle.click()
    expect(menu).to_have_attribute("open", "")
    if focus == "link":
        menu.get_by_role("link", name="Framework").focus()
    else:
        toggle.focus()
    page.keyboard.press("Escape")
    expect(menu).not_to_have_attribute("open", "")
    expect(toggle).to_be_focused()


@pytest.mark.parametrize("width", [390, 1165, 1440])
@pytest.mark.parametrize("color_mode", ["light", "dark"])
def test_radar_allocation_matches_controls(page: Page, width: int, color_mode: str):
    """Keyboard allocation stays in budget and chart labels remain inside its SVG."""
    page.set_viewport_size({"width": width, "height": 1000})
    page.add_init_script(f"localStorage.setItem('theme', '{color_mode}')")
    page.goto(f"{PREVIEW_URL}/docs/library/graphing/charts/radarchart/")
    demo = page.locator(".docs-demo-preview").filter(has=page.get_by_role("slider"))
    sliders = demo.get_by_role("slider")
    expect(sliders).to_have_count(6)
    strength = sliders.nth(0)
    expect(strength).to_have_attribute("aria-valuenow", "15")
    strength.focus()
    strength.press("End")
    expect(strength).to_have_attribute("aria-valuenow", "25")
    expect(demo.get_by_text("Remaining points: 0", exact=True)).to_be_visible()
    strength.press("End")
    expect(strength).to_have_attribute("aria-valuenow", "25")
    strength.press("ArrowLeft")
    expect(strength).to_have_attribute("aria-valuenow", "24")
    expect(demo.get_by_text("Remaining points: 1", exact=True)).to_be_visible()
    strength.press("Home")
    expect(strength).to_have_attribute("aria-valuenow", "0")
    expect(demo.get_by_text("Remaining points: 25", exact=True)).to_be_visible()
    sliders.nth(1).press("End")
    expect(sliders.nth(1)).to_have_attribute("aria-valuenow", "40")
    expect(demo.get_by_text("Remaining points: 0", exact=True)).to_be_visible()
    labels = demo.locator(".recharts-polar-angle-axis-tick-value")
    expect(labels).to_have_count(6)
    assert labels.evaluate_all("""labels => labels.every(label => {
        const bounds = label.getBoundingClientRect();
        const chart = label.ownerSVGElement.getBoundingClientRect();
        return bounds.left >= chart.left && bounds.right <= chart.right &&
               bounds.top >= chart.top && bounds.bottom <= chart.bottom;
    })""")


def test_icon_gallery_search_and_copy(page: Page):
    """Filtering preserves the Reflex name used by the clipboard and toast."""
    page.add_init_script("""
        Object.defineProperty(navigator, 'clipboard', {
            value: {writeText: async text => { window.copiedIcon = text; }}
        });
    """)
    page.goto(f"{PREVIEW_URL}/docs/library/data-display/icon/")
    other = page.get_by_title("alarm_clock", exact=True)
    tile = page.get_by_title("grid_2x_2_check", exact=True)
    expect(other).to_be_visible()
    search = page.get_by_placeholder("Search icons...")
    search.fill("grid_2x")
    expect(other).to_have_count(0)
    expect(tile.locator("svg")).to_be_visible()
    tile.click()
    expect(
        page.get_by_text("Copied grid_2x_2_check to clipboard", exact=True)
    ).to_be_visible()
    assert page.evaluate("window.copiedIcon") == "grid_2x_2_check"
    search.clear()
    expect(other).to_be_visible()


def test_pyplot_scatter_loads_on_mount(page: Page):
    """A direct visit replaces the one-pixel placeholder without user input."""
    page.goto(f"{PREVIEW_URL}/docs/library/graphing/other-charts/pyplot/")
    plot = page.get_by_alt_text("Scatter plot of the current randomized points")
    plot.scroll_into_view_if_needed()
    page.wait_for_function("img => img.naturalWidth > 1", arg=plot.element_handle())


@pytest.mark.parametrize("width", [375, 1440])
def test_platform_onboarding_assets(page: Page, width: int):
    """The sample file downloads and the screenshots fit the article at both widths."""
    page.set_viewport_size({"width": width, "height": 1000})
    page.goto(f"{PREVIEW_URL}/docs/platform/connect-data/")
    article = page.locator("article")
    download = article.get_by_role("link", name="Download deliveries.csv")
    with page.expect_download() as downloaded:
        download.click()
    assert downloaded.value.suggested_filename == "deliveries.csv"
    sample = Path(__file__).parents[1] / "assets/platform-guides/deliveries.csv"
    assert downloaded.value.path().read_bytes() == sample.read_bytes()
    images = article.locator('img[src*="platform-guides/"]')
    expect(images).to_have_count(3)
    for img in images.all():
        img.scroll_into_view_if_needed()
        img.evaluate("image => image.decode()")
        assert img.evaluate(
            "image => image.naturalWidth > 0 && image.width <= image.closest('article').clientWidth"
        )
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")


@pytest.mark.parametrize("width", [375, 1440])
def test_platform_organization_example(page: Page, width: int):
    """The project rows expand with the keyboard and link to real guides."""
    page.set_viewport_size({"width": width, "height": 1000})
    page.goto(f"{PREVIEW_URL}/docs/ai/organization/overview/")
    example = page.get_by_role("figure", name="Example organization and its projects")
    expect(example.get_by_text("deliveries.csv", exact=True)).to_be_visible()
    policy = example.get_by_role("link", name="Renewal policy")
    expect(policy).to_be_hidden()
    example.locator("summary").filter(
        has=page.get_by_text("Customer Success", exact=True)
    ).press("Enter")
    expect(policy).to_be_visible()
    expect(policy).to_have_attribute("href", "/docs/ai/features/knowledge/")
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    policy.click()
    expect(page).to_have_url(f"{PREVIEW_URL}/docs/ai/features/knowledge/")


@pytest.mark.parametrize("width", [375, 1440])
def test_platform_onboarding_walkthrough(page: Page, width: int):
    """Follow all three steps from the overview using the page navigation."""
    page.set_viewport_size({"width": width, "height": 1000})
    page.goto(f"{PREVIEW_URL}/docs/platform/")
    for route in ("connect-data", "first-thread", "onboard-team"):
        page.get_by_role("navigation", name="Adjacent documentation pages").get_by_role(
            "link", name=re.compile("Next")
        ).click()
        expect(page).to_have_url(f"{PREVIEW_URL}/docs/platform/{route}/")
        article = page.locator("article")
        expect(article.locator("ol > li > strong:first-child").first).to_be_visible()
        assert article.evaluate("el => el.clientWidth <= 720")
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        if route == "first-thread":
            expect(article.locator("[data-prompt-text]").first).to_have_text(
                "Which suppliers missed our delivery target in April 2026? "
                "Use deliveries.csv and our Delivery target definition. "
                "Show the order IDs and explain how you handled open orders. "
                "Only answer the question. Leave the data unchanged."
            )
            expect(article.locator("[data-delivery]")).to_have_text([
                "On time",
                "Late",
                "On time",
                "Open",
            ])
            assert article.locator("table:has([data-delivery])").evaluate("""table => {
                const bounds = table.closest('.docs-markdown-table').getBoundingClientRect();
                return [...table.rows].every(row => [...row.cells].every(cell => {
                    const box = cell.getBoundingClientRect();
                    return box.left >= bounds.left - 1 && box.right <= bounds.right + 1;
                }));
            }""")
            late = article.get_by_role("row").filter(
                has=page.get_by_role("cell", name="PO-102", exact=True)
            )
            expect(late.get_by_role("cell")).to_have_text([
                "PO-102",
                "Alder",
                "Late",
                "Promised April 3, delivered April 6.",
            ])


@pytest.mark.parametrize("width", [375, 1440])
def test_platform_first_thread_controls(page: Page, width: int):
    """Copy the example, navigate choices by keyboard and reopen a linked choice."""
    page.set_viewport_size({"width": width, "height": 900})
    page.context.grant_permissions(["clipboard-read", "clipboard-write"])
    url = f"{PREVIEW_URL}/docs/platform/first-thread/"
    page.goto(url)
    article = page.locator("article")
    card = article.locator("[data-docs-prompt]").first
    card.get_by_role("button", name="Copy prompt").click()
    expect(card.get_by_role("status")).to_have_text("Copied")
    assert (
        page.evaluate("navigator.clipboard.readText()")
        == card.locator("[data-prompt-text]").text_content()
    )
    expect(card.locator("[data-prompt-open]")).to_have_attribute(
        "href", "https://build.reflex.dev/builder"
    )
    expect(article.get_by_role("tab")).to_have_count(4)
    article.get_by_role("tab", name="Ask a follow-up").press("ArrowRight")
    app = article.get_by_role("tabpanel", name="Make an app", exact=True)
    expect(app.locator("[data-prompt-text]")).to_have_text(
        "Build a dashboard using deliveries.csv and the original one-day allowance. "
        "Add a supplier filter and separate lists for late and open orders. "
        "Show the delivery rule beside the results."
    )
    article.get_by_role("tab", name="Automate a recurring check", exact=True).click()
    automation = article.get_by_role(
        "tabpanel", name="Automate a recurring check", exact=True
    )
    expect(automation.locator("[data-prompt-text]")).to_have_text(
        "Create an automation for a Monday report. Use the live orders source and "
        "our Delivery target rule. For orders promised last week, show on-time, "
        "late and open counts by supplier. Don’t send the report yet."
    )
    page.goto(url + "#schedule-an-agent")
    page.reload()
    schedule = article.get_by_role("tabpanel", name="Schedule an agent", exact=True)
    expect(schedule.locator("[data-prompt-text]")).to_have_text(
        "Compare each supplier’s on-time delivery rate for orders promised in "
        "each of the last two full weeks. Use our Delivery target rule. "
        "Divide on-time orders by delivered orders. List open orders separately "
        "and show “no deliveries” if there were none. "
        "For each supplier whose rate fell, show "
        "the orders behind the change and suggest what to investigate."
    )
    question = article.get_by_role("button", name="Why can’t I find the file?")
    question.press("Enter")
    expect(question).to_have_attribute("aria-expanded", "true")
    expect(article.get_by_text("Build with this file", exact=True)).to_be_visible()
    expect(
        article.get_by_role("link", name="Onboard your team", exact=True).first
    ).to_have_attribute("href", "/docs/platform/onboard-team/")
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")


@pytest.mark.parametrize("width", [375, 1440])
def test_platform_guide_variants(page: Page, width: int):
    """Check group selection, deep links and responsive frames across the sidebar."""
    page.set_viewport_size({"width": width, "height": 900})
    article = page.locator("article")

    def visit(path: str):
        page.goto(f"{PREVIEW_URL}/docs/{path}")
        expect(article).to_be_visible()
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")

    visit("ai/integrations/anthropic/")
    expect(article.locator("[data-prompt-text]")).to_have_text(
        "Add a ticket summary button that calls Claude on the server. "
        "Return a one-sentence summary and one follow-up question."
    )
    visit("ai/features/knowledge/")
    screenshot = article.locator("figure img").first
    screenshot.scroll_into_view_if_needed()
    screenshot.evaluate("img=>img.decode()")
    assert screenshot.evaluate(
        "img=>img.clientWidth <= img.closest('article').clientWidth"
    )
    visit("hosting/cloud-providers/")
    article.get_by_role("tab", name="Deploy from the CLI").click()
    cli = article.get_by_role("tabpanel", name="Deploy from the CLI", exact=True)
    expect(cli.locator("pre code").first).to_have_text(
        "reflex cloud providers status\nreflex cloud providers connections"
    )
    visit("ai/generations-api/#404:-anything-you-cannot-read")
    expect(
        article.get_by_role("button", name="404: anything you cannot read")
    ).to_have_attribute("aria-expanded", "true")
    article.get_by_role("tab", name="Python").click()
    python = article.get_by_role("tabpanel", name="Python", exact=True)
    expect(
        python.get_by_text("with urlopen(request, timeout=30) as response:", exact=True)
    ).to_be_visible()
    visit("ai/integrations/mcp-installation/#codex")
    expect(article.get_by_role("button", name="Codex", exact=True)).to_have_attribute(
        "aria-expanded", "true"
    )
    visit("ai/integrations/skills/#preferred-setup")
    expect(
        article.get_by_role("heading", name="Preferred setup", exact=True)
    ).to_be_in_viewport()
    visit("ai/integrations/skills/")
    article.get_by_role("link", name="Setup", exact=True).first.click()
    setup = article.get_by_role("tabpanel", name="Setup", exact=True)
    expect(setup.get_by_text("setup-python-env", exact=True).first).to_be_visible()


@pytest.mark.parametrize("width", [320, 375, 768, 1440])
def test_compact_docs_footer(page: Page, width: int):
    """Keep feedback and page utilities usable even when the rows wrap."""
    page.set_viewport_size({"width": width, "height": 900})
    page.goto(f"{PREVIEW_URL}/docs/platform/")
    footer = page.locator("footer.docs-page-footer")
    footer.scroll_into_view_if_needed()
    expect(footer.get_by_text("Was this page helpful?", exact=True)).to_be_visible()
    for label in ("Yes", "No"):
        expect(footer.get_by_role("button", name=label, exact=True)).to_be_visible()
    for action in ("Report an issue", "Edit this page"):
        expect(footer.get_by_role("link", name=action, exact=True)).to_be_visible()
    expect(footer.locator('a[href="https://status.reflex.dev"]')).to_be_visible()
    expect(footer.locator("h4, [aria-label^='Social link']")).to_have_count(0)
    theme = footer.get_by_role("button", name="Toggle dark color mode")
    theme.click()
    expect(theme).to_have_attribute("aria-pressed", "true")
    settings = footer.locator("[data-cookie-settings]")
    settings.click()
    expect(page.locator(".cookie-panel")).to_be_focused()
    page.keyboard.press("Escape")
    expect(settings).to_be_focused()
    assert footer.evaluate("el => el.scrollWidth <= el.clientWidth")
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")


@pytest.mark.parametrize("height", [900, 1296])
def test_scroll_rails_stay_below_header(page: Page, height: int):
    """A short article must not acquire extra page scroll from the sticky TOC."""
    page.set_viewport_size({"width": 1608, "height": height})
    page.goto(f"{PREVIEW_URL}/docs/platform/", wait_until="networkidle")
    sidebar = page.locator(".docs-sidebar")
    toc = page.locator("#toc-navigation")
    expect(toc).to_be_visible()
    for dismiss in (False, True):
        if dismiss:
            page.get_by_role("button", name="Dismiss announcement").click()
            expect(
                page.get_by_role("button", name="Dismiss announcement")
            ).to_have_count(0)
        scroller = sidebar.locator('[class*="overflow-y-scroll"]').first
        before = scroller.evaluate(
            "el => { el.scrollTop = Math.min(250, el.scrollHeight); return el.scrollTop; }"
        )
        assert before > 0
        for distance in (10000, -48):
            page.evaluate(
                "dy => window.scrollBy({top:dy, behavior:'instant'})", distance
            )
            bottom = page.locator("header").evaluate(
                "el => el.getBoundingClientRect().bottom"
            )
            assert scroller.evaluate("el => el.scrollTop") == before
            assert (
                abs(sidebar.evaluate("el => el.getBoundingClientRect().top") - bottom)
                <= 1
            )
            assert toc.evaluate("el => el.getBoundingClientRect().top") >= bottom - 1
            assert page.evaluate(
                "document.documentElement.scrollHeight <= Math.max(innerHeight, document.querySelector('main').offsetHeight) + 1"
            )


@pytest.mark.parametrize("width", [390, 1440])
@pytest.mark.parametrize("theme", ["light", "dark"])
def test_sidebar_chevron_contrast(page: Page, width: int, theme: str):
    """Keep group labels readable while the disclosure indicator recedes."""
    page.set_viewport_size({"width": width, "height": 950})
    page.emulate_media(color_scheme=theme)
    page.goto(f"{PREVIEW_URL}/docs/platform/", wait_until="domcontentloaded")
    sidebar = page.locator(".docs-sidebar")
    if width < 1024:
        page.get_by_role("button", name="Open documentation navigation").click()
        sidebar = page.get_by_role("dialog")
    group = (
        sidebar
        .locator("summary")
        .filter(has=page.get_by_text("Getting Started", exact=True))
        .first
    )
    icon = group.locator(":scope > svg:last-child")
    label = group.locator("p")
    expect(icon).to_be_visible()
    expect(icon).to_have_css("transition-duration", "0s")
    resting, active, foreground = (
        ("rgb(144, 144, 144)", "rgb(107, 107, 107)", "rgb(10, 10, 10)")
        if theme == "light"
        else ("rgb(128, 128, 128)", "rgb(183, 183, 183)", "rgb(245, 245, 245)")
    )
    page.mouse.move(0, 0)
    expect(icon).to_have_css("color", resting)
    expect(label).to_have_css("color", foreground)
    group.hover()
    expect(icon).to_have_css("color", active)
    expect(label).to_have_css("color", foreground)
    group.click()
    page.mouse.move(0, 0)
    expect(icon).to_have_css("color", resting)
    group.press("Enter")
    expect(icon).to_have_css("color", active)


def test_prompt_manual_copy_fallback(page: Page):
    """Keep the prompt selectable and offer a direct link if clipboard access fails."""
    page.add_init_script(
        "Object.defineProperty(navigator, 'clipboard', {value: undefined})"
    )
    page.goto(f"{PREVIEW_URL}/docs/platform/first-thread/")
    card = page.locator("article [data-docs-prompt]").first
    link = card.get_by_role("link", name="Copy & open Reflex")
    link.click()
    expect(card.get_by_role("status")).to_have_text("Copy manually")
    assert (
        page.evaluate("window.getSelection().toString()")
        == card.locator("[data-prompt-text]").text_content()
    )
    expect(card.get_by_role("link", name="Open Reflex", exact=True)).to_have_attribute(
        "href", "https://build.reflex.dev/builder"
    )


@pytest.mark.parametrize("width", [320, 375, 1440])
def test_prompt_popup_blocked(page: Page, width: int):
    """A blocked popup keeps the action row stable and offers a direct link."""
    page.set_viewport_size({"width": width, "height": 900})
    page.add_init_script("""window.open = () => null;
        Object.defineProperty(navigator, 'clipboard', {value: {writeText: async () => {}}});""")
    page.goto(f"{PREVIEW_URL}/docs/platform/first-thread/")
    card = page.locator("article [data-docs-prompt]").first
    action = card.locator("[data-prompt-open]")
    action.scroll_into_view_if_needed()
    page.evaluate("document.fonts.ready")
    assert action.evaluate("""button => {
        const label = button.querySelector('span');
        const text = label.getBoundingClientRect();
        const box = button.getBoundingClientRect();
        const copy = button.parentElement.querySelector('[data-prompt-copy]').getBoundingClientRect();
        if (Math.abs(copy.top - box.top) > 1 || copy.right >= box.left) return false;
        const line = parseFloat(getComputedStyle(label).lineHeight);
        return text.height <= line + 1 && text.top >= box.top && text.bottom <= box.bottom
            && text.left >= box.left && text.right <= box.right
            && button.scrollWidth <= button.clientWidth;
    }""")
    before = action.bounding_box()
    action.click()
    expect(card.get_by_role("status")).to_have_text("Copied. Pop-up blocked.")
    expect(action).to_have_text("Open Reflex")
    assert action.bounding_box() == before
    expect(action).to_have_attribute("href", "https://build.reflex.dev/builder")


def test_drawer_respects_reduced_motion(page: Page):
    """The docs drawer and overlay open without Vaul's injected slide or fade."""
    page.set_viewport_size({"width": 375, "height": 760})
    page.emulate_media(reduced_motion="reduce")
    page.goto(f"{PREVIEW_URL}/docs/platform/")
    trigger = page.get_by_role("button", name="Open documentation navigation")
    trigger.click()
    for selector in (".docs-sidebar-drawer", ".docs-sidebar-overlay"):
        layer = page.locator(selector)
        expect(layer).to_be_visible()
        expect(layer).to_have_css("animation-name", "none")
        expect(layer).to_have_css("transition-duration", "0s")
    page.keyboard.press("Escape")
    expect(trigger).to_be_focused()


def test_toc_tracks_unicode_heading(page: Page):
    """Scroll to a heading whose apostrophe is encoded in the link fragment."""
    page.set_viewport_size({"width": 1600, "height": 900})
    page.goto(f"{PREVIEW_URL}/docs/platform/", wait_until="networkidle")
    # Give even the last heading enough clearance to reach the observer band.
    page.add_style_tag(content="article {padding-bottom: 100vh}")
    title = "Where we’re headed"
    heading = page.locator("article").get_by_role("heading", name=title, exact=True)
    heading.evaluate(
        "el => window.scrollBy(0, el.getBoundingClientRect().top - innerHeight * .24)"
    )
    expect(page.locator('#toc-navigation a[aria-current="location"]')).to_have_text(
        title
    )


def test_prompt_latest_copy_wins(page: Page):
    """Ignore the late failure of a previous clipboard request."""
    page.add_init_script("""let rejectFirst;
        const first = new Promise((_, reject) => { rejectFirst = reject; });
        let writes = 0;
        window.denyFirst = () => rejectFirst(new Error("denied"));
        Object.defineProperty(navigator, "clipboard", {
            value: {writeText: () => writes++ ? Promise.resolve() : first}
        });""")
    page.goto(f"{PREVIEW_URL}/docs/platform/first-thread/")
    card = page.locator("article [data-docs-prompt]").first
    copy = card.get_by_role("button", name="Copy prompt")
    copy.click()
    copy.click()
    expect(card.get_by_role("status")).to_have_text("Copied")
    page.evaluate("window.denyFirst()")
    expect(card.get_by_role("status")).to_have_text("Copied")
    expect(copy).to_have_attribute("data-copied", "")


def test_region_names_fit_narrow_screens(page: Page):
    """Long locations stay inside the table at the smallest layout."""
    page.set_viewport_size({"width": 320, "height": 844})
    page.goto(f"{PREVIEW_URL}/docs/hosting/regions/")
    expect(page.get_by_text("Johannesburg, South Africa", exact=True)).to_be_visible()
    assert (
        page.locator("article td").evaluate_all(
            "cells => cells.filter(cell => cell.scrollWidth > cell.clientWidth + 1).map(cell => cell.innerText)"
        )
        == []
    )


@pytest.mark.parametrize("width", [375, 1440])
def test_platform_cards_follow_the_delivery_example(page: Page, width: int):
    """Follow the overview's rule, question and recurring use on the docs home."""
    page.set_viewport_size({"width": width, "height": 900})
    page.goto(f"{PREVIEW_URL}/docs/")
    cards = page.locator("a[data-tone]").filter(has_text="Read the guide")
    expect(cards.locator("h3")).to_have_text([
        "Connect data and context",
        "Ask in a thread",
        "Put the answer to work",
    ])
    for card, target in zip(
        cards.all(),
        (
            "/docs/platform/connect-data/",
            "/docs/platform/first-thread/",
            "/docs/platform/first-thread/#choose-what-happens-next",
        ),
        strict=True,
    ):
        expect(card).to_have_attribute("href", target)
    cards.last.click()
    expect(
        page.get_by_role("heading", name="Choose what happens next")
    ).to_be_in_viewport()


@pytest.mark.parametrize("width", [375, 1440])
def test_framework_counter_walkthrough(page: Page, width: int):
    """Verify the original counter and navigation at both reading widths."""
    page.set_viewport_size({"width": width, "height": 960})
    base = f"{PREVIEW_URL}/docs/getting-started"
    page.goto(f"{base}/introduction/", wait_until="networkidle")
    article = page.get_by_role("article")
    navigation = page.get_by_role("navigation", name="Adjacent documentation pages")
    demo = (
        article
        .locator(".docs-demo-preview")
        .filter(has=page.get_by_role("button", name="Increment", exact=True))
        .first
    )
    for label, value in (("Increment", "1"), ("Increment", "2"), ("Decrement", "1")):
        demo.get_by_role("button", name=label, exact=True).click()
        expect(demo.get_by_role("heading")).to_have_text(value)
    navigation.get_by_role("link", name="Next Installation").click()
    expect(page).to_have_url(f"{base}/installation/")
    page.wait_for_load_state("networkidle")
    article.get_by_role("tab", name="Windows", exact=True).click()
    expect(article.get_by_role("tabpanel", name="Windows")).to_be_visible()
    navigation.get_by_role("link", name="Next Basics").click()
    expect(page).to_have_url(f"{base}/basics/")
    page.wait_for_load_state("networkidle")
    expect(article.get_by_role("heading", level=1)).to_have_text("Basics")
    expect(
        article.get_by_role(
            "heading", name="Creating and nesting components", exact=True
        )
    ).to_be_visible()
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")


@pytest.mark.parametrize(("width", "theme"), [(320, "dark"), (1440, "light")])
def test_framework_state_guide(page: Page, width: int, theme: str):
    """Keep the state demo interactive and the final section readable."""
    page.set_viewport_size({"width": width, "height": 960})
    page.add_init_script(f"localStorage.setItem('theme', '{theme}')")
    page.goto(f"{PREVIEW_URL}/docs/state/overview/", wait_until="networkidle")
    article = page.get_by_role("article")
    heading = article.get_by_role("heading", name="Welcome to Reflex!", exact=True)
    color = heading.evaluate("el => getComputedStyle(el).color")
    heading.click()
    expect(heading).not_to_have_css("color", color)
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    expect(
        article.get_by_role("heading", name="Helper Methods", exact=True)
    ).to_be_visible()


@pytest.mark.parametrize(
    "route",
    ["getting-started/dashboard-tutorial", "library/tables-and-data-grids/table"],
)
def test_table_examples_scroll_inside_the_demo(page: Page, route: str):
    """Wide tables scroll locally and export actions wrap on narrow screens."""
    page.set_viewport_size({"width": 320, "height": 900})
    page.goto(f"{PREVIEW_URL}/docs/{route}/", wait_until="networkidle")
    column = page.locator(".docs-reading-column")
    expect(column.get_by_role("table").first).to_be_visible()
    assert column.evaluate("el => el.scrollWidth <= el.clientWidth")
    if route.startswith("library/"):
        export = column.get_by_role("button", name="Download as CSV").first
        expect(export).to_be_visible()
        assert export.evaluate("el => el.getBoundingClientRect().right <= innerWidth")


@pytest.mark.parametrize("width", [320, 481, 768, 1440])
def test_installation_copy_clears_windows_command(page: Page, width: int):
    """Keep Copy above the Windows command on hover at every viewport width."""
    page.set_viewport_size({"width": width, "height": 800})
    page.goto(
        f"{PREVIEW_URL}/docs/getting-started/installation/", wait_until="networkidle"
    )
    page.get_by_role("tab", name="Windows", exact=True).click()
    command = page.locator(".code-block").filter(has_text="ExecutionPolicy").first
    command.hover()
    copy = command.get_by_role("button").first
    expect(copy).to_be_visible()
    assert (
        copy.bounding_box()["y"] + copy.bounding_box()["height"]
        <= command.locator("pre .line").first.bounding_box()["y"]
    )
