"""Production-browser checks: set REFLEX_DOCS_PREVIEW_URL to the app origin."""

import os

import pytest
from playwright.sync_api import Page, expect

PREVIEW_URL = os.environ.get("REFLEX_DOCS_PREVIEW_URL", "")
pytestmark = pytest.mark.skipif(
    not PREVIEW_URL, reason="Requires a running docs preview"
)


@pytest.mark.parametrize("width", [390, 1440])
def test_spline_preview_waits_for_visibility_and_idle(page: Page, width: int):
    """Load the 3D preview only near the viewport, after the browser becomes idle."""
    # Keep the example outside the preload margin even with compact guide spacing.
    height = 480
    page.set_viewport_size({"width": width, "height": height})
    # Hold only the preview's idle callbacks: code blocks highlight in idle time
    # too, and those go to the native scheduler. Negative ids keep the held
    # callbacks apart from the native ones.
    page.add_init_script("""
        window.previewIdleCallbacks = new Map();
        let nextId = 0;
        const request = window.requestIdleCallback.bind(window);
        const cancel = window.cancelIdleCallback.bind(window);
        window.requestIdleCallback = (callback, options) => {
            if (!new Error().stack.includes("/DeferredDemo")) {
                return request(callback, options);
            }
            const id = --nextId;
            window.previewIdleCallbacks.set(id, callback);
            return id;
        };
        window.cancelIdleCallback = id =>
            id < 0 ? window.previewIdleCallbacks.delete(id) : cancel(id);
    """)
    scripts = []
    scenes = []
    errors = []
    page.on("pageerror", lambda error: errors.append(str(error)))
    page.on(
        "request",
        lambda request: (
            scripts.append(request.url)
            if request.resource_type == "script" and request.url.startswith(PREVIEW_URL)
            else None
        ),
    )
    page.on(
        "request",
        lambda request: (
            scenes.append(request.url) if "scene.splinecode" in request.url else None
        ),
    )
    page.goto(f"{PREVIEW_URL}/docs/wrapping-react/overview/", wait_until="networkidle")
    # Target the deferred content itself. The surrounding demo also includes
    # controls and can extend beyond the small mobile viewport.
    preview = page.get_by_text(
        "Interactive preview loads as you scroll.", exact=True
    ).first
    page.evaluate("document.fonts.ready")
    pending = "window.previewIdleCallbacks.size"
    # Beyond the viewport and the observer's 200px margin.
    assert preview.bounding_box()["y"] >= height + 200
    assert page.evaluate(pending) == 0

    preview.scroll_into_view_if_needed()
    page.wait_for_function(f"{pending} > 0")
    page.evaluate("window.scrollTo(0, 0)")
    page.wait_for_function(f"{pending} === 0")

    preview.scroll_into_view_if_needed()
    page.wait_for_function(f"{pending} > 0")
    tabs = page.locator('[role="tablist"]').first
    tabs.get_by_role("tab", name="Code", exact=True).click()
    page.wait_for_function(f"{pending} === 0")
    # Shiki's inline style marks the finished highlight, whose own chunks are
    # then loaded and cannot be mistaken for the preview's below.
    expect(
        page.locator("pre.shiki[style]").filter(
            has_text="class Spline(rx.NoSSRComponent):"
        )
    ).to_be_visible()
    tabs.get_by_role("tab", name="View", exact=True).click()
    preview.scroll_into_view_if_needed()
    page.wait_for_function(f"{pending} > 0")
    assert scenes == []
    initial_scripts = len(scripts)

    with page.expect_response("**/scene.splinecode") as scene:
        page.evaluate("""() => {
            for (const [id, callback] of window.previewIdleCallbacks) {
                window.previewIdleCallbacks.delete(id);
                callback({didTimeout: false, timeRemaining: () => 50});
            }
        }""")
    assert scene.value.ok
    expect(page.locator(".docs-demo-preview canvas")).to_be_visible()
    # The deferred import fetched the wrapper's chunk only after the idle callback.
    assert len(scripts) > initial_scripts

    # A loaded preview remounts without waiting for idle time again.
    tabs.get_by_role("tab", name="Code", exact=True).click()
    tabs.get_by_role("tab", name="View", exact=True).click()
    expect(page.locator(".docs-demo-preview canvas")).to_be_visible()
    assert page.evaluate(pending) == 0
    assert errors == []


