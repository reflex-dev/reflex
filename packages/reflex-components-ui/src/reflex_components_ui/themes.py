"""The options of a theme, and the StyleX themes each of them applies.

A theme element is a plain element that carries the class of a StyleX theme
for each option it sets. The themes are generated modules of the javascript
package, listed in ``_radix_tokens``: an element imports the ones it names,
and the build emits the CSS of nothing else.
"""

from __future__ import annotations

import dataclasses
import functools
import hashlib
import json
import operator
import re
from collections.abc import Mapping, Sequence
from typing import TYPE_CHECKING, Any, Literal, cast, get_args

from reflex_base.utils.exceptions import ReflexError
from reflex_base.utils.imports import ImportDict, ImportVar
from reflex_base.vars.base import LiteralVar, Var

from reflex_components_ui import _palette, _radix_tokens
from reflex_components_ui.constants import WEB_DIR
from reflex_components_ui.style.lower import NO_SHADOW, suggest

if TYPE_CHECKING:
    from reflex_components_ui.style import StyleProps

LiteralAccentColor = Literal[
    "tomato",
    "red",
    "ruby",
    "crimson",
    "pink",
    "plum",
    "purple",
    "violet",
    "iris",
    "indigo",
    "blue",
    "cyan",
    "teal",
    "jade",
    "green",
    "grass",
    "brown",
    "orange",
    "sky",
    "mint",
    "lime",
    "yellow",
    "amber",
    "gold",
    "bronze",
    "gray",
]
LiteralGrayColor = Literal["auto", "gray", "mauve", "slate", "sage", "olive", "sand"]
LiteralRadius = Literal["none", "small", "medium", "large", "full"]
LiteralScaling = Literal["90%", "95%", "100%", "105%", "110%"]
LiteralAppearance = Literal["inherit", "light", "dark"]
LiteralPanelBackground = Literal["solid", "translucent"]
LiteralLook = Literal["radix", "ui-sdk", "none"]

LiteralFont = Literal["body", "heading", "code"]

# The options that take a color of the app's own.
_COLOR_OPTIONS = ("accent_color", "gray_color")

# A background for each appearance, written as CSS writes one.
_LIGHT_DARK = re.compile(r"light-dark\((.*)\)")


def _split_pair(arguments: str) -> tuple[str, ...]:
    """Split the arguments of ``light-dark()`` at the commas outside parentheses.

    Args:
        arguments: What is between its parentheses.

    Returns:
        Each argument, trimmed.
    """
    parts, depth, start = [], 0, 0
    for index, character in enumerate(arguments):
        if character == "(":
            depth += 1
        elif character == ")":
            depth -= 1
        elif character == "," and depth == 0:
            parts.append(arguments[start:index].strip())
            start = index + 1
    return (*parts, arguments[start:].strip())


def _check_names(
    name: str, option: str, value: Mapping[Any, Any], names: Sequence[str]
) -> None:
    """Fail on a key of an option that is no name it takes.

    Args:
        name: What the option was given to, which starts the error message.
        option: The option.
        value: Its value.
        names: The keys it takes.

    Raises:
        ThemeError: If a key is not one of them, or its value not a string.
    """
    for key, item in value.items():
        if key not in names:
            suggestion = suggest(key, names) if isinstance(key, str) else ""
            choices = ", ".join([f'"{choice}"' for choice in names])
            msg = f"{name}: {option} has no {key!r}.{suggestion} It takes {choices}."
            raise ThemeError(msg)
        if item.__class__ is not str:
            msg = f"{name}: {option}[{key!r}] must be a string, not {item!r}."
            raise ThemeError(msg)


# The looks of the components: Radix Themes', UI SDK's own, or none at all.
LOOKS: tuple[str, ...] = get_args(LiteralLook)

# The values of each option, in the order an error message lists them.
OPTIONS: dict[str, tuple[str, ...]] = {
    "accent_color": get_args(LiteralAccentColor),
    "gray_color": get_args(LiteralGrayColor),
    "radius": get_args(LiteralRadius),
    "scaling": get_args(LiteralScaling),
    "appearance": get_args(LiteralAppearance),
    "panel_background": get_args(LiteralPanelBackground),
}

# The class of every theme element, which the base stylesheet selects on.
THEME_CLASS = "reflex-ui-theme"

# The name the styles of a theme element are imported under: `theme` is what
# an app with Radix Themes imports its own theme as.
_THEME_STYLES = "reflexUITheme"

