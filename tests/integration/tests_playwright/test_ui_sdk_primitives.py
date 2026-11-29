"""A primitive of UI SDK defined in Python, in a real app, in dev and prod.

The app opts in to UI SDK beside rx.ui, so it has an app of its own: the
shared app of ``test_ui_components.py`` checks what an app of rx.ui alone
ships.
"""

from collections.abc import Generator

import pytest
from playwright.sync_api import Browser, Page, expect

from reflex.testing import AppHarness, AppHarnessProd


def UISDKApp():
    """UI SDK's star rating of "Compose Behaviors", defined in Python, twice."""
    from reflex_components_ui_sdk import UISDKPlugin, core, define_primitive, js, slot

    import reflex as rx

    def api(context):
        change = js.const("change", core.createChange(context))
        roving = js.const(
            "roving",
            core.createRovingFocus(
                context,
                slot="star",
                key="focused",
                remember=False,
                preferred=lambda star: js.number(star.key) == context.store.get().value,
                claims=lambda state, star: js.cond(
                    state.value, js.number(star.key) == state.value, star.key == "1"
                ),
                orientation=lambda: "both",
                loop=lambda: True,
            ),
        )

        def keydown(event, el):
            moved = js.const("moved", roving.keydown(event, el))
            return js.cond(
                moved,
                change(
                    "value",
                    js.number(moved.key),
                    reason="list-navigation",
                    event=event,
                ),
            )

        return {
            "roving": roving,
            "rate": lambda value, event: change(
                "value", value, reason="item-press", event=event
            ),
            "keydown": keydown,
        }

    rating = define_primitive(
        "star-rating",
        options={
            "value": "number",
            "default_value": "number",
            "on_value_change": "callback",
        },
        controlled=["value"],
        state=lambda options: {
            "value": js.coalesce(options.value, options.default_value, 0),
            "focused": None,
        },
        api=api,
        slots={
            "root": slot(role="radiogroup"),
            "star": slot(
                props={"value": "string"},
                role="radio",
                focus="roving",
                attrs=lambda state, part: {
                    "type": "button",
                    "aria-checked": js.string(js.number(part.key) == state.value),
                    "tabindex": part.api.roving.tab_index(state, part),
                    "data-filled": js.cond(js.number(part.key) <= state.value, ""),
                },
                press=lambda part, event: part.api.rate(js.number(part.key), event),
                on={
                    "keydown": lambda event, part: js.cond(
                        part.el, part.api.keydown(event, part.el)
                    )
                },
                bind=lambda el, part: part.api.roving.bind(el, part),
            ),
        },
    )
    parts = rating.create_parts(root="div", star="button")

    star_style = {
        "color": {
            "default": "rgb(128, 128, 128)",
            "[data-filled]": rx.ui.tokens.accent[9],
        },
    }

    class RatingState(rx.State):
        stars: int = 2
        reason: str = ""

        @rx.event
        def set_stars(self, value: int, details: dict[str, str]):
            self.stars = value
            self.reason = f"{details['reason']} {details['source']}"

    def stars(**props):
        return parts.root(
            *[
                parts.star(
                    "★",
                    value=str(n),
                    aria_label=f"{n} star{'s' if n > 1 else ''}",
                    style=star_style,
                )
                for n in range(1, 6)
            ],
            display="flex",
            **props,
        )

    def index():
        return rx.ui.theme(
            rx.ui.button("Before", id="before"),
            stars(id="uncontrolled", aria_label="Uncontrolled", default_value=3),
            stars(
                id="controlled",
                aria_label="Controlled",
                value=RatingState.stars,
                on_value_change=RatingState.set_stars,
            ),
            rx.ui.text(RatingState.stars, id="stars"),
            rx.ui.text(RatingState.reason, id="reason"),
            # The tests wait for the page to be hydrated.
            rx.ui.text(rx.cond(rx.State.is_hydrated, "ready", "loading"), id="ready"),
            accent_color="ruby",
        )

    app = rx.App()
    app.add_page(index)
    config = rx.config.get_config()
    config.plugins = [rx.plugins.UIPlugin(), UISDKPlugin()]


@pytest.fixture(scope="module")
def sdk_app(
    app_harness_env: type[AppHarness], tmp_path_factory: pytest.TempPathFactory
) -> Generator[AppHarness, None, None]:
    """Run the app in dev or prod.

    Args:
        app_harness_env: AppHarness (dev) or AppHarnessProd (prod).
        tmp_path_factory: pytest fixture for creating temporary directories.

    Yields:
        The running harness.
    """
    name = f"ui_sdk_{app_harness_env.__name__.lower()}"
    with app_harness_env.create(
        root=tmp_path_factory.mktemp(name), app_name=name, app_source=UISDKApp
    ) as harness:
        assert harness.app_instance is not None, "app is not running"
        yield harness


