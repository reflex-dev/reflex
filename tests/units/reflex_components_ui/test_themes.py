"""Tests for reflex_components_ui.themes."""

import dataclasses
import hashlib
import json
import operator
from typing import Any, get_args

import pytest
from reflex_base.utils.imports import ImportVar
from reflex_base.vars.base import LiteralVar
from reflex_components_ui import _radix_tokens, themes
from reflex_components_ui.style import StyleError
from reflex_components_ui.themes import (
    Theme,
    ThemeError,
    ThemeStyles,
    app_theme_styles,
    color_scheme_styles,
    radius_styles,
    theme_panel_tables,
    theme_styles,
)

import reflex as rx

SCOPES = ("spaceScope", "radiusScope", "typographyScope", "shadowScope", "colorScope")
SCOPE_IMPORTS = (
    ("themes/scope.js", "colorScope", None),
    ("themes/scope.js", "radiusScope", None),
    ("themes/scope.js", "shadowScope", None),
    ("themes/scope.js", "spaceScope", None),
    ("themes/scope.js", "typographyScope", None),
)
FOCUS_IMPORT = ("themes/focus.js", "focusScope", None)
STYLES_IMPORT = ("themes/theme.js", "theme", "reflexUITheme")

ACCENT_VALUES = (
    '"tomato", "red", "ruby", "crimson", "pink", "plum", "purple", "violet", '
    '"iris", "indigo", "blue", "cyan", "teal", "jade", "green", "grass", '
    '"brown", "orange", "sky", "mint", "lime", "yellow", "amber", "gold", '
    '"bronze", "gray"'
)
# What the theme of an app takes beside the names of the scales.
OWN_COLOR = (
    'an opaque CSS color: a hex color such as "#d9480f", a named color, or '
    "rgb(), hsl(), oklch() or oklab()"
)

ACCENT_IMPORTS = tuple(
    (f"themes/accent/{name}.js", f"accent{name.capitalize()}", None)
    for name in sorted(_radix_tokens.ACCENT_THEMES)
)
GRAY_IMPORTS = tuple(
    (f"themes/gray/{name}.js", f"gray{name.capitalize()}", None)
    for name in sorted(_radix_tokens.GRAY_THEMES)
)


class ThemeState(rx.State):
    """State whose fields are bound to theme options."""

    accent: rx.Field[str] = rx.field("red")
    gray: rx.Field[str] = rx.field("sand")
    radius: rx.Field[str] = rx.field("full")
    scaling: rx.Field[str] = rx.field("90%")
    panel: rx.Field[str] = rx.field("solid")
    appearance: rx.Field[str] = rx.field("dark")
    background: rx.Field[bool] = rx.field(True)


def test_literal_types_are_the_generated_themes():
    """A type checker accepts exactly the values a StyleX theme exists for."""
    assert sorted(get_args(themes.LiteralAccentColor)) == sorted(
        _radix_tokens.ACCENT_THEMES
    )
    assert sorted(get_args(themes.LiteralGrayColor)) == sorted([
        "auto",
        *_radix_tokens.GRAY_THEMES,
    ])
    assert sorted(get_args(themes.LiteralRadius)) == sorted(_radix_tokens.RADIUS_THEMES)
    assert sorted(get_args(themes.LiteralScaling)) == sorted(
        _radix_tokens.SCALING_THEMES
    )
    assert sorted(get_args(themes.LiteralPanelBackground)) == sorted(
        _radix_tokens.PANEL_BACKGROUND_THEMES
    )
    module, export, styles = _radix_tokens.THEME_STYLES
    assert (module, export) == STYLES_IMPORT[:2]
    assert sorted(styles) == sorted([
        "root",
        "background",
        *(set(get_args(themes.LiteralAppearance)) - {"inherit"}),
    ])
    assert {
        "accent_color": get_args(themes.LiteralAccentColor),
        "gray_color": get_args(themes.LiteralGrayColor),
        "radius": get_args(themes.LiteralRadius),
        "scaling": get_args(themes.LiteralScaling),
        "appearance": ("inherit", "light", "dark"),
        "panel_background": get_args(themes.LiteralPanelBackground),
    } == themes.OPTIONS


def test_theme_defaults_are_the_ones_of_radix_but_for_the_accent():
    """Reflex has always made blue the accent, where Radix Themes has indigo."""
    assert dataclasses.asdict(Theme()) == {
        **_radix_tokens.DEFAULTS,
        "accent_color": "blue",
        "appearance": "inherit",
        "has_background": True,
        "look": "radix",
        "slots": {},
        "background": None,
        "fonts": {},
        "tokens": {},
        "shadows": None,
    }
    assert _radix_tokens.DEFAULTS["accent_color"] == "indigo"


def test_theme_is_a_frozen_value():
    theme = Theme(accent_color="indigo", radius="large")
    assert theme == Theme(radius="large", accent_color="indigo")
    assert hash(theme) == hash(Theme(radius="large", accent_color="indigo"))
    # The style of the slots is a dict, which has no hash.
    styled = Theme(radius="large", slots={"button": {"color": "red"}})
    assert hash(styled) == hash(Theme(radius="large"))
    assert styled != Theme(radius="large")
    with pytest.raises(dataclasses.FrozenInstanceError):
        theme.radius = "small"  # pyright: ignore [reportAttributeAccessIssue]