# The module-level maps an option bound to state is looked up in.
_ACCENT_MAP = "reflexUIAccents"
_GRAY_MAP = "reflexUIGrays"
_MATCHING_GRAY_MAP = "reflexUIMatchingGrays"
_RADIUS_MAP = "reflexUIRadii"
_SCALING_MAP = "reflexUIScalings"
_PANEL_MAP = "reflexUIPanels"
_COLOR_SCHEME_MAP = "reflexUIColorSchemes"
_ELEMENT_RADIUS_MAP = "reflexUIElementRadii"

# What joins the class names of compiled styles, and its local name.
_CLASS_NAME = ("class-name.js", "className")
_CLASS_NAME_ALIAS = "reflexUIClassName"

# What the name of a constant holding joined class names starts with.
_CONSTANT = "reflexUIClasses"


# The theme that declares the steps of the radius scale again.
_RADIUS_SCOPE = next(
    scope for scope in _radix_tokens.SCOPE_THEMES if scope[1] == "radiusScope"
)


class ThemeError(ReflexError, ValueError):
    """A theme option that cannot be applied."""


def check_option(
    name: str, option: str, value: Any, accepts: str | None = None
) -> None:
    """Fail on a value an option of an element does not take, unless it is bound to state.

    Args:
        name: What the option was given to, which starts the error message.
        option: The option.
        value: Its value, or a Var.
        accepts: The option whose values it takes, when it is another one.
    """
    value = literal_option(value)
    if not isinstance(value, Var):
        _check(name, option, value, accepts)


def is_custom(option: str, value: Any) -> bool:
    """Tell whether a color option is a color of the app's own, not a scale's name.

    Args:
        option: ``accent_color`` or ``gray_color``.
        value: Its value.

    Returns:
        Whether it is a string that names no scale of Radix Themes.
    """
    return value.__class__ is str and value not in OPTIONS[option]


def _check_color(name: str, option: str, value: object) -> None:
    """Fail on a value a color option does not take: a scale, or a CSS color.

    Args:
        name: What the option was given to, which starts the error message.
        option: ``accent_color`` or ``gray_color``.
        value: Its value.

    Raises:
        ThemeError: If the value is neither.
    """
    if not is_custom(option, value):
        _check(name, option, value)
        return
    try:
        _palette.parse(cast("str", value))
    except _palette.PaletteError:
        values = OPTIONS[option]
        suggestion = suggest(cast("str", value), values)
        choices = ", ".join([f'"{choice}"' for choice in values])
        msg = (
            f'{name}: unknown {option} "{value}".{suggestion} The values are '
            f"{choices}, or an opaque CSS color: {_palette.COLOR_FORMS}."
        )
        raise ThemeError(msg) from None


def auto_gray(accent_color: str) -> str:
    """Name the gray that matches an accent color, a scale's or the app's own.

    Args:
        accent_color: The accent color.

    Returns:
        The gray scale: for a color of the app's own, the one that matches
        the closest scale of Radix Themes, or that scale when it is a gray.
    """
    matching = _radix_tokens.MATCHING_GRAY
    if accent_color in matching:
        return matching[accent_color]
    closest = _palette.closest_scale(_palette.parse(accent_color))
    return closest if closest in _palette.GRAYS else matching[closest]


def _check(name: str, option: str, value: object, accepts: str | None = None) -> None:
    """Fail on a value an option does not take.

    Args:
        name: What the option was given to, which starts the error message.
        option: The option.
        value: Its value.
        accepts: The option whose values it takes, when it is another one.

    Raises:
        ThemeError: If the value is not one of the option's.
    """
    values = OPTIONS[accepts or option]
    if value.__class__ is str and value in values:
        return
    if isinstance(value, Var):
        msg = (
            f"{name}: {option} is bound to state, but the theme of an app is "
            "compiled ahead of time. Give it one of its values, or bind the "
            "option of an rx.ui.theme(...) around the page."
        )
        raise ThemeError(msg)
    shown = f'"{value}"' if isinstance(value, str) else repr(value)
    suggestion = suggest(value, values) if isinstance(value, str) else ""
    choices = ", ".join([f'"{choice}"' for choice in values])
    msg = f"{name}: unknown {option} {shown}.{suggestion} The values are {choices}."
    raise ThemeError(msg)


def _check_flag(name: str, option: str, value: object) -> None:
    """Fail on a value that is not a boolean.

    Args:
        name: What the option was given to, which starts the error message.
        option: The option.
        value: Its value.

    Raises:
        ThemeError: If the value is not True or False.
    """
    if value.__class__ is not bool:
        msg = f"{name}: {option} must be True or False, not {value!r}."
        raise ThemeError(msg)