# The stars of each rating as the server renders them: checked, tab index and
# filled, the controlled one from the state's first value.
SERVER_STARS = {
    "uncontrolled": [
        ("false", "-1", True),
        ("false", "-1", True),
        ("true", "0", True),
        ("false", "-1", False),
        ("false", "-1", False),
    ],
    "controlled": [
        ("false", "-1", True),
        ("true", "0", True),
        ("false", "-1", False),
        ("false", "-1", False),
        ("false", "-1", False),
    ],
}

READ_STARS = """(id) => [...document.querySelectorAll(`#${id} [data-slot=star-rating-star]`)]
    .map((star) => [star.getAttribute("aria-checked"), star.getAttribute("tabindex"),
        star.hasAttribute("data-filled")])"""


def _stars(page: Page, rating: str) -> list[tuple[str, str, bool]]:
    """Read the state of the stars of a rating from their attributes.

    Args:
        page: The page.
        rating: The id of the rating.

    Returns:
        The ``aria-checked``, ``tabindex`` and whether ``data-filled`` is set,
        of each star.
    """
    return [tuple(star) for star in page.evaluate(READ_STARS, rating)]


def _checked(value: int) -> list[tuple[str, str, bool]]:
    """Get the stars of a rating of a value that has the focus or the tab stop.

    Args:
        value: The value.

    Returns:
        The state of each star.
    """
    return [
        ("true" if n == value else "false", "0" if n == value else "-1", n <= value)
        for n in range(1, 6)
    ]


def test_server_render(sdk_app: AppHarness, browser: Browser):
    """The prerendered page has the parts' attributes and styles before any script."""
    if not isinstance(sdk_app, AppHarnessProd):
        pytest.skip("only a production build is prerendered")
    assert sdk_app.frontend_url is not None
    context = browser.new_context(java_script_enabled=False)
    try:
        page = context.new_page()
        page.goto(sdk_app.frontend_url)
        assert {rating: _stars(page, rating) for rating in SERVER_STARS} == (
            SERVER_STARS
        )
        root = page.locator("#uncontrolled")
        assert (root.get_attribute("role"), root.get_attribute("data-slot")) == (
            "radiogroup",
            "star-rating",
        )
        colors = page.evaluate(
            "[...document.querySelectorAll('#uncontrolled button')]"
            ".map((star) => getComputedStyle(star).color)"
        )
        # Filled stars take the theme's ruby accent, the others the base color.
        assert colors == [
            "rgb(229, 70, 102)",
            "rgb(229, 70, 102)",
            "rgb(229, 70, 102)",
            "rgb(128, 128, 128)",
            "rgb(128, 128, 128)",
        ]
    finally:
        context.close()


def test_keyboard(sdk_app: AppHarness, page: Page):
    """One tab stop on the selected star, and arrows, Home and End choose another."""
    assert sdk_app.frontend_url is not None
    page.goto(sdk_app.frontend_url)
    expect(page.locator("#ready")).to_have_text("ready")
    page.locator("#before").focus()
    page.keyboard.press("Tab")
    expect(page.locator("#uncontrolled [aria-label='3 stars']")).to_be_focused()
    page.keyboard.press("ArrowRight")
    expect(page.locator("#uncontrolled [aria-label='4 stars']")).to_be_focused()
    assert _stars(page, "uncontrolled") == _checked(4)
    page.keyboard.press("ArrowDown")
    page.keyboard.press("ArrowDown")
    # The last star wraps around to the first.
    assert _stars(page, "uncontrolled") == _checked(1)
    page.keyboard.press("End")
    assert _stars(page, "uncontrolled") == _checked(5)
    page.keyboard.press("ArrowLeft")
    page.keyboard.press("ArrowUp")
    assert _stars(page, "uncontrolled") == _checked(3)
    # Tab leaves the group, to the selected star of the next one.
    page.keyboard.press("Tab")
    expect(page.locator("#controlled [aria-label='2 stars']")).to_be_focused()


def test_state_binding(sdk_app: AppHarness, page: Page):
    """A controlled rating sends each change to the state and shows what it holds."""
    assert sdk_app.frontend_url is not None
    page.goto(sdk_app.frontend_url)
    expect(page.locator("#ready")).to_have_text("ready")
    expect(page.locator("#stars")).to_have_text("2")
    page.locator("#controlled [aria-label='5 stars']").click()
    expect(page.locator("#stars")).to_have_text("5")
    expect(page.locator("#reason")).to_have_text("item-press mouse")
    assert _stars(page, "controlled") == _checked(5)
    page.keyboard.press("Home")
    expect(page.locator("#stars")).to_have_text("1")
    expect(page.locator("#reason")).to_have_text("list-navigation keyboard")
    assert _stars(page, "controlled") == _checked(1)
    # The uncontrolled rating keeps its own value.
    assert _stars(page, "uncontrolled") == _checked(3)
