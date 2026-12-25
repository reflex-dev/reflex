"""The looks of rx.ui in a real app: UI SDK's own, and none."""

from __future__ import annotations

import functools
from collections.abc import Generator

import pytest
from playwright.sync_api import Page, expect

from reflex.testing import AppHarness


def LooksApp(look: str, own: bool = False):
    """An app of a few components, under a look.

    Args:
        look: The look of the app.
        own: Whether the theme has a design of the app's own: its own color,
            background, fonts, tokens and no shadows, with a menu, a dialog
            and radio buttons to show them over the page; and a primitive of
            UI SDK of its own, wrapped.
    """
    import textwrap
    from pathlib import Path
    from typing import ClassVar

    from reflex_base.event import passthrough_event_spec
    from reflex_base.vars.base import Var
    from reflex_base.vars.function import FunctionStringVar
    from reflex_components_ui.color_scheme import COLOR_SCHEME
    from reflex_components_ui.event import with_details
    from reflex_components_ui.style import ComponentStyles

    import reflex as rx

    class Preferences(rx.ui.SDKComponent):
        """UI SDK's preferences, which put the color scheme on the page."""

        library = rx.ui.SDKComponent.entry("preferences")
        tag = "Preferences"

        preferences: rx.Var[list]

    # A primitive of the app's own, beside this module, as the docs write it.
    js = Path(__file__).parent / "js"
    js.mkdir(exist_ok=True)
    (js / "mute.js").write_text(
        textwrap.dedent(
            """\
        import { createChange, definePrimitive } from "@ui-sdk/core";

        export const muteButton = definePrimitive({
          name: "mute-button",
          options: { muted: "boolean", defaultMuted: "boolean", onMutedChange: "callback" },
          controlled: ["muted"],
          state: (options) => ({ muted: options.muted ?? options.defaultMuted ?? false }),
          sync: (options) => (options.muted === undefined ? {} : { muted: options.muted }),
          api: (context) => {
            const change = createChange(context);
            return {
              toggle: (event) =>
                change("muted", !context.store.get().muted, { reason: "press", event }),
            };
          },
          slots: (slot) => ({
            root: slot({
              attrs: (state) => ({
                type: "button",
                "aria-pressed": String(state.muted),
                "data-muted": state.muted ? "" : undefined,
              }),
              press: ({ api }, event) => api.toggle(event),
            }),
          }),
        });
        """
        )
    )
    (js / "mute_button.jsx").write_text(
        textwrap.dedent(
            """\
        import { usePart, usePrimitive } from "@ui-sdk/react/primitive";
        import { muteButton } from "./mute.js";

        export function MuteButton({ muted, defaultMuted, onMutedChange, ...props }) {
          const handle = usePrimitive(muteButton, { muted, defaultMuted, onMutedChange });
          return usePart(handle, "root", {}, props, "button");
        }
        """
        )
    )

    class MuteButton(rx.ui.SDKComponent):
        """A primitive of the app's own, wrapped."""

        library = rx.ui.js.module("js/mute_button.jsx").specifier
        tag = "MuteButton"

        muted: rx.Var[bool]
        on_muted_change: rx.EventHandler[with_details(passthrough_event_spec(bool))]

        styles: ClassVar[ComponentStyles] = {
            "base": {
                "color": {"default": "rgb(1, 1, 1)", "[data-muted]": "rgb(9, 9, 9)"}
            },
        }

    class LooksState(rx.State):
        name: rx.Field[str] = rx.field("")
        muted: rx.Field[bool] = rx.field(False)
        sources: rx.Field[list[str]] = rx.field(default_factory=list)

        @rx.event
        def set_muted(self, muted: bool, details: rx.ui.ChangeDetails):
            self.muted = muted
            self.sources.append(details["reason"])

        @rx.event
        def set_name(self, value: str):
            self.name = value

    def index():
        return rx.el.main(
            rx.ui.button("Save", id="save"),
            rx.ui.input(placeholder="Name", id="name"),
            rx.el.label(rx.ui.checkbox(default_checked=True, id="alerts"), "Alerts"),
            rx.ui.segmented_control.root(
                rx.ui.segmented_control.item("List", value="list"),
                rx.ui.segmented_control.item("Grid", value="grid"),
                default_value="grid",
                id="view",
            ),
            rx.ui.badge("New", id="new"),
            # Bound to state, a text control is rendered by the wrapper that
            # keeps what is typed.
            rx.ui.input(
                value=LooksState.name, on_change=LooksState.set_name, id="bound"
            ),
            rx.ui.text_area(
                value=LooksState.name, on_change=LooksState.set_name, id="notes"
            ),
            rx.ui.progress(value=40, id="progress"),
            rx.ui.card("Plan", id="plan"),
            rx.ui.box(
                rx.ui.button("Saved", id="saved", disabled=True),
                slots={
                    "button": {
                        "background_color": {
                            "default": "rgb(1, 2, 3)",
                            "[data-disabled]": "rgb(4, 5, 6)",
                        }
                    }
                },
            ),
            Preferences.create(
                rx.el.button("Toggle", on_click=rx.toggle_color_mode, id="toggle-mode"),
                rx.el.button(
                    "Dark scheme",
                    # The scheme's own `set`, as UI SDK's code calls it.
                    on_click=FunctionStringVar.create(
                        f"() => {COLOR_SCHEME!s}.set('dark')",
                        _var_data=COLOR_SCHEME._get_all_var_data(),
                    ),
                    id="dark-scheme",
                ),
                preferences=Var(
                    f"[{COLOR_SCHEME!s}]", _var_data=COLOR_SCHEME._get_all_var_data()
                ),
            ),
            rx.el.span(rx.color_mode, id="color-mode"),
            rx.ui.visually_hidden("For screen readers", id="hidden"),
            *(
                [
                    rx.ui.dropdown_menu.root(
                        rx.ui.dropdown_menu.trigger(
                            rx.ui.button("Options", id="menu-trigger")
                        ),
                        rx.ui.dropdown_menu.content(
                            rx.ui.dropdown_menu.item("Edit", id="menu-item"),
                            id="menu",
                        ),
                    ),
                    rx.ui.dialog.root(
                        rx.ui.dialog.trigger(rx.ui.button("Open", id="dialog-trigger")),
                        rx.ui.dialog.content(
                            rx.ui.dialog.title("Welcome"),
                            rx.ui.dialog.close(rx.ui.button("Close")),
                            id="dialog",
                        ),
                    ),
                    rx.ui.radio_group(["One", "Two"], variant="classic", id="radios"),
                    rx.ui.select(["Apple", "Pear"], aria_label="Fruit", id="select"),
                    MuteButton.create(
                        "Mute",
                        muted=LooksState.muted,
                        on_muted_change=LooksState.set_muted,
                        id="mute",
                    ),
                    rx.el.span(LooksState.sources.to_string(), id="mute-sources"),
                    rx.ui.button("Notify", on_click=rx.ui.toast("Saved"), id="notify"),
                ]
                if own
                else []
            ),
            rx.el.span("ready", id="ready"),
        )

    app = rx.App()
    app.add_page(index)

    config = rx.config.get_config()
    config.plugins = [
        rx.plugins.UIPlugin(  # pyright: ignore[reportPrivateImportUsage]
            theme=rx.ui.Theme(
                look=look,  # pyright: ignore[reportArgumentType]
                accent_color="#D9480F" if own else "indigo",
                slots={"card": {"padding_left": "21px"}},
                **(
                    {
                        "background": ("#F5F1E8", "#14161A"),
                        "fonts": {"body": "Georgia", "code": "Courier New"},
                        "tokens": {"--radius-2": "2px", "--brand-gap": "7px"},
                        "shadows": "none",
                    }
                    if own
                    else {}
                ),
            )
        )
    ]


