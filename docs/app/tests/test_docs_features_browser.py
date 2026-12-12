"""Browser regressions for imported docs features; set REFLEX_DOCS_PREVIEW_URL."""

import os
import re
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
    page.goto(f"{PREVIEW_URL}/docs/library/overlay/context-menu/")
    expect(page.locator("html")).to_have_class(re.compile(rf"\b{color_mode}\b"))
    callout = page.locator(".docs-callout").filter(has_text="DIRECT child")
    trigger = callout.get_by_role("button", name=re.compile("DIRECT child"))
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
    page.goto(f"{PREVIEW_URL}/docs/enterprise/ag-chart/")
    chart = page.locator(".docs-demo-preview canvas").first
    expect(chart).to_be_visible()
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
    expect(paragraph).to_have_css("color", "rgb(10, 10, 10)")
    link = paragraph.locator("a").first
    for property_name in ("font-size", "font-weight", "line-height", "letter-spacing"):
        expected = link.evaluate(
            "(el, name) => getComputedStyle(el.parentElement).getPropertyValue(name)",
            property_name,
        )
        expect(link).to_have_css(property_name, expected)
    heading_size = "30px" if width >= 640 else "26px"
    heading = page.get_by_role("heading", name="Goals", exact=True)
    expect(heading).to_have_css("font-size", heading_size)
    expect(heading).to_have_css("font-family", re.compile(r"^Geist(?:,|$)"))
    expect(heading).to_have_css("font-weight", "400")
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
        action = page.get_by_role("link", name="Raise an issue", exact=True)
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
        ("/ai/", "docs/app/reflex_docs/pages/ai_landing.py"),
        ("/ai/overview/best-practices/", "docs/ai_builder/overview/best_practices.md"),
        ("/enterprise/components/", "docs/enterprise/components.md"),
        ("/changelog/", "CHANGELOG.md"),
        ("/hosting/overview/", "docs/app/reflex_docs/pages/docs/cloud.py"),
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
    expect(page.get_by_role("link", name="Raise an issue", exact=True)).to_have_count(1)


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
def test_ai_overview_choices_and_landing_actions(page: Page, width: int):
    """Both homepage actions and AI workflow choices navigate using one docs prefix."""
    page.set_viewport_size({"width": width, "height": 1000})
    page.goto(f"{PREVIEW_URL}/docs/")
    page.get_by_role("link", name="Build with AI", exact=True).last.click()
    expect(page).to_have_url(f"{PREVIEW_URL}/docs/ai/")
    for label, destination in (
        ("Use Reflex Build", "/docs/ai/overview/what-is-reflex-build/"),
        ("Bring your own agent", "/docs/ai/integrations/agent-toolkit/"),
    ):
        page.goto(f"{PREVIEW_URL}/docs/ai/")
        choice = page.get_by_role("link", name=label, exact=True)
        expect(choice).to_have_attribute("href", destination)
        choice.focus()
        page.keyboard.press("Enter")
        expect(page).to_have_url(f"{PREVIEW_URL}{destination}")
    page.goto(f"{PREVIEW_URL}/docs/")
    page.get_by_role("link", name="Explore Framework", exact=True).click()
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
def test_ai_overview_keeps_desktop_content_gutters(page: Page, width: int):
    """Hiding breadcrumbs must not leave the article against the sidebar."""
    page.set_viewport_size({"width": width, "height": 1000})
    page.goto(f"{PREVIEW_URL}/docs/ai/")
    article = page.locator("main article")
    expect(article).to_be_visible()
    padding = article.locator("../..").evaluate(
        "element => parseFloat(getComputedStyle(element).paddingLeft)"
    )
    assert padding >= 32
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")


def test_sidebar_category_labels_align_with_section_headings(page: Page):
    """Text-only AI categories share the section heading's left edge."""
    page.set_viewport_size({"width": 1440, "height": 1000})
    page.goto(f"{PREVIEW_URL}/docs/ai/")
    sidebar = page.locator("#sidebar-container")
    heading = sidebar.get_by_role("heading", name="Overview", exact=True)
    expect(heading).to_be_visible()
    heading_x = heading.bounding_box()["x"]
    for name in ("Build with AI", "AI Builder", "Agent Toolkit"):
        link = sidebar.get_by_role("link", name=f"Navigate to {name}", exact=True)
        expect(link.locator("svg")).to_have_count(0)
        assert abs(link.locator("h3").bounding_box()["x"] - heading_x) <= 1


def test_sidebar_offsets_follow_navbar_and_announcement(page: Page):
    """The sidebar begins below the navbar with and without the announcement."""
    page.set_viewport_size({"width": 1440, "height": 1000})
    page.goto(f"{PREVIEW_URL}/docs/ai/")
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
    page.goto(f"{PREVIEW_URL}/docs/ai/integrations/database/")
    page.add_style_tag(content="* { transition: none !important; }")
    sidebar = page.locator("#sidebar-container")
    for label in ("Databases", "Webhooks", "Files"):
        link = sidebar.get_by_role("link", name=label, exact=True)
        link.hover()
        expect(link.locator("p")).to_have_css("color", "rgb(10, 10, 10)")


@pytest.mark.parametrize("width", [390, 1440])
def test_single_page_sidebar_link_has_selected_background(page: Page, width: int):
    """The active direct link has a neutral highlight that follows navigation."""
    page.set_viewport_size({"width": width, "height": 1000})
    page.emulate_media(color_scheme="light")
    page.goto(f"{PREVIEW_URL}/docs/ai/webhooks/")
    if width < 1024:
        page.get_by_role("button", name="Open documentation navigation").click()
        sidebar = page.get_by_role("dialog")
    else:
        sidebar = page.locator("#sidebar-container")
    selected = sidebar.get_by_role("link", name="Webhooks", exact=True)
    expect(selected).to_have_attribute("aria-current", "page")
    expect(selected).to_have_css("background-color", "rgb(245, 245, 245)")
    expect(selected.locator("p")).to_have_css("color", "rgb(10, 10, 10)")
    inactive = sidebar.get_by_role("link", name="Files", exact=True)
    expect(inactive).to_have_css("background-color", "rgba(0, 0, 0, 0)")
    inactive.click()
    if width < 1024:
        page.get_by_role("button", name="Open documentation navigation").click()
    expect(sidebar.get_by_role("link", name="Files", exact=True)).to_have_css(
        "background-color", "rgb(245, 245, 245)"
    )
    expect(sidebar.get_by_role("link", name="Webhooks", exact=True)).to_have_css(
        "background-color", "rgba(0, 0, 0, 0)"
    )


def test_sidebar_click_preserves_scroll_position(page: Page):
    """Selecting a visible page must not recenter the scrollable sidebar."""
    # Tall enough that Webhooks is visible with the sidebar scrolled to the top.
    page.set_viewport_size({"width": 1440, "height": 1000})
    page.goto(f"{PREVIEW_URL}/docs/ai/files/", wait_until="networkidle")
    sidebar = page.locator("#sidebar-container")
    target = sidebar.get_by_role("link", name="Webhooks", exact=True)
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
    type_cell = row.locator("td").nth(1)
    expect(type_cell).to_have_text("Dict[str, str | Var | Color]")
    # A type name with no break opportunity must still wrap inside the column.
    expect(type_cell.locator("code")).to_have_css("overflow-wrap", "anywhere")
    overflow = type_cell.evaluate("""cell => {
        const bounds = cell.getBoundingClientRect();
        return [...cell.querySelectorAll('code')]
            .filter(chip => chip.getBoundingClientRect().right > bounds.right + 0.5)
            .map(chip => chip.textContent);
    }""")
    assert overflow == []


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