@pytest.mark.parametrize("idle_callback", [True, False])
def test_spline_preview_loads_automatically(page: Page, idle_callback: bool):
    """Scrolling loads the preview with native idle callbacks or their fallback."""
    page.set_viewport_size({"width": 390, "height": 600})
    if not idle_callback:
        page.add_init_script("delete window.requestIdleCallback")
    page.goto(f"{PREVIEW_URL}/docs/wrapping-react/overview/", wait_until="networkidle")
    expect(page.locator(".docs-demo-preview canvas")).to_have_count(0)
    with page.expect_response("**/scene.splinecode") as scene:
        page.locator(".docs-demo-preview").first.scroll_into_view_if_needed()
    assert scene.value.ok
    expect(page.locator(".docs-demo-preview canvas")).to_be_visible()


@pytest.mark.parametrize("width", [320, 375, 768, 1440])
@pytest.mark.parametrize("route", ["/docs/", "/docs/getting-started/introduction/"])
def test_editorial_header_stays_in_viewport(page: Page, width: int, route: str):
    """Centered page containers must not offset or clip the fixed navigation."""
    page.set_viewport_size({"width": width, "height": 1000})
    response = page.goto(f"{PREVIEW_URL}{route}", wait_until="domcontentloaded")
    assert response.status == 200
    header = page.locator("header")
    expect(header).to_be_visible()
    bounds = header.bounding_box()
    assert bounds["x"] == 0
    assert bounds["width"] == width
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    expect(page.get_by_role("heading", level=1).first).to_be_visible()


@pytest.mark.parametrize("width", [375, 1440])
def test_docs_logo_returns_to_overview(page: Page, width: int):
    """The shared logo returns readers to the docs overview from an article."""
    page.set_viewport_size({"width": width, "height": 1000})
    page.goto(
        f"{PREVIEW_URL}/docs/ai/overview/what-is-reflex-build/",
        wait_until="networkidle",
    )
    logo = page.locator("header").get_by_role("link", name="Docs overview")
    expect(logo).to_have_attribute("href", "/docs/")
    logo.focus()
    page.keyboard.press("Enter")
    expect(page).to_have_url(f"{PREVIEW_URL}/docs/")
    expect(page.locator(".docs-hero")).to_be_visible()


def test_article_theme_preserves_live_example_styles_and_events(page: Page):
    """Editorial type must not overwrite the rendered counter's own heading style."""
    page.goto(
        f"{PREVIEW_URL}/docs/getting-started/introduction/", wait_until="networkidle"
    )
    demo = page.get_by_role("button", name="Increment", exact=True).locator("..")
    value = demo.get_by_role("heading")
    expect(value).to_have_css("font-weight", "400")
    for label, variant in [("Increment", "solid"), ("Decrement", "outline")]:
        expect(demo.get_by_role("button", name=label, exact=True)).to_contain_class(
            f"rt-variant-{variant}"
        )
    before = int(value.inner_text())
    demo.get_by_role("button", name="Increment", exact=True).click()
    expect(value).to_have_text(str(before + 1))


@pytest.mark.parametrize("width", [320, 390])
def test_wide_demo_starts_inside_its_scroll_container(page: Page, width: int):
    """A fixed-width example must not lose its left edge on a narrow screen."""
    page.set_viewport_size({"width": width, "height": 900})
    page.goto(f"{PREVIEW_URL}/docs/library/media/video/", wait_until="networkidle")
    preview = page.locator(".docs-demo-preview")
    video = preview.locator("youtube-video")
    expect(video).to_be_attached()
    assert video.bounding_box()["x"] >= preview.bounding_box()["x"]
    assert preview.evaluate("el => el.scrollWidth > el.clientWidth")
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")