def _run(
    app_harness_env: type[AppHarness],
    tmp_path_factory: pytest.TempPathFactory,
    look: str,
    own: bool = False,
) -> Generator[AppHarness, None, None]:
    """Run the app under a look, in dev or prod.

    Args:
        app_harness_env: AppHarness (dev) or AppHarnessProd (prod).
        tmp_path_factory: pytest fixture for creating temporary directories.
        look: The look of the app.
        own: Whether the theme has a design of the app's own.

    Yields:
        The running harness.
    """
    name = (
        f"ui_look_{look.replace('-', '_')}{'_own' if own else ''}_"
        f"{app_harness_env.__name__.lower()}"
    )
    with app_harness_env.create(
        root=tmp_path_factory.mktemp(name),
        app_name=name,
        app_source=functools.partial(LooksApp, look=look, own=own),
    ) as harness:
        assert harness.app_instance is not None, "app is not running"
        yield harness


@pytest.fixture(scope="module")
def ui_sdk_app(
    app_harness_env: type[AppHarness], tmp_path_factory: pytest.TempPathFactory
) -> Generator[AppHarness, None, None]:
    """Run the app under UI SDK's look.

    Args:
        app_harness_env: AppHarness (dev) or AppHarnessProd (prod).
        tmp_path_factory: pytest fixture for creating temporary directories.

    Yields:
        The running harness.
    """
    yield from _run(app_harness_env, tmp_path_factory, "ui-sdk")