@dataclasses.dataclass(frozen=True)
class Theme:
    """The look of the rx.ui components across an app.

    Attributes:
        accent_color: The color of the components that stand out: a scale of
            Radix Themes, or any CSS color, such as ``"#d9480f"``, whose
            scale is made as Radix makes a custom palette, with the color at
            step 9.
        gray_color: The gray of text, borders and surfaces: a gray scale,
            ``"auto"`` for the gray that matches the accent color, or a CSS
            color the gray is tinted with.
        radius: How round corners are.
        scaling: The size of everything, relative to the default.
        appearance: ``"light"`` or ``"dark"`` to keep one whatever the color
            mode of the app, ``"inherit"`` to follow it.
        panel_background: Whether panels such as cards are see-through.
        has_background: Whether the theme paints the background of the page.
        look: The look of the components: ``"radix"``, the look of Radix
            Themes; ``"ui-sdk"``, UI SDK's own look (``@ui-sdk/core/web.css``),
            themed by the other options through its ``--ui-*`` tokens; or
            ``"none"``, no look at all, for a design of the app's own. An app
            has one look: a theme inside a page takes the app's.
        slots: The style of the elements of every page by their slot, such
            as ``{"button": {"border_radius": "999px"}}``: over a
            component's look, under the slots an element around it gives
            and its own style.
        background: The background of the page: one CSS color, or one for
            the light appearance and one for the dark, as a pair or as
            ``"light-dark(light, dark)"``. The scales of a color of the
            app's own are made against it.
        fonts: The font families of ``"body"``, ``"heading"`` and ``"code"``.
        tokens: Custom properties the theme sets on every page, such as
            ``{"--radius-2": "2px"}``: what is shown over the page, such as
            a menu or a dialog, has them too.
        shadows: ``"none"`` takes every shadow away, as a shadow that draws
            nothing, which stays valid in a list of shadows.
    """

    accent_color: LiteralAccentColor | str = "blue"
    gray_color: LiteralGrayColor | str = "auto"
    radius: LiteralRadius = "medium"
    scaling: LiteralScaling = "100%"
    appearance: LiteralAppearance = "inherit"
    panel_background: LiteralPanelBackground = "translucent"
    has_background: bool = True
    look: LiteralLook = "radix"
    # Left out of the hash, as a dict has none: two themes that differ only
    # in it hash the same, and are not equal.
    slots: Mapping[str, StyleProps] = dataclasses.field(
        default_factory=dict, hash=False
    )
    background: str | tuple[str, str] | None = None
    fonts: Mapping[LiteralFont, str] = dataclasses.field(
        default_factory=dict, hash=False
    )
    tokens: Mapping[str, str] = dataclasses.field(default_factory=dict, hash=False)
    shadows: Literal["none"] | None = None

    def __post_init__(self):
        """Check every option, so that a mistake stops the app where it is made.

        Raises:
            ThemeError: If an option has a value it does not take.
            StyleError: If a slot is no element's, or its style does not
                compile.
        """
        for option in OPTIONS:
            if option in _COLOR_OPTIONS:
                _check_color("rx.ui.Theme", option, getattr(self, option))
            else:
                _check("rx.ui.Theme", option, getattr(self, option))
        _check_flag("rx.ui.Theme", "has_background", self.has_background)
        self.backgrounds()
        _check_names("rx.ui.Theme", "fonts", self.fonts, get_args(LiteralFont))
        for key, value in self.tokens.items():
            if key.__class__ is not str or not key.startswith("--"):
                msg = (
                    f"rx.ui.Theme: tokens are custom properties, whose names "
                    f'start with "--", not {key!r}.'
                )
                raise ThemeError(msg)
            if value.__class__ is not str:
                msg = f"rx.ui.Theme: token {key} must be a string, not {value!r}."
                raise ThemeError(msg)
        if self.shadows is not None and self.shadows != "none":
            msg = (
                f'rx.ui.Theme: shadows takes "none" to take every shadow away, '
                f"not {self.shadows!r}."
            )
            raise ThemeError(msg)
        if self.look.__class__ is not str or self.look not in LOOKS:
            shown = f'"{self.look}"' if isinstance(self.look, str) else repr(self.look)
            suggestion = suggest(self.look, LOOKS) if isinstance(self.look, str) else ""
            choices = ", ".join(f'"{look}"' for look in LOOKS)
            msg = f"rx.ui.Theme: unknown look {shown}.{suggestion} The values are {choices}."
            raise ThemeError(msg)
        if self.slots:
            # The components, which name the slots, import this module.
            from reflex_components_ui.base import check_slots

            check_slots("rx.ui.Theme", self.slots)

    def backgrounds(self) -> tuple[str, str] | None:
        """Read the background of each appearance.

        Returns:
            The light background and the dark one, or None when the theme
            keeps those of Radix Themes.

        Raises:
            ThemeError: If the background is not a CSS color, or one of each.
        """
        value = self.background
        if value is None:
            return None
        if isinstance(value, str) and (pair := _LIGHT_DARK.fullmatch(value.strip())):
            value = _split_pair(pair[1])
        pair = (value, value) if isinstance(value, str) else value
        if not isinstance(pair, tuple) or len(pair) != 2:
            msg = (
                "rx.ui.Theme: background is a CSS color, or a pair of them for "
                f"the light and the dark appearance, not {value!r}."
            )
            raise ThemeError(msg)
        for color in pair:
            try:
                _palette.parse(color)
            except (_palette.PaletteError, AttributeError) as error:
                msg = f"rx.ui.Theme: background {color!r} cannot be used: {error}"
                raise ThemeError(msg) from None
        return pair