@pytest.mark.parametrize(
    ("options", "message"),
    [
        (
            {"accent_color": "indgo"},
            (
                'rx.ui.Theme: unknown accent_color "indgo". Did you mean "indigo"? '
                f"The values are {ACCENT_VALUES}, or {OWN_COLOR}."
            ),
        ),
        (
            {"accent_color": "mauve"},
            (
                'rx.ui.Theme: unknown accent_color "mauve". The values are '
                f"{ACCENT_VALUES}, or {OWN_COLOR}."
            ),
        ),
        (
            {"gray_color": "slat"},
            (
                'rx.ui.Theme: unknown gray_color "slat". Did you mean "slate"? The '
                'values are "auto", "gray", "mauve", "slate", "sage", "olive", '
                f'"sand", or {OWN_COLOR}.'
            ),
        ),
        (
            {"radius": "big"},
            (
                'rx.ui.Theme: unknown radius "big". The values are "none", "small", '
                '"medium", "large", "full".'
            ),
        ),
        (
            {"scaling": 100},
            (
                "rx.ui.Theme: unknown scaling 100. The values are "
                '"90%", "95%", "100%", "105%", "110%".'
            ),
        ),
        (
            {"scaling": "100"},
            (
                'rx.ui.Theme: unknown scaling "100". Did you mean "100%"? The values '
                'are "90%", "95%", "100%", "105%", "110%".'
            ),
        ),
        (
            {"appearance": "system"},
            (
                'rx.ui.Theme: unknown appearance "system". The values are '
                '"inherit", "light", "dark".'
            ),
        ),
        (
            {"panel_background": None},
            (
                "rx.ui.Theme: unknown panel_background None. The values are "
                '"solid", "translucent".'
            ),
        ),
        (
            {"has_background": "yes"},
            "rx.ui.Theme: has_background must be True or False, not 'yes'.",
        ),
        (
            {"accent_color": ThemeState.accent},
            (
                "rx.ui.Theme: accent_color is bound to state, but the theme of an "
                "app is compiled ahead of time. Give it one of its values, or bind "
                "the option of an rx.ui.theme(...) around the page."
            ),
        ),
    ],
)
def test_theme_refuses_a_value_an_option_does_not_take(
    options: dict[str, Any], message: str
):
    """A mistake in rxconfig.py stops the app there, and says what to write.

    Args:
        options: The options of the theme.
        message: The whole error message.
    """
    with pytest.raises(ThemeError) as error:
        Theme(**options)
    assert str(error.value) == message


HELPER_IMPORT = ("class-name.js", "className", "reflexUIClassName")


def _theme(
    refs: tuple[str, ...],
    imports: tuple[tuple[str, str, str | None], ...],
) -> ThemeStyles:
    """Build what a theme element with literal options is expected to need.

    Args:
        refs: The compiled styles after the scopes and the focus.
        imports: The imports beside the ones every theme element has.

    Returns:
        The expected styles: the class names are joined once, in a constant
        named after the call that joins them.
    """
    call = (
        '"reflex-ui-theme " + reflexUIClassName('
        + ", ".join((*SCOPES, "focusScope", *refs))
        + ")"
    )
    name = "reflexUIClasses_" + hashlib.sha256(call.encode()).hexdigest()[:10]
    return ThemeStyles(
        classes=name,
        imports=tuple(
            sorted([
                *imports,
                HELPER_IMPORT,
                FOCUS_IMPORT,
                *SCOPE_IMPORTS,
                STYLES_IMPORT,
            ])
        ),
        declarations=(f"const {name} = {call};",),
    )


def test_app_theme_sets_every_option():
    """The element around an app depends on nothing outside it."""
    styles = app_theme_styles(Theme(accent_color="indigo", radius="large"))
    assert styles == ThemeStyles(
        classes="reflexUIClasses_35e01a8868",
        imports=(
            HELPER_IMPORT,
            ("themes/accent/indigo.js", "accentIndigo", None),
            FOCUS_IMPORT,
            ("themes/gray/slate.js", "graySlate", None),
            ("themes/panel.js", "panelTranslucent", None),
            ("themes/radius.js", "radiusLarge", None),
            ("themes/scaling.js", "scaling100", None),
            *SCOPE_IMPORTS,
            STYLES_IMPORT,
        ),
        declarations=(
            (
                'const reflexUIClasses_35e01a8868 = "reflex-ui-theme " + '
                "reflexUIClassName(spaceScope, radiusScope, typographyScope, "
                "shadowScope, colorScope, focusScope, accentIndigo, graySlate, "
                "radiusLarge, scaling100, panelTranslucent, reflexUITheme.root, "
                "reflexUITheme.background);"
            ),
        ),
    )
    assert app_theme_styles(
        Theme(
            accent_color="gray",
            gray_color="olive",
            radius="none",
            scaling="110%",
            appearance="dark",
            panel_background="solid",
            has_background=False,
        ),
        "sx_0123456789_o",
    ) == _theme(
        (
            "accentGray",
            "grayOlive",
            "radiusNone",
            "scaling110",
            "panelSolid",
            "reflexUITheme.root",
            "reflexUITheme.dark",
            # The style of the element itself is last: it wins a property.
            "sx_0123456789_o",
        ),
        (
            ("themes/accent/gray.js", "accentGray", None),
            ("themes/gray/olive.js", "grayOlive", None),
            ("themes/panel.js", "panelSolid", None),
            ("themes/radius.js", "radiusNone", None),
            ("themes/scaling.js", "scaling110", None),
        ),
    )