@pytest.mark.parametrize("width", [320, 390])
def test_long_component_names_wrap_inside_the_reading_column(page: Page, width: int):
    """API identifiers must not create a second horizontal page scroller."""
    page.set_viewport_size({"width": width, "height": 900})
    page.goto(
        f"{PREVIEW_URL}/docs/library/overlay/dropdown-menu/", wait_until="networkidle"
    )
    column = page.locator(".docs-reading-column")
    assert column.evaluate("el => el.scrollWidth <= el.clientWidth")
    assert page.locator(".docs-heading").evaluate_all(
        "els => els.every(el => el.getBoundingClientRect().right <= innerWidth - 20)"
    )


def test_low_level_form_example_has_valid_inline_result_markup(page: Page):
    """Inline submitted values must not cause the browser to repair nested paragraphs."""
    errors = []
    page.on("pageerror", lambda error: errors.append(str(error)))
    page.goto(f"{PREVIEW_URL}/docs/library/forms/form/low/", wait_until="networkidle")
    expect(page.get_by_text("Username submitted:", exact=False)).to_be_visible()
    assert not errors


def test_agent_file_links_respect_docs_mount(page: Page):
    """The router adds the docs prefix exactly once to agent-file links."""
    page.goto(f"{PREVIEW_URL}/docs/getting-started/introduction/")
    expect(page.locator('a[href="/docs/llms.txt"]').first).to_have_count(1)
    page.get_by_role("button", name="Copy page options").click()
    link = page.get_by_role("link", name="llms-full.txt", exact=False)
    expect(link).to_have_attribute("href", "/docs/llms-full.txt")
    response = page.request.get(f"{PREVIEW_URL}/docs/llms-full.txt")
    assert response.status == 200
    assert "# Reflex Documentation" in response.text()


@pytest.mark.parametrize("width", [320, 375, 768, 1024, 1279, 1280, 1440])
def test_navbar_controls_fit_and_search_opens(page: Page, width: int):
    """Keep every visible navbar control inside the viewport at both breakpoints."""
    page.set_viewport_size({"width": width, "height": 900})
    page.goto(f"{PREVIEW_URL}/docs/", wait_until="networkidle")
    header = page.locator("header")
    overview = header.get_by_role("link", name="Overview", exact=True)
    menu = header.get_by_label("Toggle navigation menu")
    if width < 1280:
        expect(overview).not_to_be_visible()
        expect(menu).to_be_visible()
        menu.click()
        expect(menu.locator("..")).to_have_attribute("open", "")
        navigation = page.get_by_role("navigation", name="Documentation navigation")
        expect(navigation).to_have_css("position", "fixed")
        bounds = navigation.bounding_box()
        assert bounds["x"] == 0
        assert bounds["width"] == width
        assert (
            bounds["y"] == header.bounding_box()["y"] + header.bounding_box()["height"]
        )
        for label, href in (
            ("Overview", "/docs/"),
            ("Platform", "/docs/platform/"),
            ("Framework", "/docs/getting-started/introduction/"),
            ("XY Charts", "/docs/xy/"),
        ):
            link = navigation.get_by_role("link", name=label, exact=True)
            expect(link).to_be_visible()
            expect(link).to_have_attribute("href", href)
        # The menu marks the same build-time tab as the desktop links.
        expect(navigation.locator('a[aria-current="page"]')).to_have_text("Overview")
        menu.click()
    else:
        expect(overview).to_be_visible()
        expect(menu).not_to_be_visible()
    for control in header.locator("a:visible, button:visible, summary:visible").all():
        bounds = control.bounding_box()
        assert bounds["x"] >= 0
        assert bounds["x"] + bounds["width"] <= width + 1
    search = page.get_by_role("button", name="Search docs", exact=True)
    expect(search).to_have_css("border-radius", "999px")
    if width < 1280:
        expect(search.locator("svg")).to_have_css("width", "20px")
    search.click()
    expect(page.get_by_role("dialog")).to_be_visible()
    if width <= 640:
        search_input = page.get_by_role("combobox")
        assert search_input.evaluate("""async input => {
            await document.fonts.ready;
            const placeholder = getComputedStyle(input, "::placeholder");
            const context = document.createElement("canvas").getContext("2d");
            context.font = `${placeholder.fontWeight} ${placeholder.fontSize} ${placeholder.fontFamily}`;
            return context.measureText(input.placeholder).width <= input.clientWidth;
        }""")
    page.keyboard.press("Escape")
    expect(page.get_by_role("dialog")).to_have_count(0)
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")