@pytest.fixture(scope="module")
def no_look_app(
    app_harness_env: type[AppHarness], tmp_path_factory: pytest.TempPathFactory
) -> Generator[AppHarness, None, None]:
    """Run the app under no look.

    Args:
        app_harness_env: AppHarness (dev) or AppHarnessProd (prod).
        tmp_path_factory: pytest fixture for creating temporary directories.

    Yields:
        The running harness.
    """
    yield from _run(app_harness_env, tmp_path_factory, "none")


@pytest.fixture(scope="module", params=["radix", "ui-sdk"])
def own_theme_app(
    request: pytest.FixtureRequest,
    app_harness_env: type[AppHarness],
    tmp_path_factory: pytest.TempPathFactory,
) -> Generator[AppHarness, None, None]:
    """Run the app with a design of its own, under Radix's look and UI SDK's.

    Args:
        request: Which look.
        app_harness_env: AppHarness (dev) or AppHarnessProd (prod).
        tmp_path_factory: pytest fixture for creating temporary directories.

    Yields:
        The running harness.
    """
    yield from _run(app_harness_env, tmp_path_factory, request.param, own=True)


# What each element computes to, by selector: a few properties of its look.
LOOK = """selectors => Object.fromEntries(selectors.map(selector => {
  const style = getComputedStyle(document.querySelector(selector));
  return [selector, [style.backgroundColor, style.borderTopWidth, style.borderTopStyle, style.paddingLeft]];
}))"""

# Whether a stylesheet of the page defines a step of the accent's scale, or
# of the gray that matches it: the scales the theme imports under Radix's look.
# A rule may use one, as Reflex's own badge of a production build does.
NAMES_A_SCALE = """() => [...document.styleSheets].some(sheet => {
  try { return [...sheet.cssRules].some(rule => /--(indigo|slate)-\\d+\\s*:/.test(rule.cssText)); }
  catch { return false; }
})"""


def test_ui_sdks_look_draws_the_components_from_the_theme(
    ui_sdk_app: AppHarness, page: Page
):
    """Under UI SDK's look, its stylesheet and rx.ui's tables draw the components from UI SDK's tokens, which the theme sets: indigo is the primary.

    No scale of Radix Themes is in the page.
    """
    assert ui_sdk_app.frontend_url is not None
    page.goto(ui_sdk_app.frontend_url)
    expect(page.locator("#ready")).to_have_text("ready")
    assert page.evaluate(
        LOOK, ["#save", "[data-slot=input-group]", "#alerts", "#new"]
    ) == {
        # A solid button, the default variant, is the primary.
        "#save": ["rgb(62, 99, 221)", "1px", "solid", "12px"],
        "[data-slot=input-group]": ["rgb(252, 252, 253)", "1px", "solid", "10px"],
        "#alerts": ["rgb(62, 99, 221)", "1px", "solid", "0px"],
        "#new": ["rgb(240, 240, 243)", "1px", "solid", "8px"],
    }
    assert page.locator("#save").get_attribute("data-slot") == "button"
    assert page.evaluate(NAMES_A_SCALE) is False


def test_no_look_leaves_the_components_to_the_app(no_look_app: AppHarness, page: Page):
    """Under no look, a component has no look of its own, and says its slot for the app's styles."""
    assert no_look_app.frontend_url is not None
    page.goto(no_look_app.frontend_url)
    expect(page.locator("#ready")).to_have_text("ready")
    assert page.evaluate(LOOK, ["#save", "#new"]) == {
        "#save": ["rgba(0, 0, 0, 0)", "0px", "solid", "0px"],
        "#new": ["rgba(0, 0, 0, 0)", "0px", "solid", "0px"],
    }
    assert [
        page.locator(f"#{id_}").get_attribute("data-slot") for id_ in ("save", "new")
    ] == ["button", "badge"]
    assert page.evaluate(NAMES_A_SCALE) is False