def test_every_accent_has_the_gray_that_matches_it():
    """``auto`` is resolved when the app is compiled."""
    for accent, gray in _radix_tokens.MATCHING_GRAY.items():
        styles = app_theme_styles(Theme(accent_color=accent))  # pyright: ignore [reportArgumentType]
        assert styles == _theme(
            (
                f"accent{accent.capitalize()}",
                f"gray{gray.capitalize()}",
                "radiusMedium",
                "scaling100",
                "panelTranslucent",
                "reflexUITheme.root",
                "reflexUITheme.background",
            ),
            (
                (f"themes/accent/{accent}.js", f"accent{accent.capitalize()}", None),
                (f"themes/gray/{gray}.js", f"gray{gray.capitalize()}", None),
                ("themes/panel.js", "panelTranslucent", None),
                ("themes/radius.js", "radiusMedium", None),
                ("themes/scaling.js", "scaling100", None),
            ),
        )


def _nested(
    refs: tuple[str, ...], imports: tuple[tuple[str, str, str | None], ...]
) -> ThemeStyles:
    """Build what a nested theme is expected to need.

    Args:
        refs: The compiled styles of its options, then the ones of the
            element after its root style.
        imports: The imports beside the ones every theme element has.

    Returns:
        The expected styles.
    """
    after = tuple(ref for ref in refs if ref.startswith("reflexUITheme"))
    before = refs[: len(refs) - len(after)]
    return _theme((*before, "reflexUITheme.root", *after), imports)


RED = ("themes/accent/red.js", "accentRed", None)
MAUVE = ("themes/gray/mauve.js", "grayMauve", None)
OLIVE = ("themes/gray/olive.js", "grayOlive", None)
GRAY_ACCENT = ("themes/accent/gray.js", "accentGray", None)


@pytest.mark.parametrize(
    ("options", "app_theme", "expected"),
    [
        # Nothing set: the element only declares again what reads the theme.
        ({}, Theme(), _nested((), ())),
        # An accent keeps the gray around the element, as in Radix Themes.
        ({"accent_color": "red"}, Theme(), _nested(("accentRed",), (RED,))),
        (
            {"accent_color": "red", "gray_color": "olive"},
            Theme(),
            _nested(("accentRed", "grayOlive"), (RED, OLIVE)),
        ),
        (
            {"accent_color": "red", "gray_color": "auto"},
            Theme(gray_color="sand"),
            _nested(("accentRed", "grayMauve"), (RED, MAUVE)),
        ),
        # A gray alone, and the gray that matches the accent of the app.
        ({"gray_color": "olive"}, Theme(), _nested(("grayOlive",), (OLIVE,))),
        (
            {"gray_color": "auto"},
            Theme(accent_color="red"),
            _nested(("grayMauve",), (MAUVE,)),
        ),
        # Under the gray accent, the accent is named again to follow the gray.
        (
            {"gray_color": "olive"},
            Theme(accent_color="gray"),
            _nested(("accentGray", "grayOlive"), (GRAY_ACCENT, OLIVE)),
        ),
        (
            {"radius": "full", "scaling": "90%", "panel_background": "solid"},
            Theme(),
            _nested(
                ("radiusFull", "scaling90", "panelSolid"),
                (
                    ("themes/radius.js", "radiusFull", None),
                    ("themes/scaling.js", "scaling90", None),
                    ("themes/panel.js", "panelSolid", None),
                ),
            ),
        ),
        # An appearance paints the background unless it is told not to.
        (
            {"appearance": "dark"},
            Theme(),
            _nested(("reflexUITheme.background", "reflexUITheme.dark"), ()),
        ),
        (
            {"appearance": "light", "has_background": False},
            Theme(),
            _nested(("reflexUITheme.light",), ()),
        ),
        ({"appearance": "inherit"}, Theme(), _nested((), ())),
        (
            {"has_background": True},
            Theme(),
            _nested(("reflexUITheme.background",), ()),
        ),
        # A Var that holds a constant is the constant.
        (
            {
                "accent_color": LiteralVar.create("red"),
                "appearance": LiteralVar.create("dark"),
                "has_background": LiteralVar.create(False),
            },
            Theme(),
            _nested(("accentRed", "reflexUITheme.dark"), (RED,)),
        ),
    ],
)
def test_nested_theme_sets_what_it_is_given(
    options: dict[str, Any], app_theme: Theme, expected: ThemeStyles
):
    """A literal option imports the one StyleX theme it names.

    Args:
        options: The options of the nested theme.
        app_theme: The theme of the app.
        expected: What the element needs.
    """
    assert theme_styles("rx.ui.theme", **options, app_theme=app_theme) == expected


def _map(name: str, entries: dict[str, str]) -> str:
    """Write the map an option bound to state is looked up in.

    Args:
        name: The name of the map.
        entries: The compiled style of each value.

    Returns:
        The expected declaration.
    """
    body = ", ".join(f'"{key}": {value}' for key, value in entries.items())
    return f"const {name} = {{ __proto__: null, {body} }};"


ACCENT_MAP = _map(
    "reflexUIAccents",
    {
        name: f"accent{name.capitalize()}"
        for name in sorted(_radix_tokens.ACCENT_THEMES)
    },
)