def test_announcement_dismissal_and_search_shortcuts(page: Page):
    """Dismissal reclaims header space and both search shortcuts open the dialog."""
    page.goto(f"{PREVIEW_URL}/docs/", wait_until="networkidle")
    page.get_by_role("button", name="Dismiss announcement").click()
    expect(page.locator("[data-announcement]")).not_to_be_visible()
    expect(page.locator("header")).to_have_css("background-image", "none")
    assert page.locator("header").bounding_box()["y"] == 0
    for key in ("Meta+k", "Control+k"):
        page.keyboard.press(key)
        expect(page.get_by_role("dialog")).to_be_visible()
        page.keyboard.press("Escape")
        expect(page.get_by_role("dialog")).to_have_count(0)


def test_feedback_fields_have_visible_focus_in_forced_colors(page: Page):
    """System colors must leave a keyboard focus indicator on both feedback fields."""
    page.set_viewport_size({"width": 1440, "height": 900})
    page.emulate_media(forced_colors="active")
    page.goto(f"{PREVIEW_URL}/docs/getting-started/introduction/")
    page.get_by_role("button", name="Send feedback", exact=True).click()
    form = page.locator(".docs-feedback-content")
    expect(form.get_by_role("button", name="Send feedback")).to_have_css(
        "border-radius", "999px"
    )
    feedback = form.get_by_role("textbox", name="Feedback", exact=True)
    email = form.get_by_role("textbox", name="Contact email (optional)")
    page.keyboard.press("Tab")
    for field, surface in ((feedback, feedback), (email, email.locator(".."))):
        field.focus()
        expect(field).to_be_focused()
        expect(surface).to_have_css("outline-style", "solid")
        expect(surface).to_have_css("outline-width", "2px")


@pytest.mark.parametrize("width", [320, 375, 1440])
def test_footer_links_newsletter_and_theme(page: Page, width: int):
    """Marketing footer links, native email validation, and theme controls work."""
    page.set_viewport_size({"width": width, "height": 1000})
    page.goto(f"{PREVIEW_URL}/docs/", wait_until="networkidle")
    footer = page.locator("footer")
    expect(footer.get_by_role("link", name="Blog", exact=False)).to_have_attribute(
        "href", "https://reflex.dev/blog/"
    )
    expect(footer.get_by_role("heading", name="Industries", exact=True)).to_be_visible()
    expect(footer.get_by_role("link", name="Workflows", exact=True)).to_have_attribute(
        "href", "https://reflex.dev/workflows/"
    )
    email = footer.get_by_label("Email address", exact=True)
    expect(email.locator("..")).to_have_css("border-radius", "999px")
    expect(email.locator("..")).to_have_css(
        "height", "36px" if width >= 640 else "44px"
    )
    subscribe = footer.get_by_role("button", name="Subscribe to updates", exact=True)
    expect(subscribe).to_have_css("border-radius", "999px")
    subscribe.click()
    assert email.evaluate("el => el.validity.valueMissing")
    expect(email).to_be_focused()
    before = page.locator("header").evaluate(
        "el => getComputedStyle(el).backgroundColor"
    )
    theme = footer.get_by_role("group", name="Color theme")
    expect(theme).to_have_css("border-radius", "999px")
    dark = theme.get_by_role("button", name="Toggle dark color mode", exact=True)
    expect(dark).to_have_css("border-radius", "999px")
    dark.click()
    expect(dark).to_have_attribute("aria-pressed", "true")
    expect(page.locator("header")).not_to_have_css("background-color", before)
    expect(page.locator("header")).to_have_css("background-image", "none")
    expect(subscribe).to_have_css("background-color", "rgb(244, 243, 242)")
    secondary = page.locator(".docs-cta .dl-action-secondary")
    expect(secondary).to_have_css("background-color", "rgba(255, 255, 255, 0.05)")
    expect(secondary).to_have_css(
        "box-shadow", "rgba(255, 255, 255, 0.27) 0px 0px 0px 1px inset"
    )
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")