@dataclasses.dataclass(frozen=True, slots=True)
class ThemeStyles:
    """What an element needs to carry a theme.

    Attributes:
        classes: The expression of the class names of the theme.
        imports: The module, the export and the local name of everything the
            expression and the declarations name.
        declarations: The module-level statements the expression relies on.
        vars: The Vars the expression reads, for the state they subscribe to.
    """

    classes: str
    imports: tuple[tuple[str, str, str | None], ...]
    declarations: tuple[str, ...] = ()
    vars: tuple[Var, ...] = ()

    def import_dict(self) -> ImportDict:
        """Get the imports in the form a component returns them.

        Returns:
            The exports to import from each module of the javascript package.
        """
        modules: dict[str, list[ImportVar]] = {}
        for module, export, alias in self.imports:
            modules.setdefault(f"$/{WEB_DIR}/{module}", []).append(
                ImportVar(tag=export, alias=alias)
            )
        return dict(modules)


class _Builder:
    """Collects the themes of one element.

    Attributes:
        name: What the options were given to, which starts an error message.
        refs: The compiled styles of the element so far, the last one winning.
        imports: What the styles and the declarations name.
        declarations: The module-level statements the styles rely on.
        vars: The Vars the styles read.
    """

    __slots__ = ("declarations", "imports", "name", "refs", "vars")

    def __init__(self, name: str):
        """Start with nothing.

        Args:
            name: What the options were given to.
        """
        self.name = name
        self.refs: list[str] = []
        self.imports: set[tuple[str, str, str | None]] = set()
        self.declarations: list[str] = []
        self.vars: list[Var] = []

    def add(self, theme: tuple[str, str], alias: str | None = None) -> str:
        """Import a StyleX theme.

        Args:
            theme: The module and the export.
            alias: The local name, when it is not the export.

        Returns:
            The local name.
        """
        self.imports.add((*theme, alias))
        return alias or theme[1]

    def bound(self, value: Var) -> str:
        """Read an option from state.

        Args:
            value: The Var the option is bound to.

        Returns:
            The expression of its value.
        """
        self.vars.append(value)
        return str(value)

    def lookup(
        self, map_name: str, themes: Mapping[str, tuple[str, str]], value: Var
    ) -> str:
        """Choose among every theme of an option where the page runs.

        Args:
            map_name: The name of the module-level map of the themes.
            themes: The theme of each value: every one of them is imported.
            value: The Var that holds the value.

        Returns:
            The expression of the chosen theme.
        """
        entries = ", ".join([
            f"{json.dumps(key)}: {self.add(theme)}" for key, theme in themes.items()
        ])
        self.declarations.append(
            f"const {map_name} = {{ __proto__: null, {entries} }};"
        )
        return f"{map_name}[{self.bound(value)}]"

    def pick(
        self,
        option: str,
        value: Any,
        themes: Mapping[str, tuple[str, str]],
        map_name: str,
    ) -> None:
        """Apply the theme of one option.

        Args:
            option: The option.
            value: Its value: None when it is inherited, or a Var.
            themes: The theme of each value.
            map_name: The name of the map a Var is looked up in.
        """
        if value is None:
            return
        if isinstance(value, Var):
            self.refs.append(self.lookup(map_name, themes, value))
        else:
            _check(self.name, option, value)
            self.refs.append(self.add(themes[value]))

    def call(self, refs: Sequence[str]) -> str:
        """Write the call that joins the class names of compiled styles.

        Args:
            refs: The compiled styles, the last one winning a property.

        Returns:
            The expression of their class names.
        """
        return f"{self.add(_CLASS_NAME, _CLASS_NAME_ALIAS)}({', '.join(refs)})"

    def finish(self, classes: str) -> ThemeStyles:
        """Wrap up what was collected.

        The class names of themes that are all known when the app is compiled
        are joined once, when the module loads, and not at every render.

        Args:
            classes: The expression of the class names of the element.

        Returns:
            What the element needs.
        """
        declarations = self.declarations
        if not self.vars:
            digest = hashlib.sha256(classes.encode()).hexdigest()[:10]
            name = f"{_CONSTANT}_{digest}"
            declarations = [*declarations, f"const {name} = {classes};"]
            classes = name
        return ThemeStyles(
            classes=classes,
            imports=tuple(sorted(self.imports, key=operator.itemgetter(0, 1))),
            declarations=tuple(declarations),
            vars=tuple(self.vars),
        )