def test_accent_bound_to_state_imports_every_accent():
    """The page chooses among all of them when it renders."""
    accent = str(ThemeState.accent)
    styles = theme_styles(
        "rx.ui.theme", accent_color=ThemeState.accent, app_theme=Theme()
    )
    assert styles.classes == (
        '"reflex-ui-theme " + reflexUIClassName(spaceScope, radiusScope, '
        "typographyScope, shadowScope, colorScope, focusScope, "
        f"reflexUIAccents[{accent}], reflexUITheme.root)"
    )
    assert styles.imports == tuple(
        sorted([
            HELPER_IMPORT,
            *ACCENT_IMPORTS,
            FOCUS_IMPORT,
            *SCOPE_IMPORTS,
            STYLES_IMPORT,
        ])
    )
    assert styles.declarations == (ACCENT_MAP,)
    assert [var.equals(ThemeState.accent) for var in styles.vars] == [True]

    # The gray that matches each accent is chosen the same way.
    styles = theme_styles(
        "rx.ui.theme",
        accent_color=ThemeState.accent,
        gray_color="auto",
        app_theme=Theme(),
        style="sx_0123456789_o",
    )
    assert styles.classes == (
        '"reflex-ui-theme " + reflexUIClassName(spaceScope, radiusScope, '
        "typographyScope, shadowScope, colorScope, focusScope, "
        f"reflexUIAccents[{accent}], reflexUIMatchingGrays[{accent}], "
        "reflexUITheme.root, sx_0123456789_o)"
    )
    assert styles.imports == tuple(
        sorted([
            HELPER_IMPORT,
            *ACCENT_IMPORTS,
            *GRAY_IMPORTS,
            FOCUS_IMPORT,
            *SCOPE_IMPORTS,
            STYLES_IMPORT,
        ])
    )
    assert styles.declarations == (
        ACCENT_MAP,
        _map(
            "reflexUIMatchingGrays",
            {
                name: f"gray{gray.capitalize()}"
                for name, gray in sorted(_radix_tokens.MATCHING_GRAY.items())
            },
        ),
    )


GRAY_MAP = _map(
    "reflexUIGrays",
    {name: f"gray{name.capitalize()}" for name in sorted(_radix_tokens.GRAY_THEMES)},
)


def test_gray_bound_to_state_can_be_auto():
    """A gray of "auto" in state is the gray that matches the accent color."""
    gray, accent = str(ThemeState.gray), str(ThemeState.accent)
    start = (
        '"reflex-ui-theme " + reflexUIClassName(spaceScope, radiusScope, '
        "typographyScope, shadowScope, colorScope, focusScope, "
    )
    # An accent color of its own, known when the app is compiled.
    styles = theme_styles("rx.ui.theme", accent_color="red", gray_color=ThemeState.gray)
    assert styles.classes == (
        f'{start}accentRed, ({gray} === "auto" ? grayMauve : reflexUIGrays[{gray}]), '
        "reflexUITheme.root)"
    )
    assert styles.declarations == (GRAY_MAP,)
    # An accent color in state too: its gray is looked up as well.
    styles = theme_styles(
        "rx.ui.theme", accent_color=ThemeState.accent, gray_color=ThemeState.gray
    )
    assert styles.classes == (
        f"{start}reflexUIAccents[{accent}], "
        f'({gray} === "auto" ? reflexUIMatchingGrays[{accent}] : '
        f"reflexUIGrays[{gray}]), reflexUITheme.root)"
    )
    assert styles.declarations == (
        ACCENT_MAP,
        _map(
            "reflexUIMatchingGrays",
            {
                name: f"gray{matching.capitalize()}"
                for name, matching in sorted(_radix_tokens.MATCHING_GRAY.items())
            },
        ),
        GRAY_MAP,
    )
    # With no accent color to match, the gray is one of the map or none.
    styles = theme_styles("rx.ui.theme", gray_color=ThemeState.gray)
    assert styles.classes == f"{start}reflexUIGrays[{gray}], reflexUITheme.root)"


def test_every_option_can_be_bound_to_state():
    state = ThemeState
    styles = theme_styles(
        "rx.ui.theme",
        gray_color=state.gray,
        radius=state.radius,
        scaling=state.scaling,
        panel_background=state.panel,
        appearance=state.appearance,
        has_background=state.background,
        app_theme=Theme(),
    )
    appearance = str(state.appearance)
    assert styles.classes == (
        '"reflex-ui-theme " + reflexUIClassName(spaceScope, radiusScope, '
        "typographyScope, shadowScope, colorScope, focusScope, "
        # "auto" is the gray of the accent, which is the one of the app here.
        f'({state.gray!s} === "auto" ? graySlate : reflexUIGrays[{state.gray!s}]), '
        f"reflexUIRadii[{state.radius!s}], "
        f"reflexUIScalings[{state.scaling!s}], reflexUIPanels[{state.panel!s}], "
        f"reflexUITheme.root, ({state.background!s}) && reflexUITheme.background, "
        f"reflexUITheme[{appearance}])"
    )
    assert styles.declarations == (
        _map(
            "reflexUIGrays",
            {
                name: f"gray{name.capitalize()}"
                for name in sorted(_radix_tokens.GRAY_THEMES)
            },
        ),
        (
            'const reflexUIRadii = { __proto__: null, "full": radiusFull, '
            '"large": radiusLarge, "medium": radiusMedium, "none": radiusNone, '
            '"small": radiusSmall };'
        ),
        (
            'const reflexUIScalings = { __proto__: null, "100%": scaling100, '
            '"105%": scaling105, "110%": scaling110, "90%": scaling90, '
            '"95%": scaling95 };'
        ),
        (
            'const reflexUIPanels = { __proto__: null, "solid": panelSolid, '
            '"translucent": panelTranslucent };'
        ),
    )
    assert styles.imports == tuple(
        sorted([
            HELPER_IMPORT,
            *GRAY_IMPORTS,
            FOCUS_IMPORT,
            *(
                ("themes/panel.js", name, None)
                for name in ("panelSolid", "panelTranslucent")
            ),
            *(
                ("themes/radius.js", f"radius{name}", None)
                for name in ("Full", "Large", "Medium", "None", "Small")
            ),
            *(
                ("themes/scaling.js", f"scaling{name}", None)
                for name in ("100", "105", "110", "90", "95")
            ),
            *SCOPE_IMPORTS,
            STYLES_IMPORT,
        ])
    )
    assert [str(var) for var in styles.vars] == [
        str(state.gray),
        str(state.radius),
        str(state.scaling),
        str(state.panel),
        appearance,
        str(state.background),
    ]

    # An appearance bound to state paints the background when it is one.
    styles = theme_styles("rx.ui.theme", appearance=state.appearance, app_theme=Theme())
    assert styles.classes == (
        '"reflex-ui-theme " + reflexUIClassName(spaceScope, radiusScope, '
        "typographyScope, shadowScope, colorScope, focusScope, "
        f'reflexUITheme.root, ({appearance}) !== "inherit" && '
        f"reflexUITheme.background, reflexUITheme[{appearance}])"
    )