@pytest.mark.parametrize("width", [320, 390, 1440])
def test_landing_actions_match_marketing_homepage(page: Page, width: int):
    """Keep the closing actions compact and every action visibly focusable."""
    page.set_viewport_size({"width": width, "height": 1000})
    page.add_init_script("localStorage.setItem('theme', 'light')")
    page.goto(f"{PREVIEW_URL}/docs/")
    cta = page.locator(".docs-cta")
    install = cta.get_by_role("button", name="Copy pip install reflex", exact=True)
    introduction = cta.get_by_role("link", name="Read the introduction", exact=True)
    expect(cta.locator(".dl-actions")).to_have_css(
        "gap", "8px" if width >= 640 else "10px"
    )
    page.keyboard.press("Tab")
    for action, size in ((install, "14px"), (introduction, "16px")):
        expect(action).to_have_css("height", "44px")
        expect(action).to_have_css("padding-inline-start", "20px")
        expect(action).to_have_css("font-size", size)
        action.focus()
        expect(action).to_have_css("outline-style", "solid")
    for title in ("Platform", "Python Framework"):
        action = page.locator(".docs-hero").get_by_role("link", name=title, exact=True)
        action.focus()
        assert (
            action.evaluate("el => getComputedStyle(el, '::after').outlineStyle")
            == "solid"
        )
    secondary = page.locator(".docs-cta .dl-action-secondary")
    secondary.hover()
    expect(secondary).to_have_css("background-color", "rgb(239, 237, 233)")
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")


@pytest.mark.parametrize("width", [375, 1024, 1440, 1920])
def test_landing_content_matches_footer_gutters(page: Page, width: int):
    """The hero, link directories, and footer share their content edges."""
    page.set_viewport_size({"width": width, "height": 1000})
    page.goto(f"{PREVIEW_URL}/docs/", wait_until="networkidle")
    edges = page.locator(
        ".dl-hero-heading, .dl-directory, .dl-footer-columns"
    ).evaluate_all(
        "els => els.map(el => {const r=el.getBoundingClientRect(), s=getComputedStyle(el); return [r.left+parseFloat(s.paddingLeft), r.right-parseFloat(s.paddingRight)];})"
    )
    assert len(edges) == 4
    for left, right in edges[1:]:
        assert abs(left - edges[0][0]) <= 1
        assert abs(right - edges[0][1]) <= 1


def test_cta_and_framework_links_keep_native_destinations(page: Page):
    """The current framework cards and closing actions expose working native links."""
    page.goto(f"{PREVIEW_URL}/docs/", wait_until="networkidle")
    introduction = page.locator(".docs-cta").get_by_role(
        "link", name="Read the introduction", exact=True
    )
    expect(introduction).to_have_attribute(
        "href", "/docs/getting-started/introduction/"
    )
    link = page.get_by_role("link", name="Data Display", exact=True)
    expect(link).to_have_attribute("href", "/docs/library/data-display/")
    link.focus()
    page.keyboard.press("Enter")
    expect(page).to_have_url(f"{PREVIEW_URL}/docs/library/data-display/")
    expect(page.get_by_role("heading", level=1)).to_be_visible()


