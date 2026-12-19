"""The theme panel: open and closed, showing each theme, and each control in its states."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from playwright.sync_api import Locator, Page

import reflex as rx
from ui_parity.contract import NO_JAVASCRIPT, SERVER, Contract, Run
from ui_parity.look import Point, State
from ui_parity.matrix import DARK, LIGHT, Matrix
from ui_parity.samples import snap_lengths, wait_for_value

# The panel, in each system.
PANEL = (".radix-themes:has(> .rt-ScrollAreaRoot)", "[data-rx-theme-panel=panel]")
# The radio buttons of an option of the panel: Radix names them after it, and
# rx.ui, which names those of each panel apart, says it in an attribute.
_INPUT = {
    option: f"input:is([name={option}], [data-rx-theme-option={option}])"
    for option in (
        "accentColor",
        "grayColor",
        "appearance",
        "radius",
        "scaling",
        "panelBackground",
    )
}

# The themes around a panel, each of which it shows as chosen.
THEMES: dict[str, dict[str, str]] = {
    "red": {"accent_color": "red"},
    "gray": {"accent_color": "gray"},
    "amber": {"accent_color": "amber"},
    "slate": {"gray_color": "slate"},
    "pure-gray": {"gray_color": "gray"},
    "gray-slate": {"accent_color": "gray", "gray_color": "slate"},
    "radius-none": {"radius": "none"},
    "radius-full": {"radius": "full"},
    "scaling-90": {"scaling": "90%"},
    "scaling-110": {"scaling": "110%"},
    "solid": {"panel_background": "solid"},
}


def _panel(namespace: Any, props: Mapping[str, Any]) -> Any:
    """Create a panel, in a theme of its own when the cell names one.

    Args:
        namespace: ``rx`` or ``rx.ui``.
        props: The props of the panel. ``theme`` names the options of the
            theme around it.

    Returns:
        The panel in a box that fills the frame: the box a fixed element is
        placed in, so that each frame holds its own panel.
    """
    props = dict(props)
    theme = props.pop("theme", None)
    panel = namespace.theme_panel(**props)
    if theme is not None:
        panel = namespace.theme(panel, **THEMES[theme])
    # A form of its own, so that the radio buttons of a panel are a group
    # apart from the ones of the panels of the other frames.
    return rx.el.form(panel, style={"transform": "translateZ(0)", "height": "100%"})


def _in(selector: str, enter: Any) -> State:
    """Put a control of the panel in a state.

    Args:
        selector: The control, below the panel: the same in both systems.
        enter: What puts a control in the state, as a state of the runner does.

    Returns:
        The state, which the panel matches while the control is in it.
    """

    def drive(page: Page, target: Locator, point: Point) -> None:
        enter(page, target.locator(selector).first)

    def undo(page: Page, target: Locator, point: Point) -> None:
        page.mouse.move(0, 0)
        page.evaluate("document.activeElement.blur()")

    return State(enter=drive, leave=undo)


def _focus(page: Page, control: Locator) -> None:
    """Focus a control as the keyboard does.

    Args:
        page: The page.
        control: The control.
    """
    page.keyboard.press("Tab")
    control.focus()


def _hover(page: Page, control: Locator) -> None:
    """Put the pointer on a control.

    Args:
        page: The page.
        control: The control.
    """
    box = control.bounding_box()
    assert box is not None
    page.mouse.move(box["x"] + box["width"] / 2, box["y"] + box["height"] / 2)


FOCUS_SWATCH = "focus-swatch"
FOCUS_CARD = "focus-card"
FOCUS_KEY = "focus-key"
HOVER_COPY = "hover-copy"
# The title of the accent colors. Radix gives it an id, and rx.ui one that
# the id of the panel starts: each panel a page renders has its own.
_TITLE = '[id$="accent-color-title"]'

STATES = {
    FOCUS_SWATCH: _in(f"{_INPUT['accentColor']}[value=blue]", _focus),
    FOCUS_CARD: _in(f"{_INPUT['radius']}[value=large]", _focus),
    FOCUS_KEY: _in("button:text-is('T')", _focus),
    HOVER_COPY: _in("button:has-text('Copy Theme')", _hover),
}

# Radix checks the radio buttons of the panel when it renders, rx.ui once its
# script has read the theme around the panel.
READY = f"""[...document.querySelectorAll('[data-parity-stage]')].every(
    (stage) => !stage.querySelector('{_INPUT["accentColor"]}')
        || stage.querySelector('{_INPUT["accentColor"]}:checked')
)"""

MATRIX = Matrix(
    component="theme_panel",
    render=_panel,
    cross={"appearance": [LIGHT, DARK]},
    sweep={
        "default_open": [False],
        "theme": list(THEMES),
        "state": list(STATES),
        "viewport": [520],
    },
    groups=[{"theme": ["red", "gray-slate", "solid"], "appearance": [DARK]}],
    # The panel is 744 pixels high from 32 pixels down, and the frame stays
    # inside the viewport, which is 800 pixels high: a frame that does not is
    # captured with the whole page, which lays the viewport out again, and
    # moves the popups CSS places.
    stage=(420, 784),
    crop="stage",
    target=PANEL,
    parts={
        "scroll": (".rt-ScrollAreaRoot", "[data-rx-theme-panel=panel] > div"),
        "key": ("button.rt-Kbd", "[data-rx-theme-panel=toggle]"),
        "heading": ("h3", "h3"),
        "title": (_TITLE, _TITLE),
        "swatch": (".rt-ThemePanelSwatch", f"label:has(> {_INPUT['accentColor']})"),
        "swatch-input": (_INPUT["accentColor"], _INPUT["accentColor"]),
        "chosen-swatch": (
            f"{_INPUT['accentColor']}:checked",
            f"{_INPUT['accentColor']}:checked",
        ),
        "gray-swatch": (
            f"label:has(> {_INPUT['grayColor']})",
            f"label:has(> {_INPUT['grayColor']})",
        ),
        "card": (".rt-ThemePanelRadioCard", f"label:has(> {_INPUT['appearance']})"),
        "card-input": (_INPUT["appearance"], _INPUT["appearance"]),
        "corner": (
            f"label:has(> {_INPUT['radius']}) > div",
            f"label:has(> {_INPUT['radius']}) > div",
        ),
        "radius-name": (
            "label[for*='radius-']",
            "label[for*='radius-']",
        ),
        "scaling-text": (
            f"label:has(> {_INPUT['scaling']}) span",
            f"label:has(> {_INPUT['scaling']}) span",
        ),
        "info": ("button.rt-IconButton", "button:has(> svg + span)"),
        "copy": ("button.rt-Button", "[data-rx-theme-panel=copy]"),
    },
    states=STATES,
    ready=READY,
    # Not held to zero. At a threshold of zero the closed panel is equal pixel
    # for pixel, and the open ones differ on 189 to 320 pixels at the edges of
    # the round swatches and of the ring of the chosen one: the browser
    # anti-aliases them otherwise in the scrolling box of rx.ui.scroll_area
    # than in the viewport Radix scrolls in. With neither box scrolling
    # (`overflow: visible` on both) the panels are equal pixel for pixel. At
    # the default threshold they differ on at most 62 of 329280 pixels, and
    # the focused key on 90: Radix draws an arrow under its tooltip.
    tolerance=0.0003,
)

# The theme element a panel changes, in each system: the Radix one is the root
# theme around the page, the rx.ui one the theme of the app inside it.
_THEMES = {"rx": ".radix-themes", "rx.ui": ".reflex-ui-theme"}

# Reads the tokens of the theme element around the panel, from an element
# appended to it: the accent, the gray, the radius, the scaling and the panel
# background, as computed values.
_READ = """(selector) => {
    const panel = document.querySelector('[id$="accent-color-title"]')
        .closest('[style*="z-index"], [data-rx-theme-panel=panel]');
    const theme = panel.parentElement.closest(selector);
    const probe = document.createElement('div');
    probe.style.cssText = 'background-color: var(--accent-9); color: var(--gray-11);'
        + 'border-top-left-radius: var(--radius-3); width: var(--space-5);'
        + 'border-top: 1px solid var(--color-panel);';
    theme.appendChild(probe);
    const style = getComputedStyle(probe);
    const tokens = [style.backgroundColor, style.color, style.borderTopLeftRadius,
        style.width, style.borderTopColor];
    probe.remove();
    return tokens;
}"""

# The tokens of the theme after each choice, as Radix Themes computes them.
CHOICES = [
    (
        "start",
        None,
        [
            "rgb(0, 144, 255)",
            "rgb(96, 100, 108)",
            "6px",
            "24px",
            "rgba(255, 255, 255, 0.7)",
        ],
    ),
    (
        "accentColor",
        "red",
        [
            "rgb(229, 72, 77)",
            "rgb(101, 99, 109)",
            "6px",
            "24px",
            "rgba(255, 255, 255, 0.7)",
        ],
    ),
    (
        "grayColor",
        "sand",
        [
            "rgb(229, 72, 77)",
            "rgb(99, 99, 94)",
            "6px",
            "24px",
            "rgba(255, 255, 255, 0.7)",
        ],
    ),
    (
        "radius",
        "full",
        [
            "rgb(229, 72, 77)",
            "rgb(99, 99, 94)",
            "9px",
            "24px",
            "rgba(255, 255, 255, 0.7)",
        ],
    ),
    (
        "scaling",
        "90%",
        [
            "rgb(229, 72, 77)",
            "rgb(99, 99, 94)",
            "8.1px",
            "21.5938px",
            "rgba(255, 255, 255, 0.7)",
        ],
    ),
    (
        "panelBackground",
        "solid",
        [
            "rgb(229, 72, 77)",
            "rgb(99, 99, 94)",
            "8.1px",
            "21.5938px",
            "rgb(255, 255, 255)",
        ],
    ),
    (
        "grayColor",
        "auto",
        [
            "rgb(229, 72, 77)",
            "rgb(101, 99, 109)",
            "8.1px",
            "21.5938px",
            "rgb(255, 255, 255)",
        ],
    ),
    (
        "accentColor",
        "gray",
        [
            "rgb(141, 141, 141)",
            "rgb(100, 100, 100)",
            "8.1px",
            "21.5938px",
            "rgb(255, 255, 255)",
        ],
    ),
]

CONTRACT = Contract(
    component="theme_panel",
    render=lambda namespace: namespace.box(
        namespace.theme_panel(),
        namespace.input(id="field"),
    ),
)


def _tokens(run: Run) -> list[str]:
    """Read the tokens of the theme element the panel changes.

    Args:
        run: The step's run.

    Returns:
        The accent, the gray, the radius, the scaling and the panel background.
    """
    return run.page.evaluate(_READ, _THEMES[run.system.name])


def _hidden(run: Run) -> bool:
    """Say whether the panel is hidden.

    Args:
        run: The step's run.

    Returns:
        Whether it is inert, out of the viewport.
    """
    return run.page.locator(_TITLE).evaluate(
        "(title) => title.closest('[inert]') !== null"
    )


@CONTRACT.step("is open in the server render, the theme of the app chosen", on=SERVER)
def _server_render(run: Run) -> None:
    for radius in ("none", "small", "medium", "large", "full"):
        chosen = (
            "checked" in run.server.element(f"radius-{radius}", ending=True).attributes
        )
        assert chosen == (radius == "medium")


@CONTRACT.step("shows its controls with JavaScript disabled", on=NO_JAVASCRIPT)
def _without_javascript(run: Run) -> None:
    assert run.page.get_by_text("Accent color").is_visible()
    assert run.page.locator('[id$="radius-medium"]').is_checked()
    assert not _hidden(run)


@CONTRACT.step("T hides and shows the panel, but not while text is typed")
def _key(run: Run) -> None:
    run.page.keyboard.press("t")
    wait_for_value(
        run.page,
        f"!!document.querySelector('{_TITLE}').closest('[inert]')",
        True,
    )
    run.page.keyboard.press("T")
    wait_for_value(
        run.page,
        f"!!document.querySelector('{_TITLE}').closest('[inert]')",
        False,
    )
    run.page.keyboard.press("Shift+T")
    run.page.locator("#field").focus()
    run.page.keyboard.press("t")
    assert not _hidden(run)
    assert run.page.locator("#field").input_value() == "t"


@CONTRACT.step("a press on its key hides the panel")
def _press(run: Run) -> None:
    run.page.get_by_role("button", name="T", exact=True).click()
    wait_for_value(
        run.page,
        f"!!document.querySelector('{_TITLE}').closest('[inert]')",
        True,
    )


@CONTRACT.step(
    "each choice changes the theme around it, every token as Radix computes it"
)
def _choices(run: Run) -> None:
    for name, value, tokens in CHOICES:
        if value is not None:
            run.page.locator(f'{_INPUT[name]}[value="{value}"]').click()
            assert run.page.locator(f'{_INPUT[name]}[value="{value}"]').is_checked()
        assert snap_lengths(_tokens(run), tokens) == tokens, (name, value)


@CONTRACT.step("the appearance, and D, set the class of the root")
def _appearance(run: Run) -> None:
    root = "document.documentElement.classList.contains('dark')"
    run.page.locator(f"{_INPUT['appearance']}[value=dark]").click()
    wait_for_value(run.page, root, True)
    run.page.keyboard.press("d")
    wait_for_value(run.page, root, False)
    assert run.page.locator(f"{_INPUT['appearance']}[value=light]").is_checked()
    run.page.keyboard.press("D")
    wait_for_value(run.page, root, True)
    assert run.page.locator(f"{_INPUT['appearance']}[value=dark]").is_checked()


@CONTRACT.step("copies the theme as the code of an rx.ui.Theme")
def _copy(run: Run) -> None:
    run.page.evaluate(
        "navigator.clipboard.writeText = async (text) => { window.copied = text; }"
    )
    run.page.locator(f"{_INPUT['accentColor']}[value=red]").click()
    run.page.locator(f"{_INPUT['radius']}[value=large]").click()
    run.page.get_by_role("button", name="Copy Theme").click()
    wait_for_value(
        run.page, "window.copied", 'rx.ui.Theme(accent_color="red", radius="large")'
    )
    wait_for_value(
        run.page,
        "[...document.querySelectorAll('button')].some((b) => b.textContent === 'Copied')",
        True,
    )