@pytest.mark.parametrize(
    ("options", "app_theme", "message"),
    [
        (
            {"accent_color": "rubby"},
            Theme(),
            (
                'rx.ui.theme: unknown accent_color "rubby". Did you mean "ruby"? '
                f"The values are {ACCENT_VALUES}."
            ),
        ),
        (
            {"gray_color": "blue"},
            Theme(),
            (
                'rx.ui.theme: unknown gray_color "blue". The values are "auto", '
                '"gray", "mauve", "slate", "sage", "olive", "sand".'
            ),
        ),
        (
            {"radius": "round"},
            Theme(),
            (
                'rx.ui.theme: unknown radius "round". The values are "none", '
                '"small", "medium", "large", "full".'
            ),
        ),
        (
            {"appearance": "night"},
            Theme(),
            (
                'rx.ui.theme: unknown appearance "night". Did you mean "light"? The values are '
                '"inherit", "light", "dark".'
            ),
        ),
        (
            {"has_background": 1},
            Theme(),
            "rx.ui.theme: has_background must be True or False, not 1.",
        ),
        (
            {"gray_color": "auto"},
            None,
            (
                'rx.ui.theme: gray_color "auto" is the gray that matches an accent '
                "color. Give accent_color too, or name the gray."
            ),
        ),
    ],
)
def test_nested_theme_refuses_a_value_an_option_does_not_take(
    options: dict[str, Any], app_theme: Theme | None, message: str
):
    """The error names the component and lists what the option takes.

    Args:
        options: The options of the nested theme.
        app_theme: The theme of the app.
        message: The whole error message.
    """
    with pytest.raises(ThemeError) as error:
        theme_styles("rx.ui.theme", **options, app_theme=app_theme)
    assert str(error.value) == message


def test_color_scheme_is_an_accent_on_one_element():
    """A component with a color imports its accent, and the focus that follows."""
    red = ThemeStyles(
        classes="reflexUIClasses_01ac7ed29f",
        imports=(HELPER_IMPORT, RED, FOCUS_IMPORT),
        declarations=(
            (
                "const reflexUIClasses_01ac7ed29f = "
                "reflexUIClassName(accentRed, focusScope);"
            ),
        ),
    )
    assert color_scheme_styles("rx.ui.button", "red") == red
    assert color_scheme_styles("rx.ui.button", LiteralVar.create("red")) == red
    # A gray component keeps the focus colors of the theme, as in Radix Themes.
    assert color_scheme_styles("rx.ui.button", "gray") == ThemeStyles(
        classes="reflexUIClasses_fe8edd03f8",
        imports=(HELPER_IMPORT, GRAY_ACCENT),
        declarations=(
            "const reflexUIClasses_fe8edd03f8 = reflexUIClassName(accentGray);",
        ),
    )
    with pytest.raises(ThemeError) as error:
        color_scheme_styles("rx.ui.button", "slate")
    assert str(error.value) == (
        f'rx.ui.button: unknown color_scheme "slate". The values are {ACCENT_VALUES}.'
    )


def test_color_scheme_bound_to_state_indexes_a_table_of_class_names():
    """Every accent is imported, and joined with its focus when the module loads."""
    styles = color_scheme_styles("rx.ui.button", ThemeState.accent)
    assert styles.classes == f"reflexUIColorSchemes[{ThemeState.accent!s}]"
    assert styles.imports == tuple(
        sorted([HELPER_IMPORT, *ACCENT_IMPORTS, FOCUS_IMPORT])
    )
    assert styles.declarations == (
        _map(
            "reflexUIColorSchemes",
            {
                name: "reflexUIClassName(accentGray)"
                if name == "gray"
                else f"reflexUIClassName(accent{name.capitalize()}, focusScope)"
                for name in sorted(_radix_tokens.ACCENT_THEMES)
            },
        ),
    )
    assert [var.equals(ThemeState.accent) for var in styles.vars] == [True]