def literal_option(value: Any) -> Any:
    """Read a Var that holds a constant as the constant.

    Args:
        value: The value of an option.

    Returns:
        The constant, or the value as given.
    """
    if isinstance(value, LiteralVar) and value._get_all_var_data() is None:
        return value._var_value
    return value


def _matching_gray(
    builder: _Builder, accent_color: Any, app_theme: Theme | None
) -> str | None:
    """Find the gray that matches the accent color of an element.

    Args:
        builder: What collects the themes of the element.
        accent_color: The accent color of the element: None when it is
            inherited, or a Var.
        app_theme: The theme of the app, whose accent an element inherits.

    Returns:
        The expression of the gray, or None when no accent color is known.
    """
    matching = _radix_tokens.MATCHING_GRAY
    if isinstance(accent_color, Var):
        return builder.lookup(
            _MATCHING_GRAY_MAP,
            {
                accent: _radix_tokens.GRAY_THEMES[gray]
                for accent, gray in matching.items()
            },
            accent_color,
        )
    if accent_color is None:
        if app_theme is None:
            return None
        accent_color = app_theme.accent_color
    return builder.add(_radix_tokens.GRAY_THEMES[auto_gray(accent_color)])


def theme_styles(
    name: str,
    *,
    accent_color: Any = None,
    gray_color: Any = None,
    radius: Any = None,
    scaling: Any = None,
    appearance: Any = None,
    panel_background: Any = None,
    has_background: Any = None,
    app_theme: Theme | None = None,
    style: str | None = None,
    own_colors: bool = False,
) -> ThemeStyles:
    """Work out the StyleX themes of a theme element.

    An option that is None is inherited: the element sets nothing for it.
    A literal option imports the one theme it names. An option bound to state
    imports every theme it could name and chooses among them where the page
    runs.

    An accent color without a gray color keeps the gray around the element,
    as in Radix Themes. The cascade does not tell an element what it inherits,
    so two things are resolved against the theme of the app, which is what a
    theme inherits unless another one stands between them:

    - ``gray_color="auto"`` without an accent color is the gray that matches
      the accent of the app.
    - A gray color without an accent color names the gray accent again when
      the accent of the app is gray: that accent is the gray of the element
      it was declared on.

    Args:
        name: What the options were given to, which starts an error message.
        accent_color: The accent color.
        gray_color: The gray color.
        radius: The radius.
        scaling: The scaling.
        appearance: The appearance.
        panel_background: The panel background.
        has_background: Whether the element paints the background of the
            theme. None paints it when the element sets an appearance.
        app_theme: The theme of the app.
        style: The compiled style of the element itself, which wins over
            what a theme element sets, such as its text color.
        own_colors: Whether the accent and the gray may be colors of the
            app's own, as the theme of the app's may: their scales are then
            set as custom properties by `theme_properties`, not as themes.

    Returns:
        What the element needs to carry the theme.

    Raises:
        ThemeError: If an option has a value it does not take.
    """
    tokens = _radix_tokens
    builder = _Builder(name)
    accent_color = literal_option(accent_color)
    gray_color = literal_option(gray_color)
    appearance = literal_option(appearance)
    has_background = literal_option(has_background)

    for scope in tokens.SCOPE_THEMES:
        builder.refs.append(builder.add(scope))
    builder.refs.append(builder.add(tokens.FOCUS_THEME))

    check_color = _check_color if own_colors else _check
    if gray_color is not None and not isinstance(gray_color, Var):
        check_color(name, "gray_color", gray_color)
    if accent_color is None:
        if gray_color is not None and app_theme and app_theme.accent_color == "gray":
            accent_color = "gray"
    elif not isinstance(accent_color, Var):
        check_color(name, "accent_color", accent_color)

    # A color of the app's own is no theme: its scale is set as custom
    # properties of the element, by `theme_properties`.
    if not is_custom("accent_color", accent_color):
        builder.pick("accent_color", accent_color, tokens.ACCENT_THEMES, _ACCENT_MAP)
    if gray_color.__class__ is str and gray_color == "auto":
        matching = _matching_gray(builder, accent_color, app_theme)
        if matching is None:
            msg = (
                f'{name}: gray_color "auto" is the gray that matches an '
                "accent color. Give accent_color too, or name the gray."
            )
            raise ThemeError(msg)
        builder.refs.append(matching)
    elif isinstance(gray_color, Var):
        # "auto" is no gray of the map: it is the one that matches the accent.
        matching = _matching_gray(builder, accent_color, app_theme)
        chosen = builder.lookup(_GRAY_MAP, tokens.GRAY_THEMES, gray_color)
        builder.refs.append(
            chosen
            if matching is None
            else f'({gray_color!s} === "auto" ? {matching} : {chosen})'
        )
    elif not is_custom("gray_color", gray_color):
        builder.pick("gray_color", gray_color, tokens.GRAY_THEMES, _GRAY_MAP)
    builder.pick("radius", radius, tokens.RADIUS_THEMES, _RADIUS_MAP)
    builder.pick("scaling", scaling, tokens.SCALING_THEMES, _SCALING_MAP)
    builder.pick(
        "panel_background",
        panel_background,
        tokens.PANEL_BACKGROUND_THEMES,
        _PANEL_MAP,
    )

    module, export, _ = tokens.THEME_STYLES
    styles = builder.add((module, export), _THEME_STYLES)
    builder.refs.append(f"{styles}.root")
    background = f"{styles}.background"
    if isinstance(appearance, Var):
        bound = builder.bound(appearance)
        own_appearance = f'({bound}) !== "inherit"'
        appearance_ref = f"{styles}[{bound}]"
    else:
        if appearance is not None:
            _check(name, "appearance", appearance)
        own_appearance = appearance is not None and appearance != "inherit"
        appearance_ref = f"{styles}.{appearance}" if own_appearance else None
    if isinstance(has_background, Var):
        builder.refs.append(f"({builder.bound(has_background)}) && {background}")
    elif has_background is None:
        # As in Radix Themes, a theme with an appearance of its own paints its
        # background unless it is told not to.
        if own_appearance.__class__ is str:
            builder.refs.append(f"{own_appearance} && {background}")
        elif own_appearance:
            builder.refs.append(background)
    else:
        _check_flag(name, "has_background", has_background)
        if has_background:
            builder.refs.append(background)
    if appearance_ref is not None:
        builder.refs.append(appearance_ref)
    if style is not None:
        builder.refs.append(style)
    return builder.finish(f'"{THEME_CLASS} " + {builder.call(builder.refs)}')