@pytest.mark.parametrize("theme", ["light", "dark"])
def test_landing_install_button_copies_the_command(page: Page, theme: str):
    """The closing install button writes its command and confirms it politely."""
    page.context.grant_permissions(["clipboard-read", "clipboard-write"])
    page.add_init_script(f"localStorage.setItem('theme', '{theme}')")
    page.goto(f"{PREVIEW_URL}/docs/", wait_until="networkidle")
    cta = page.locator(".docs-cta")
    button = cta.get_by_role("button", name="Copy pip install reflex", exact=True)
    button.focus()
    page.keyboard.press("Enter")
    expect(cta.get_by_role("status")).to_have_text("Copied")
    assert page.evaluate("navigator.clipboard.readText()") == "pip install reflex"
    expect(button.locator(".dl-copied-icon")).to_be_visible()
    expect(cta.get_by_role("status")).to_have_text("")
    expect(button.locator(".dl-copy-icon")).to_be_visible()


@pytest.mark.parametrize(
    ("route", "sample", "label"),
    [
        ("getting-started/installation", ".code-block:has(button)", True),
        ("api-reference/app", ".api-code:has(button)", True),
        ("api-reference/event-triggers", ".api-code:has(button)", True),
        ("events/events-overview", "[data-language='python'] > .code-block", False),
    ],
)
def test_code_copy_button_reports_its_result(
    page: Page, route: str, sample: str, label: bool
):
    """Code samples confirm a copy, report a refused one, then reset."""
    page.add_init_script("""
        window.written = [];
        Object.defineProperty(navigator, "clipboard", {value: {
            writeText: async text => {
                if (window.refuse) throw new Error("denied");
                window.written.push(text);
            },
        }});
    """)
    page.goto(f"{PREVIEW_URL}/docs/{route}/", wait_until="networkidle")
    card = page.locator(".docs-reading-column").locator(sample).first
    card.hover()
    button = card.get_by_role("button", name="Copy code", exact=True)
    status = card.get_by_role("status")
    drawn = "el => getComputedStyle(el, '::after').content"
    for refused, state, text, message in (
        (False, "copied", "Copied", "Copied"),
        (True, "failed", "Try again", "The code could not be copied. Try again."),
    ):
        page.evaluate("refuse => { window.refuse = refuse; }", refused)
        button.click()
        expect(button).to_have_attribute("data-copy-state", state)
        expect(status).to_have_text(message)
        expect(button.locator("svg:visible")).to_have_count(1)
        assert button.evaluate(drawn) == (f'"{text}"' if label else "none")
        expect(button).not_to_have_attribute("data-copy-state", state)
        expect(status).to_have_text("")
        assert button.evaluate(drawn) == ('"Copy"' if label else "none")
    written = page.evaluate("window.written")
    assert len(written) == 1
    assert written[0].strip() == card.locator("pre").inner_text().strip()


def test_navbar_announces_selected_section(page: Page):
    """The selected navbar section stays accessible after client navigation."""
    page.set_viewport_size({"width": 1440, "height": 1000})
    page.goto(f"{PREVIEW_URL}/docs/", wait_until="networkidle")
    header = page.locator("header")
    for label, path in (
        ("Overview", "/docs/"),
        ("Framework", "/docs/getting-started/introduction/"),
        ("Platform", "/docs/platform/"),
    ):
        header.get_by_role("link", name=label, exact=True).click()
        expect(page).to_have_url(f"{PREVIEW_URL}{path}")
        # The closed mobile menu carries the same mark; only the visible tab counts.
        expect(header.locator('a[aria-current="page"]:visible')).to_have_text(label)


def test_homepage_quick_links_and_guides(page: Page):
    """Reference links and tutorial cards should offer distinct destinations."""
    page.goto(f"{PREVIEW_URL}/docs/")
    quick_links = page.get_by_role("navigation", name="Quick links")
    expect(quick_links.get_by_role("link")).to_have_count(4)
    for name, path in (
        ("Integrations", "/docs/ai/integrations/overview/"),
        ("API reference", "/docs/api-reference/"),
        ("AI agent tools", "/docs/ai/integrations/agent-toolkit/"),
        ("Changelog", "/docs/changelog/"),
    ):
        expect(quick_links.get_by_role("link", name=name)).to_have_attribute(
            "href", path
        )
    targets = page.locator("main section h3 > a").evaluate_all(
        "links => links.map(link => link.getAttribute('href'))"
    )
    assert len(targets) == len(set(targets))
    assert "/docs/hosting/self-hosting/" in targets