def test_import_dict_names_the_modules_as_an_app_imports_them():
    assert color_scheme_styles("rx.ui.button", "red").import_dict() == {
        "$/reflex-ui/class-name.js": [
            ImportVar(tag="className", alias="reflexUIClassName")
        ],
        "$/reflex-ui/themes/accent/red.js": [ImportVar(tag="accentRed")],
        "$/reflex-ui/themes/focus.js": [ImportVar(tag="focusScope")],
    }
    assert theme_styles("rx.ui.theme", app_theme=Theme()).import_dict() == {
        "$/reflex-ui/class-name.js": [
            ImportVar(tag="className", alias="reflexUIClassName")
        ],
        "$/reflex-ui/themes/focus.js": [ImportVar(tag="focusScope")],
        "$/reflex-ui/themes/scope.js": [
            ImportVar(tag="colorScope"),
            ImportVar(tag="radiusScope"),
            ImportVar(tag="shadowScope"),
            ImportVar(tag="spaceScope"),
            ImportVar(tag="typographyScope"),
        ],
        "$/reflex-ui/themes/theme.js": [ImportVar(tag="theme", alias="reflexUITheme")],
    }


def test_radius_styles_of_a_component():
    """A radius on one element is its theme, and the steps that read it."""
    full = ThemeStyles(
        classes="reflexUIClasses_4c7cd6a7ce",
        imports=(
            HELPER_IMPORT,
            ("themes/radius.js", "radiusFull", None),
            ("themes/scope.js", "radiusScope", None),
        ),
        declarations=(
            (
                "const reflexUIClasses_4c7cd6a7ce = "
                "reflexUIClassName(radiusScope, radiusFull);"
            ),
        ),
    )
    assert radius_styles("rx.ui.button", "full") == full
    assert radius_styles("rx.ui.button", LiteralVar.create("full")) == full
    with pytest.raises(ThemeError) as error:
        radius_styles("rx.ui.button", "round")
    assert str(error.value) == (
        'rx.ui.button: unknown radius "round". The values are "none", "small", '
        '"medium", "large", "full".'
    )


def test_radius_bound_to_state_indexes_a_table_of_class_names():
    """Every radius is imported, and joined with the steps when the module loads."""
    styles = radius_styles("rx.ui.button", ThemeState.radius)
    assert styles.classes == f"reflexUIElementRadii[{ThemeState.radius!s}]"
    assert styles.imports == (
        HELPER_IMPORT,
        ("themes/radius.js", "radiusFull", None),
        ("themes/radius.js", "radiusLarge", None),
        ("themes/radius.js", "radiusMedium", None),
        ("themes/radius.js", "radiusNone", None),
        ("themes/radius.js", "radiusSmall", None),
        ("themes/scope.js", "radiusScope", None),
    )
    assert styles.declarations == (
        _map(
            "reflexUIElementRadii",
            {
                name: f"reflexUIClassName(radiusScope, radius{name.capitalize()})"
                for name in _radix_tokens.RADIUS_THEMES
            },
        ),
    )
    assert [var.equals(ThemeState.radius) for var in styles.vars] == [True]


def test_theme_panel_tables_join_every_theme():
    """The panel reads the class names of every value of every option."""

    def table(themes: dict[str, tuple[str, str]]) -> str:
        entries = ", ".join([
            f'"{value}": reflexUIClassName({export})'
            for value, (_, export) in themes.items()
        ])
        return f"{{ __proto__: null, {entries} }}"

    tables = theme_panel_tables()
    assert tables.classes == "reflexUIThemePanel"
    assert tables.declarations == (
        (
            "const reflexUIThemePanel = { "
            f"accentColor: {table(_radix_tokens.ACCENT_THEMES)}, "
            f"grayColor: {table(_radix_tokens.GRAY_THEMES)}, "
            f"radius: {table(_radix_tokens.RADIUS_THEMES)}, "
            f"scaling: {table(_radix_tokens.SCALING_THEMES)}, "
            f"panelBackground: {table(_radix_tokens.PANEL_BACKGROUND_THEMES)}, "
            "appearance: { __proto__: null, "
            '"light": reflexUIClassName(reflexUITheme.light), '
            '"dark": reflexUIClassName(reflexUITheme.dark) }, '
            f"matching: {json.dumps(_radix_tokens.MATCHING_GRAY)}, "
            'defaults: {"accentColor": "blue", "grayColor": "auto", "radius": '
            '"medium", "scaling": "100%", "panelBackground": "translucent", '
            '"appearance": "inherit"} };'
        ),
    )
    assert tables.vars == ()
    assert tables.imports == tuple(
        sorted(
            {
                ("class-name.js", "className", "reflexUIClassName"),
                ("themes/theme.js", "theme", "reflexUITheme"),
                *(
                    (*theme, None)
                    for themes in (
                        _radix_tokens.ACCENT_THEMES,
                        _radix_tokens.GRAY_THEMES,
                        _radix_tokens.RADIUS_THEMES,
                        _radix_tokens.SCALING_THEMES,
                        _radix_tokens.PANEL_BACKGROUND_THEMES,
                    )
                    for theme in themes.values()
                ),
            },
            key=operator.itemgetter(0, 1),
        )
    )


def test_an_unknown_look_is_refused():
    """A look the components do not have is an error that lists the ones they have."""
    with pytest.raises(ThemeError) as error:
        Theme(look="uisdk")  # pyright: ignore[reportArgumentType]
    assert str(error.value) == (
        'rx.ui.Theme: unknown look "uisdk". Did you mean "ui-sdk"? The values '
        'are "radix", "ui-sdk", "none".'
    )


