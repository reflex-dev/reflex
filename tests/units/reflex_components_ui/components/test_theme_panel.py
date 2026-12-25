"""Tests for reflex_components_ui.components.theme_panel."""

import json
from collections.abc import Callable, Iterator
from typing import Any

import pytest
from reflex_base.components.component import Component
from reflex_base.config import get_config
from reflex_components_ui.components.theme_panel import _ACCENTS, _Radio, _SwatchRadio
from reflex_components_ui.components.tooltip import Tooltip
from reflex_components_ui.plugin import UIPlugin
from reflex_components_ui.themes import OPTIONS, Theme, theme_panel_tables

import reflex as rx

# The style of the card of the panel.
PANEL_STYLE = {
    "boxSizing": "border-box",
    "display": "flex",
    "justifyContent": "flex-start",
    "flexDirection": "column",
    "position": "fixed",
    "top": "0",
    "right": "0",
    "marginRight": "var(--space-4)",
    "marginTop": "var(--space-4)",
    "zIndex": 9999,
    "overflowX": "hidden",
    "overflowY": "hidden",
    "maxHeight": "calc(100vh - var(--space-4) - var(--space-4))",
    "borderTopLeftRadius": "var(--radius-4)",
    "borderTopRightRadius": "var(--radius-4)",
    "borderBottomRightRadius": "var(--radius-4)",
    "borderBottomLeftRadius": "var(--radius-4)",
    "backgroundColor": "var(--color-panel-solid)",
    "transformOrigin": "top center",
    "transitionProperty": "transform, box-shadow",
    "transitionDuration": "200ms",
    "transitionTimingFunction": {"default": "ease-out", "[inert]": "ease-in"},
    "transform": {"default": "none", "[inert]": "translateX(105%)"},
    "boxShadow": {"default": "var(--shadow-5)", "[inert]": "var(--shadow-2)"},
}


def _walk(component: Any) -> Iterator[Any]:
    """Walk a tree of components, parents before children.

    A part of UI SDK rendered as its child, such as the trigger of a
    tooltip, holds that child apart from its children.

    Args:
        component: The root.

    Yields:
        Each component of the tree.
    """
    yield component
    rendered_as = getattr(component, "_child", None)
    if rendered_as is not None:
        yield from _walk(rendered_as)
    for child in getattr(component, "children", ()):
        yield from _walk(child)


def _checked(panel: Component) -> list[tuple[str, str]]:
    """List the radio buttons the server renders checked.

    Args:
        panel: The panel.

    Returns:
        The option and the value of each.
    """
    radios: list[Any] = [radio for radio in _walk(panel) if isinstance(radio, _Radio)]
    return [
        (radio.custom_attrs["data-rx-theme-option"], radio.custom_attrs["value"])
        for radio in radios
        if radio.default_checked is not None
    ]


def _tooltips(panel: Component) -> list[str]:
    """List the text of every tooltip of the panel.

    Args:
        panel: The panel.

    Returns:
        The texts, in the order of the page.
    """
    tooltips: list[Any] = [
        tooltip for tooltip in _walk(panel) if isinstance(tooltip, Tooltip)
    ]
    return [tooltip.content._var_value for tooltip in tooltips]


def test_panel_is_a_theme_fixed_to_the_viewport(
    ui_plugin: UIPlugin,
    declared_styles: Callable[[Any], list[dict[str, Any]]],
    compiled: Callable[[Component], Component],
):
    """An open panel, a theme of the medium radius at the scaling of 100%."""
    panel = compiled(rx.ui.theme_panel())
    rendered = panel.render()
    # The panel owns the scope its titles, groups and cards are named by.
    assert rendered["name"] == "ReflexUIScoped"
    assert rendered["props"] == [
        "className:reflexUIClasses_671aaa73d7",
        '"data-rx-theme-panel":"panel"',
        "inert:false",
        "onChange:themePanelEvent",
        "onClick:themePanelEvent",
        'ref:((panel) => themePanel(panel, reflexUIThemePanel, "auto"))',
        'rxAs:"div"',
        "rxScope:true",
    ]
    assert declared_styles(panel)[0] == PANEL_STYLE
    style = (
        f"const sx_66c1029ab2 = stylex.create({{ s: {json.dumps(PANEL_STYLE)} }});\n"
        "const sx_66c1029ab2_c = stylex.props(sx_66c1029ab2.s).className;"
    )
    assert panel.add_custom_code() == [
        style,
        "const sx_66c1029ab2_o = sx_66c1029ab2.s;",
        (
            'const reflexUIClasses_671aaa73d7 = "reflex-ui-theme " + '
            "reflexUIClassName(spaceScope, radiusScope, typographyScope, shadowScope, "
            "colorScope, focusScope, radiusMedium, scaling100, reflexUITheme.root, "
            "sx_66c1029ab2_o);"
        ),
        *theme_panel_tables().declarations,
    ]