@pytest.mark.parametrize(
    ("motion", "drop"),
    [("no-preference", "matrix(1, 0, 0, 1, 0, 55)"), ("reduce", "none")],
)
def test_topic_drawing_moves_only_while_hovered(page: Page, motion: str, drop: str):
    """Hovering a topic moves its drawing unless the reader prefers less motion."""
    page.emulate_media(reduced_motion=motion)
    page.goto(f"{PREVIEW_URL}/docs/", wait_until="networkidle")
    topic = page.locator(".dl-topic").filter(has_text="Extend")
    block = topic.locator(".dl-art-block")
    expect(block).to_have_css("transform", "none")
    topic.hover()
    expect(block).to_have_css("transform", drop)
    page.mouse.move(0, 0)
    expect(block).to_have_css("transform", "none")


@pytest.mark.parametrize(
    ("motion", "opacities"), [("no-preference", ["0", "1"]), ("reduce", ["1", "0"])]
)
@pytest.mark.parametrize(
    ("card", "value"),
    [
        (".dl-guide:has(.dl-state)", "code .dl-swap > span"),
        (".dl-path-card[data-tone='platform']", ".dl-ask .dl-swap > span"),
        (".dl-path-card[data-tone='framework']", ".dl-counter-body .dl-swap > span"),
    ],
)
def test_guide_preview_steps_on_only_while_hovered(
    page: Page, motion: str, opacities: list[str], card: str, value: str
):
    """A hovered preview shows its next value unless the reader prefers less motion."""
    page.emulate_media(reduced_motion=motion)
    page.goto(f"{PREVIEW_URL}/docs/", wait_until="networkidle")
    guide = page.locator(card)
    count = guide.locator(value)
    expect(count).to_have_count(2)
    guide.hover()
    for number, opacity in zip(count.all(), opacities, strict=True):
        expect(number).to_have_css("opacity", opacity)
    page.mouse.move(0, 0)
    for number, opacity in zip(count.all(), ["1", "0"], strict=True):
        expect(number).to_have_css("opacity", opacity)


def test_navigation_drawer_closes_from_where_it_is(page: Page):
    """Closing the drawer while it opens slides it back without a jump to the top."""
    page.set_viewport_size({"width": 390, "height": 844})
    page.goto(f"{PREVIEW_URL}/docs/getting-started/introduction/")
    trigger = page.get_by_role("button", name="Open documentation navigation")
    trigger.click()
    drawer = page.locator(".docs-sidebar-drawer")
    drawer.wait_for()
    page.evaluate(
        """() => {
          const drawer = document.querySelector('.docs-sidebar-drawer');
          window.closingTops = [];
          const track = () => {
            if (!drawer.isConnected) return;
            if (drawer.dataset.state === 'closed') {
              window.closingTops.push(drawer.getBoundingClientRect().top);
            }
            requestAnimationFrame(track);
          };
          track();
        }"""
    )
    page.keyboard.press("Escape")
    expect(drawer).to_have_count(0)
    expect(trigger).to_be_focused()
    tops = page.evaluate("window.closingTops")
    assert len(tops) > 3
    assert tops == sorted(tops)


def test_callout_opens_at_once(page: Page):
    """A callout has no height animation that could restart when reversed."""
    page.goto(f"{PREVIEW_URL}/docs/getting-started/installation/")
    callout = page.locator(".docs-callout:has(.AccordionTrigger)").first
    callout.locator(".AccordionTrigger").click()
    expect(callout.locator(".AccordionContent")).to_have_css("animation-name", "none")


def test_search_opens_without_an_animation(page: Page):
    """Search is opened from the keyboard, so its dialog appears at once."""
    page.goto(f"{PREVIEW_URL}/docs/", wait_until="networkidle")
    page.keyboard.press("ControlOrMeta+k")
    expect(page.locator(".ReflexSearch-dialog")).to_have_css("animation-name", "none")