@pytest.mark.parametrize(
    ("slots", "message"),
    [
        (
            {"btn": {"color": "red"}},
            'rx.ui.Theme: no element has the slot "btn". Did you mean "button"?',
        ),
        (
            {"tabs-trigger": {"color": "red"}},
            (
                'rx.ui.Theme: no element has the slot "tabs-trigger". '
                'rx.ui.tabs.trigger has the slot "tabs-tab".'
            ),
        ),
        (
            {"button": {"colr": "red"}},
            (
                'rx.ui.Theme: the slot "button": unknown CSS property "colr". '
                'Did you mean "color"?'
            ),
        ),
    ],
)
def test_the_slots_of_the_app_theme_are_checked_where_it_is_created(
    slots: Any, message: str
):
    """A mistake in the slots of the app's theme stops the app where the theme is written, as a component's slots do."""
    with pytest.raises(StyleError) as error:
        rx.ui.Theme(slots=slots)
    assert str(error.value) == message


# The scales of #d9480f and #8b8d98 as custom properties: those of
# test_palette.py, light and dark.
OWN_SCALES = {
    "--accent-1": "light-dark(#fffcfb, #160f0d)",
    "--accent-2": "light-dark(#fff8f5, #1e1512)",
    "--accent-3": "light-dark(#ffebe5, #38180e)",
    "--accent-4": "light-dark(#ffdcd1, #4d1706)",
    "--accent-5": "light-dark(#ffcdbe, #5d1f0a)",
    "--accent-6": "light-dark(#febda9, #6d2b17)",
    "--accent-7": "light-dark(#f5a992, #843c26)",
    "--accent-8": "light-dark(#eb9074, #aa4f33)",
    "--accent-9": "#d9480f",
    "--accent-10": "light-dark(#c73d00, #c83c00)",
    "--accent-11": "light-dark(#ce4002, #fd997a)",
    "--accent-12": "light-dark(#5a2a1b, #fad4c8)",
    "--accent-a1": "light-dark(#ff400004, #e6000006)",
    "--accent-a2": "light-dark(#ff4d000a, #fe5a240e)",
    "--accent-a3": "light-dark(#ff3b001a, #fe3c002a)",
    "--accent-a4": "light-dark(#ff3d002e, #fd290041)",
    "--accent-a5": "light-dark(#ff3b0041, #fd3c0052)",
    "--accent-a6": "light-dark(#fd3c0056, #fe542163)",
    "--accent-a7": "light-dark(#e836006d, #fd693c7c)",
    "--accent-a8": "light-dark(#db34008b, #ff7246a4)",
    "--accent-a9": "light-dark(#d73d00f0, #fe520fd7)",
    "--accent-a10": "light-dark(#c73d00, #fe4900c5)",
    "--accent-a11": "light-dark(#ce3e00fd, #ff9a7bfd)",
    "--accent-a12": "light-dark(#471100e4, #ffd8ccfa)",
    "--accent-contrast": "#ffffff",
    "--accent-surface": "light-dark(#fff6f3cc, #2b191380)",
    "--accent-indicator": "var(--accent-9)",
    "--accent-track": "var(--accent-9)",
    "--gray-1": "light-dark(#fcfcfd, #111113)",
    "--gray-2": "light-dark(#f9f9fb, #19191b)",
    "--gray-3": "light-dark(#f0f0f3, #222225)",
    "--gray-4": "light-dark(#e7e8ec, #292a2e)",
    "--gray-5": "light-dark(#e0e1e6, #303136)",
    "--gray-6": "light-dark(#d8d9e0, #393a40)",
    "--gray-7": "light-dark(#cdced6, #47484f)",
    "--gray-8": "light-dark(#b9bbc6, #5e606a)",
    "--gray-9": "light-dark(#8b8d98, #6c6e79)",
    "--gray-10": "light-dark(#81838d, #797b86)",
    "--gray-11": "light-dark(#62636c, #b1b3bd)",
    "--gray-12": "light-dark(#1e1f24, #eeeef0)",
    "--gray-a1": "light-dark(#00005503, #1111bb03)",
    "--gray-a2": "light-dark(#00005506, #cbcbf90b)",
    "--gray-a3": "light-dark(#0000330f, #d6d6f916)",
    "--gray-a4": "light-dark(#000b3618, #d1d9f920)",
    "--gray-a5": "light-dark(#0009321f, #d7ddfd28)",
    "--gray-a6": "light-dark(#00073527, #d9defc33)",
    "--gray-a7": "light-dark(#00062e32, #dee2fd43)",
    "--gray-a8": "light-dark(#00083046, #dde3fd60)",
    "--gray-a9": "light-dark(#00051d74, #e0e4fd70)",
    "--gray-a10": "light-dark(#0005197e, #e3e7fd7e)",
    "--gray-a11": "light-dark(#0002119d, #edf0feb9)",
    "--gray-a12": "light-dark(#000107e1, #fdfdffef)",
    "--gray-contrast": "#ffffff",
    "--gray-surface": "light-dark(#ffffffcc, rgba(0, 0, 0, 0.05))",
    "--gray-indicator": "var(--gray-9)",
    "--gray-track": "var(--gray-9)",
}


def test_a_color_of_the_apps_own_is_its_scale_under_radixs_look():
    """A CSS color is a scale made as Radix makes a custom palette: step 9 is the color, and the contrast white on it."""
    theme = rx.ui.Theme(accent_color="#D9480F", gray_color="#8B8D98")
    assert themes.theme_properties(theme, "radix") == OWN_SCALES
    assert OWN_SCALES["--accent-9"] == "#d9480f"
    assert OWN_SCALES["--accent-contrast"] == "#ffffff"
    # Neither is a theme of Radix Themes: their scales are custom properties.
    assert {module for module, _, _ in app_theme_styles(theme).imports} == {
        "class-name.js",
        "themes/focus.js",
        "themes/panel.js",
        "themes/radius.js",
        "themes/scaling.js",
        "themes/scope.js",
        "themes/theme.js",
    }