def _assert_slots_styled(harness: AppHarness, page: Page):
    """Check that the slots of the app's theme and of a box style the elements of the page.

    Args:
        harness: The running app.
        page: The browser page.
    """
    assert harness.frontend_url is not None
    page.goto(harness.frontend_url)
    expect(page.locator("#ready")).to_have_text("ready")
    styles = page.evaluate(LOOK, ["#plan", "#saved"])
    assert (styles["#plan"][3], styles["#saved"][0]) == ("21px", "rgb(4, 5, 6)")


def test_slots_style_the_elements_of_a_page_under_ui_sdks_look(
    ui_sdk_app: AppHarness, page: Page
):
    """The theme of the app styles every card over UI SDK's look, and a box the buttons inside it, in the state each is in."""
    _assert_slots_styled(ui_sdk_app, page)


def test_slots_style_the_elements_of_a_page_under_no_look(
    no_look_app: AppHarness, page: Page
):
    """The same styles, with no look under them."""
    _assert_slots_styled(no_look_app, page)


def test_ui_sdks_color_scheme_is_reflexs_color_mode(ui_sdk_app: AppHarness, page: Page):
    """The scheme on `data-color-scheme` follows the color mode, and setting the scheme sets the color mode, which Reflex saves."""
    assert ui_sdk_app.frontend_url is not None
    page.goto(ui_sdk_app.frontend_url)
    expect(page.locator("#ready")).to_have_text("ready")
    html = page.locator("html")
    expect(page.locator("#color-mode")).to_have_text("system")
    expect(html).to_have_attribute("data-color-scheme", "system")
    page.locator("#toggle-mode").click()
    expect(page.locator("#color-mode")).to_have_text("dark")
    expect(html).to_have_attribute("data-color-scheme", "dark")
    page.locator("#toggle-mode").click()
    expect(html).to_have_attribute("data-color-scheme", "light")
    page.locator("#dark-scheme").click()
    expect(page.locator("#color-mode")).to_have_text("dark")
    expect(html).to_have_attribute("data-color-scheme", "dark")
    expect(html).to_have_class("dark")
    assert page.evaluate("localStorage.getItem('theme')") == "dark"
    page.reload()
    expect(page.locator("#ready")).to_have_text("ready")
    expect(html).to_have_attribute("data-color-scheme", "dark")
    expect(page.locator("#color-mode")).to_have_text("dark")


# What a bound text control and a progress bar compute to: the border of
# the input and of the text area, and how far the indicator is scaled.
CONTROLS = """() => {
  const style = (selector) => getComputedStyle(document.querySelector(selector));
  return {
    input: [document.querySelector("#bound").dataset.slot, style("#bound").borderTopWidth],
    notes: [document.querySelector("#notes").dataset.slot, style("#notes").borderTopWidth],
    indicator: style("#progress > *").transform,
  };
}"""


# The box of visually hidden content, and how it is placed.
HIDDEN = """() => {
  const el = document.querySelector("#hidden");
  const box = el.getBoundingClientRect();
  return [box.width, box.height, getComputedStyle(el).position];
}"""


def test_ui_sdks_look_draws_bound_text_controls_and_progress(
    ui_sdk_app: AppHarness, page: Page
):
    """A text control bound to state says its slot, so the group draws the border, not the input; the indicator of a progress bar is as wide as its value."""
    assert ui_sdk_app.frontend_url is not None
    page.goto(ui_sdk_app.frontend_url)
    expect(page.locator("#ready")).to_have_text("ready")
    assert page.evaluate(CONTROLS) == {
        "input": ["input", "0px"],
        "notes": ["textarea", "1px"],
        "indicator": "matrix(0.4, 0, 0, 1, 0, 0)",
    }
    # The track is the muted gray, the indicator the primary.
    assert page.evaluate(LOOK, ["#progress", "#progress > *"]) == {
        "#progress": ["rgb(240, 240, 243)", "0px", "solid", "0px"],
        "#progress > *": ["rgb(62, 99, 221)", "0px", "solid", "0px"],
    }


def test_no_look_keeps_what_progress_does(no_look_app: AppHarness, page: Page):
    """With no look at all, the indicator still shows the value."""
    assert no_look_app.frontend_url is not None
    page.goto(no_look_app.frontend_url)
    expect(page.locator("#ready")).to_have_text("ready")
    # What hides content is no look: it hides under none too.
    assert page.evaluate(HIDDEN) == [1, 1, "absolute"]
    assert page.evaluate(CONTROLS) == {
        "input": ["input", "0px"],
        "notes": ["textarea", "0px"],
        "indicator": "matrix(0.4, 0, 0, 1, 0, 0)",
    }