def look_theme_styles(name: str, style: str | None) -> ThemeStyles:
    """Work out what a theme element needs under a look other than Radix's.

    No theme of Radix Themes: under UI SDK's look the element's own style
    sets UI SDK's tokens, and under no look there is nothing to set.

    Args:
        name: What the options were given to.
        style: The compiled style of the element itself.

    Returns:
        The class of every theme element, and the element's own style.
    """
    if style is None:
        return ThemeStyles(classes=json.dumps(THEME_CLASS), imports=())
    builder = _Builder(name)
    builder.refs.append(style)
    return builder.finish(f'"{THEME_CLASS} " + {builder.call(builder.refs)}')


# The custom properties of each font of a theme, and those of UI SDK's look.
_FONTS: dict[str, tuple[str, str | None]] = {
    "body": ("--default-font-family", "--ui-font-sans"),
    "heading": ("--heading-font-family", None),
    "code": ("--code-font-family", "--ui-font-mono"),
}


def light_dark(light: str, dark: str) -> str:
    """Write a value for each appearance.

    Args:
        light: The value in the light appearance.
        dark: The one in the dark appearance.

    Returns:
        The value, as ``light-dark()`` where the two differ.
    """
    return light if light == dark else f"light-dark({light}, {dark})"


@functools.cache
def palettes(
    color: str, gray: bool, backgrounds: tuple[str, str] | None
) -> tuple[_palette.Palette, _palette.Palette]:
    """Make the scales of a color of an app's own, for both appearances.

    Args:
        color: The color.
        gray: Whether the scale is a gray, rather than an accent.
        backgrounds: The background of each appearance, or None for those of
            Radix Themes.

    Returns:
        The light scale and the dark one.
    """
    source = _palette.parse(color)
    make = _palette.gray_palette if gray else _palette.accent_palette
    pair = backgrounds or _palette.BACKGROUNDS
    light, dark = (
        make(source, _palette.parse(background), index == 1)
        for index, background in enumerate(pair)
    )
    return light, dark