def test_the_auto_gray_of_a_color_of_the_apps_own_is_that_of_its_closest_scale():
    """An orange is closest to tomato, whose gray is mauve."""
    theme = rx.ui.Theme(accent_color="#D9480F")
    assert themes.auto_gray("#D9480F") == "mauve"
    assert ("themes/gray/mauve.js", "grayMauve", None) in app_theme_styles(
        theme
    ).imports
    assert themes.theme_properties(theme, "radix") == {
        key: value for key, value in OWN_SCALES.items() if key.startswith("--accent-")
    }


@pytest.mark.parametrize("look", ["radix", "ui-sdk", "none"])
def test_the_background_fonts_shadows_and_tokens_of_the_app_theme(look: str):
    """Under every look the theme sets them as custom properties, the tokens last; UI SDK's look reads its own too."""
    theme = rx.ui.Theme(
        look=look,  # pyright: ignore[reportArgumentType]
        background=("#F5F1E8", "#14161A"),
        fonts={
            "body": "Inter, sans-serif",
            "heading": "Fraunces",
            "code": "JetBrains Mono",
        },
        shadows="none",
        tokens={"--radius-2": "2px", "--shadow-3": "0 1px red"},
    )
    ui_sdk = look == "ui-sdk"
    assert themes.theme_properties(theme, look) == {
        "--color-background": "light-dark(#F5F1E8, #14161A)",
        **({"--ui-background": "light-dark(#F5F1E8, #14161A)"} if ui_sdk else {}),
        "--default-font-family": "Inter, sans-serif",
        **({"--ui-font-sans": "Inter, sans-serif"} if ui_sdk else {}),
        "--heading-font-family": "Fraunces",
        "--code-font-family": "JetBrains Mono",
        **({"--ui-font-mono": "JetBrains Mono"} if ui_sdk else {}),
        # Under another look than Radix's, no stylesheet sets the font.
        **({"font_family": "Inter, sans-serif"} if look != "radix" else {}),
        "--shadow-1": "0 0 #0000",
        "--shadow-2": "0 0 #0000",
        "--shadow-3": "0 1px red",
        "--shadow-4": "0 0 #0000",
        "--shadow-5": "0 0 #0000",
        "--shadow-6": "0 0 #0000",
        **({"--ui-shadow": "0 0 #0000"} if ui_sdk else {}),
        "--radius-2": "2px",
    }


def test_a_background_is_one_color_or_one_for_each_appearance():
    """One color is both; light-dark() is read as the pair it writes."""
    assert [
        rx.ui.Theme(background=background).backgrounds()
        for background in ("#fff", ("#fff", "#000"), "light-dark(#fff, rgb(0 0 0))")
    ] == [("#fff", "#fff"), ("#fff", "#000"), ("#fff", "rgb(0 0 0)")]
    assert rx.ui.Theme().backgrounds() is None


def test_the_scales_of_a_color_of_the_apps_own_are_made_against_its_background():
    """The steps ease from the background, and the translucent ones are over it."""
    theme = rx.ui.Theme(accent_color="#D9480F", background=("#F5F1E8", "#14161A"))
    properties = themes.theme_properties(theme, "radix")
    assert [properties[f"--accent-{step}"] for step in ("1", "9", "a1", "a9")] == [
        "light-dark(#f0edec, #1b1412)",
        "#d9480f",
        "light-dark(#d9dbff2d, #f4000008)",
        "light-dark(#d83d00ef, #ff510dd6)",
    ]


@pytest.mark.parametrize(
    ("options", "message"),
    [
        (
            {"background": "url(paper.png)"},
            (
                "rx.ui.Theme: background 'url(paper.png)' cannot be used: "
                '"url(paper.png)" is no opaque CSS color: a hex color such as '
                '"#d9480f", a named color, or rgb(), hsl(), oklch() or oklab().'
            ),
        ),
        (
            {"background": ("#fff",)},
            (
                "rx.ui.Theme: background is a CSS color, or a pair of them for the "
                "light and the dark appearance, not ('#fff',)."
            ),
        ),
        (
            {"fonts": {"bdy": "Inter"}},
            (
                "rx.ui.Theme: fonts has no 'bdy'. Did you mean \"body\"? It takes "
                '"body", "heading", "code".'
            ),
        ),
        (
            {"fonts": {"body": 1}},
            "rx.ui.Theme: fonts['body'] must be a string, not 1.",
        ),
        (
            {"tokens": {"radius-2": "2px"}},
            (
                "rx.ui.Theme: tokens are custom properties, whose names start with "
                "\"--\", not 'radius-2'."
            ),
        ),
        (
            {"tokens": {"--radius-2": 2}},
            "rx.ui.Theme: token --radius-2 must be a string, not 2.",
        ),
        (
            {"shadows": "small"},
            (
                'rx.ui.Theme: shadows takes "none" to take every shadow away, not '
                "'small'."
            ),
        ),
    ],
)
def test_theme_refuses_a_background_font_token_or_shadows_it_cannot_set(
    options: dict[str, Any], message: str
):
    """Each new option is checked where the theme is made, with what it takes."""
    with pytest.raises(ThemeError) as error:
        rx.ui.Theme(**options)
    assert str(error.value) == message