def test_panel_names_its_titles_and_cards_from_its_scope(ui_plugin: UIPlugin):
    """The ids of the titles and of the radius cards are the panel's: each panel a page renders has its own."""
    scoped: list[list[str]] = []

    def walk(rendered: dict[str, Any]) -> None:
        if rendered.get("name") == "ReflexUIScoped":
            scoped.append([
                prop for prop in rendered["props"] if prop.startswith(("rxAs", "rxIds"))
            ])
        for child in rendered.get("children", []):
            walk(child)

    walk(rx.ui.theme_panel().render())
    titled = [
        title
        for name in ("accent-color", "gray-color", "appearance", "radius")
        for title in (
            ['rxAs:"p"', f'rxIds:({{ ["id"] : "-{name}-title" }})'],
            ['rxAs:"div"', f'rxIds:({{ ["aria-labelledby"] : "-{name}-title" }})'],
        )
    ]
    cards = [
        card
        for radius in ("none", "small", "medium", "large", "full")
        for card in (
            ['rxAs:"input"', f'rxIds:({{ ["id"] : "-radius-{radius}" }})'],
            ['rxAs:"label"', f'rxIds:({{ ["htmlFor"] : "-radius-{radius}" }})'],
        )
    ]
    last = [
        title
        for name in ("scaling", "panel-background")
        for title in (
            ['rxAs:"p"', f'rxIds:({{ ["id"] : "-{name}-title" }})'],
            ['rxAs:"div"', f'rxIds:({{ ["aria-labelledby"] : "-{name}-title" }})'],
        )
    ]
    assert scoped == [['rxAs:"div"'], *titled, *cards, *last]


def test_panel_imports_every_theme(ui_plugin: UIPlugin):
    """What the panel can apply is what a page with it loads: every theme."""
    imports = rx.ui.theme_panel().add_imports()
    assert isinstance(imports, list)
    modules = sorted({module for each in imports for module in each})
    accents = [
        f"$/reflex-ui/themes/accent/{accent}.js"
        for accent in sorted(OPTIONS["accent_color"])
    ]
    grays = [
        f"$/reflex-ui/themes/gray/{gray}.js"
        for gray in ("gray", "mauve", "olive", "sage", "sand", "slate")
    ]
    assert modules == [
        "$/reflex-ui/class-name.js",
        *accents,
        "$/reflex-ui/themes/focus.js",
        *grays,
        "$/reflex-ui/themes/panel.js",
        "$/reflex-ui/themes/radius.js",
        "$/reflex-ui/themes/scaling.js",
        "$/reflex-ui/themes/scope.js",
        "$/reflex-ui/themes/theme.js",
    ]


@pytest.mark.parametrize(
    ("default_open", "inert"),
    [
        (False, "inert:true"),
        (True, "inert:false"),
        (rx.Var("open", _var_type=bool), "inert:!(isTrue(open))"),
    ],
)
def test_panel_is_inert_while_it_is_closed(
    ui_plugin: UIPlugin, default_open: Any, inert: str
):
    props = rx.ui.theme_panel(default_open=default_open).render()["props"]
    assert props[2] == inert