def scale_properties(
    prefix: str, light: _palette.Palette, dark: _palette.Palette
) -> dict[str, str]:
    """Write a scale as the custom properties of Radix Themes' accent or gray.

    Args:
        prefix: ``accent`` or ``gray``.
        light: The light scale.
        dark: The dark scale.

    Returns:
        The value of each custom property, light and dark.
    """
    properties = {
        f"--{prefix}-{step}": light_dark(first, second)
        for step, first, second in zip(
            range(1, 13), light.steps, dark.steps, strict=True
        )
    }
    properties |= {
        f"--{prefix}-a{step}": light_dark(first, second)
        for step, first, second in zip(
            range(1, 13), light.alpha, dark.alpha, strict=True
        )
    }
    properties |= {
        f"--{prefix}-contrast": light_dark(light.contrast, dark.contrast),
        f"--{prefix}-surface": light_dark(light.surface, dark.surface),
        f"--{prefix}-indicator": f"var(--{prefix}-9)",
        f"--{prefix}-track": f"var(--{prefix}-9)",
    }
    return properties


def theme_properties(theme: Theme, look: str) -> dict[str, str]:
    """Get the custom properties the theme of an app sets beside its themes.

    Args:
        theme: The theme of the app.
        look: The look of the app.

    Returns:
        Under Radix's look, the scales of a color of the app's own; under
        every look, the background, the fonts, no shadows when there are
        none, and the tokens, which win over the rest. Under another look
        than Radix's, the font of the body is the element's font too.
    """
    properties: dict[str, str] = {}
    backgrounds = theme.backgrounds()
    if look == "radix":
        for option, prefix in (("accent_color", "accent"), ("gray_color", "gray")):
            color = getattr(theme, option)
            if is_custom(option, color):
                properties |= scale_properties(
                    prefix, *palettes(color, prefix == "gray", backgrounds)
                )
    if backgrounds is not None:
        background = light_dark(*backgrounds)
        properties["--color-background"] = background
        if look == "ui-sdk":
            properties["--ui-background"] = background
    for font, family in theme.fonts.items():
        radix, ui_sdk = _FONTS[font]
        properties[radix] = family
        if look == "ui-sdk" and ui_sdk is not None:
            properties[ui_sdk] = family
    if look != "radix" and "body" in theme.fonts:
        # Radix's theme sets the font of the page from its token; under
        # another look no stylesheet does, UI SDK's included.
        properties["font_family"] = theme.fonts["body"]
    if theme.shadows == "none":
        properties |= dict.fromkeys(_radix_tokens.VAR_GROUPS["shadow"][1], NO_SHADOW)
        if look == "ui-sdk":
            properties["--ui-shadow"] = NO_SHADOW
    return properties | dict(theme.tokens)


def app_theme_styles(theme: Theme, style: str | None = None) -> ThemeStyles:
    """Work out the StyleX themes of the element that wraps an app.

    Args:
        theme: The theme of the app.
        style: The compiled style of the element itself.

    Returns:
        What the element needs: every option is set, so that nothing depends
        on what is around the app.
    """
    options = {
        option: getattr(theme, option) for option in (*OPTIONS, "has_background")
    }
    return theme_styles("rx.ui.Theme", **options, style=style, own_colors=True)


def color_scheme_styles(name: str, color_scheme: Any) -> ThemeStyles:
    """Work out the StyleX themes of a component with a color of its own.

    The accent, and the focus colors that follow it. A gray component keeps
    the focus colors of the theme, as it does in Radix Themes. A color bound
    to state imports every accent: their class names are joined once, in a
    table the element indexes.

    Args:
        name: The display name of the component, which starts an error message.
        color_scheme: The accent color of the component, or a Var holding it.

    Returns:
        What the element needs.

    Raises:
        ThemeError: If the color is not an accent color.
    """
    tokens = _radix_tokens
    builder = _Builder(name)
    color_scheme = literal_option(color_scheme)

    def themes(accent: str) -> list[str]:
        """Import the themes of one accent.

        Args:
            accent: The accent color.

        Returns:
            The compiled styles of the accent.
        """
        refs = [builder.add(tokens.ACCENT_THEMES[accent])]
        if accent != "gray":
            refs.append(builder.add(tokens.FOCUS_THEME))
        return refs

    if isinstance(color_scheme, Var):
        entries = ", ".join([
            f"{json.dumps(accent)}: {builder.call(themes(accent))}"
            for accent in tokens.ACCENT_THEMES
        ])
        builder.declarations.append(
            f"const {_COLOR_SCHEME_MAP} = {{ __proto__: null, {entries} }};"
        )
        return builder.finish(f"{_COLOR_SCHEME_MAP}[{builder.bound(color_scheme)}]")
    _check(name, "color_scheme", color_scheme, "accent_color")
    return builder.finish(builder.call(themes(color_scheme)))