# The background of the page, the solid button and its text, and the shadow
# of each radio button and of what is drawn before it: Radix's look draws its
# circle there.
COLORS = """() => {
  const style = (selector) => getComputedStyle(document.querySelector(selector));
  return {
    page: style(".reflex-ui-theme").backgroundColor,
    save: [style("#save").backgroundColor, style("#save").color],
    radios: [...document.querySelectorAll("#radios input")].map((el) => [
      getComputedStyle(el).boxShadow,
      getComputedStyle(el, "::before").boxShadow,
    ]),
  };
}"""


# What an element and the ones shown over the page compute the theme's design
# to: the tokens, the accent and the body font, by selector.
DESIGN = """selectors => Object.fromEntries(selectors.map(selector => {
  const style = getComputedStyle(document.querySelector(selector));
  return [selector, [
    style.getPropertyValue("--radius-2"),
    style.getPropertyValue("--brand-gap"),
    style.getPropertyValue("--shadow-5"),
    style.fontFamily,
  ]];
}))"""


def test_a_design_of_the_apps_own_reaches_what_is_shown_over_the_page(
    own_theme_app: AppHarness, page: Page, request: pytest.FixtureRequest
):
    """The theme's background, color, fonts, tokens and shadows are on the page, and on a menu, a dialog, a select and a toast in the top layer.

    With no shadows, a radio button of Radix's look keeps its ring: the
    shadow it is listed with draws nothing, and the list stays valid. UI
    SDK's look draws a radio button with a border.
    """
    look = request.node.callspec.params["own_theme_app"]
    assert own_theme_app.frontend_url is not None
    page.emulate_media(color_scheme="light")
    page.goto(own_theme_app.frontend_url)
    expect(page.locator("#ready")).to_have_text("ready")
    page.locator("#menu-trigger").click()
    expect(page.locator("#menu")).to_be_visible()
    design = ["2px", "7px", "0 0 #0000", "Georgia"]
    assert page.evaluate(DESIGN, ["#save", "#menu", "#menu-item"]) == {
        "#save": design,
        "#menu": design,
        "#menu-item": design,
    }
    page.keyboard.press("Escape")
    expect(page.locator("#menu")).to_be_hidden()
    page.locator("#dialog-trigger").click()
    expect(page.locator("#dialog")).to_be_visible()
    assert page.evaluate(DESIGN, ["#dialog"]) == {"#dialog": design}
    page.keyboard.press("Escape")
    expect(page.locator("#dialog")).to_be_hidden()
    page.locator("#select").click()
    select = page.locator("[data-slot=select-content]")
    expect(select).to_be_visible()
    assert page.evaluate(DESIGN, ["[data-slot=select-content]"]) == {
        "[data-slot=select-content]": design
    }
    page.keyboard.press("Escape")
    expect(select).to_be_hidden()
    page.locator("#notify").click()
    expect(page.locator("[data-slot=toast]")).to_be_visible()
    assert page.evaluate(DESIGN, ["[data-slot=toast]"]) == {"[data-slot=toast]": design}
    # The page's background, the solid button, which is the color itself, and
    # the ring of a radio button, which a shadow of none would take away.
    ring = "rgb(208, 205, 215) 0px 0px 0px 1px inset, rgba(0, 0, 0, 0) 0px 0px 0px 0px"
    assert page.evaluate(COLORS) == {
        "page": "rgb(245, 241, 232)",
        "save": ["rgb(217, 72, 15)", "rgb(255, 255, 255)"],
        "radios": [["none", ring if look == "radix" else "none"]] * 2,
    }


def test_a_primitive_of_the_apps_own_is_wrapped_from_its_module(
    own_theme_app: AppHarness, page: Page
):
    """rx.ui.js.module links the module and what it imports: the primitive renders, takes its style table and hands each change to state with its details."""
    assert own_theme_app.frontend_url is not None
    page.goto(own_theme_app.frontend_url)
    expect(page.locator("#ready")).to_have_text("ready")
    mute = page.locator("#mute")
    expect(mute).to_have_attribute("aria-pressed", "false")
    expect(mute).to_have_css("color", "rgb(1, 1, 1)")
    mute.click()
    expect(mute).to_have_attribute("aria-pressed", "true")
    expect(mute).to_have_css("color", "rgb(9, 9, 9)")
    expect(page.locator("#mute-sources")).to_have_text('["press"]')