def test_server_render_checks_the_theme_of_the_app(monkeypatch: pytest.MonkeyPatch):
    """The theme of the app is what the server shows chosen, by Radix's order."""
    theme = Theme(
        accent_color="gray",
        gray_color="sand",
        radius="large",
        scaling="90%",
        appearance="dark",
        panel_background="solid",
    )
    monkeypatch.setattr(get_config(), "plugins", [UIPlugin(theme=theme)])
    panel = rx.ui.theme_panel()
    assert _checked(panel) == [
        ("accentColor", "gray"),
        ("grayColor", "sand"),
        ("appearance", "dark"),
        ("radius", "large"),
        ("scaling", "90%"),
        ("panelBackground", "solid"),
    ]
    # Every accent names the gray while the accent is gray, as in Radix.
    tooltips = _tooltips(panel)
    assert tooltips[:3] == [
        "Press T to show/hide the Theme Panel",
        "Gray (Sand)",
        "Gold (Sand)",
    ]
    assert tooltips[-7:] == [
        "Auto (Gray)",
        "Gray",
        "Mauve",
        "Slate",
        "Sage",
        "Olive",
        "Sand",
    ]


def test_server_render_without_an_appearance_checks_none(ui_plugin: UIPlugin):
    """An app that follows its color mode shows no appearance chosen until it runs."""
    panel = rx.ui.theme_panel()
    assert _checked(panel) == [
        ("accentColor", "blue"),
        ("grayColor", "auto"),
        ("radius", "medium"),
        ("scaling", "100%"),
        ("panelBackground", "translucent"),
    ]
    tooltips = _tooltips(panel)
    assert [tooltips[1], tooltips[-7]] == ["Gray", "Auto (Slate)"]


def test_a_color_of_the_apps_own_checks_no_accent(monkeypatch: pytest.MonkeyPatch):
    """No swatch is the app's own color: none is checked, and "auto" names the gray of its closest scale."""
    theme = Theme(accent_color="#D9480F")
    monkeypatch.setattr(get_config(), "plugins", [UIPlugin(theme=theme)])
    panel = rx.ui.theme_panel()
    assert _checked(panel) == [
        ("grayColor", "auto"),
        ("radius", "medium"),
        ("scaling", "100%"),
        ("panelBackground", "translucent"),
    ]
    assert _tooltips(panel)[-7] == "Auto (Mauve)"


def test_the_keys_of_the_panel_are_ui_sdks_shortcuts(ui_plugin: UIPlugin):
    """T and D are registered with UI SDK's shortcuts, described for a help screen.

    UI SDK matches them, leaves them to a text field and pauses them under a
    modal; the panel's script only says when a list that picks an item by its
    first letter has the focus.
    """
    event = (
        '(_e?.["key"], ({ ["alt_key"] : _e?.["altKey"], ["ctrl_key"] : _e?.["ctrlKey"], '
        '["meta_key"] : _e?.["metaKey"], ["shift_key"] : _e?.["shiftKey"] }), ...args)'
    )
    assert [
        hook for hook in rx.ui.theme_panel()._get_all_hooks() if "useShortcut" in hook
    ] == [
        f'useShortcut("{key}", ((_e) => (((...args) => ((() => themePanelKey("{key}"))'
        f"{event}))(_e))), {{description: {json.dumps(description)}, "
        "when: () => !themePanelKeysWait()});"
        for key, description in (
            ("t", "Show or hide the theme panel"),
            ("d", "Turn the theme panel's appearance over"),
        )
    ]


def test_every_swatch_is_named_by_its_tooltip(monkeypatch: pytest.MonkeyPatch):
    """A swatch shows only a color: its radio button is named by its tooltip's text.

    A tooltip describes its trigger and names nothing, so UI SDK's development
    build warns of a trigger without an accessible name.
    """
    theme = Theme(accent_color="gray", gray_color="sand")
    monkeypatch.setattr(get_config(), "plugins", [UIPlugin(theme=theme)])
    panel = rx.ui.theme_panel()
    names = [
        (
            radio.custom_attrs["data-rx-theme-option"],
            radio.custom_attrs["value"],
            radio.custom_attrs.get("aria-label"),
        )
        for radio in _walk(panel)
        if isinstance(radio, _SwatchRadio)
    ]
    accents = [
        ("accentColor", accent, f"{accent.title()} (Sand)") for accent in _ACCENTS
    ]
    grays = [
        ("grayColor", gray, "Auto (Gray)" if gray == "auto" else gray.title())
        for gray in OPTIONS["gray_color"]
    ]
    assert names == [*accents, *grays]
    # The shortcut's tooltip comes first; the swatches' follow, in order.
    assert _tooltips(panel)[1:] == [name for _, _, name in names]