def radius_styles(name: str, radius: Any) -> ThemeStyles:
    """Work out the StyleX themes of a component with a radius of its own.

    The radius, and the steps of the radius scale, which read it on the
    element they are declared on. A radius bound to state imports the five
    of them: their class names are joined once, in a table the element
    indexes.

    Args:
        name: The display name of the component, which starts an error message.
        radius: The radius of the component, or a Var holding it.

    Returns:
        What the element needs.

    Raises:
        ThemeError: If the radius is not one a theme takes.
    """
    tokens = _radix_tokens
    builder = _Builder(name)
    radius = literal_option(radius)
    scope = builder.add(_RADIUS_SCOPE)
    if isinstance(radius, Var):
        entries = ", ".join([
            f"{json.dumps(value)}: {builder.call([scope, builder.add(theme)])}"
            for value, theme in tokens.RADIUS_THEMES.items()
        ])
        builder.declarations.append(
            f"const {_ELEMENT_RADIUS_MAP} = {{ __proto__: null, {entries} }};"
        )
        return builder.finish(f"{_ELEMENT_RADIUS_MAP}[{builder.bound(radius)}]")
    _check(name, "radius", radius)
    return builder.finish(
        builder.call([scope, builder.add(tokens.RADIUS_THEMES[radius])])
    )


# The name the theme panel reads the class names of every theme from.
_PANEL_TABLES = "reflexUIThemePanel"


def theme_panel_tables() -> ThemeStyles:
    """Work out the class names of every value of every option of a theme.

    The theme panel swaps them on a theme element while the page runs, so it
    imports every theme an option could name: the 26 accents among them.

    Returns:
        The declaration of the tables, by option and value, and the name the
        panel reads them from as its classes.
    """
    tokens = _radix_tokens
    builder = _Builder("rx.ui.theme_panel")

    def table(entries: Mapping[str, Sequence[str]]) -> str:
        """Write a table of the class names of each value.

        Args:
            entries: The compiled styles of each value.

        Returns:
            The object literal.
        """
        return (
            "{ __proto__: null, "
            + ", ".join([
                f"{json.dumps(value)}: {builder.call(refs)}"
                for value, refs in entries.items()
            ])
            + " }"
        )

    def themes(values: Mapping[str, tuple[str, str]]) -> str:
        """Write the table of the themes of one option.

        Args:
            values: The theme of each value.

        Returns:
            The object literal.
        """
        return table({value: [builder.add(theme)] for value, theme in values.items()})

    module, export, _ = tokens.THEME_STYLES
    styles = builder.add((module, export), _THEME_STYLES)
    default = Theme()
    defaults = {
        "accentColor": default.accent_color,
        "grayColor": default.gray_color,
        "radius": default.radius,
        "scaling": default.scaling,
        "panelBackground": default.panel_background,
        "appearance": default.appearance,
    }
    tables = {
        "accentColor": themes(tokens.ACCENT_THEMES),
        "grayColor": themes(tokens.GRAY_THEMES),
        "radius": themes(tokens.RADIUS_THEMES),
        "scaling": themes(tokens.SCALING_THEMES),
        "panelBackground": themes(tokens.PANEL_BACKGROUND_THEMES),
        "appearance": table({
            appearance: [f"{styles}.{appearance}"] for appearance in ("light", "dark")
        }),
        "matching": json.dumps(tokens.MATCHING_GRAY),
        "defaults": json.dumps(defaults),
    }
    entries = ", ".join([f"{name}: {value}" for name, value in tables.items()])
    builder.declarations.append(f"const {_PANEL_TABLES} = {{ {entries} }};")
    return ThemeStyles(
        classes=_PANEL_TABLES,
        imports=tuple(sorted(builder.imports, key=operator.itemgetter(0, 1))),
        declarations=tuple(builder.declarations),
    )
