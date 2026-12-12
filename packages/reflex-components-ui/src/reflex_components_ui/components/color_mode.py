"""The controls of the color mode: an icon, a button and a switch that toggle it.

They drive the color mode provider every Reflex app has, as the ones of
``rx.color_mode`` do, and need no script of their own.
"""

from __future__ import annotations

from typing import Any, Literal, get_args

from reflex_base.components.component import BaseComponent, Component, field
from reflex_base.style import (
    LIGHT_COLOR_MODE,
    color_mode,
    resolved_color_mode,
    set_color_mode,
    toggle_color_mode,
)
from reflex_base.vars.base import Var
from reflex_base.vars.sequence import LiteralArrayVar
from reflex_components_core.core.cond import Cond, color_mode_cond, cond
from reflex_components_lucide.icon import Icon

from reflex_components_ui.components.dropdown_menu import dropdown_menu
from reflex_components_ui.components.icon_button import IconButton
from reflex_components_ui.components.switch import Switch

DEFAULT_LIGHT_ICON: Icon = Icon.create(tag="sun")
DEFAULT_DARK_ICON: Icon = Icon.create(tag="moon")


class ColorModeIcon(Cond):
    """Displays the current color mode as an icon."""

    @classmethod
    def create(
        cls,
        light_component: BaseComponent | None = None,
        dark_component: BaseComponent | None = None,
    ):
        """Create an icon component based on color_mode.

        Args:
            light_component: the component to display when color mode is default
            dark_component: the component to display when color mode is dark (non-default)

        Returns:
            The conditionally rendered component
        """
        return color_mode_cond(
            light=light_component or DEFAULT_LIGHT_ICON,
            dark=dark_component or DEFAULT_DARK_ICON,
        )


LiteralPosition = Literal["top-left", "top-right", "bottom-left", "bottom-right"]

POSITIONS: tuple[str, ...] = get_args(LiteralPosition)

# The positions that put the button against each edge of the viewport.
_EDGES: dict[str, tuple[str, ...]] = {
    edge: tuple(position for position in POSITIONS if edge in position.split("-"))
    for edge in ("top", "bottom", "left", "right")
}

# How far a placed button is from the edges it is against.
_OFFSET = "2rem"


def _place(props: dict[str, Any], position: str | Var | None) -> None:
    """Fix the button to a corner of the viewport, as the Radix one is.

    What the props already set wins.

    Args:
        props: The props of the button.
        position: A corner, a CSS ``position``, a position bound to state, or
            None to follow the flow of the document.
    """
    if isinstance(position, Var):
        props.setdefault(
            "position",
            cond(
                LiteralArrayVar.create(POSITIONS).contains(position), "fixed", position
            ),
        )
        for edge, positions in _EDGES.items():
            props.setdefault(
                edge,
                cond(LiteralArrayVar.create(positions).contains(position), _OFFSET, ""),
            )
    elif position in POSITIONS:
        props.setdefault("position", "fixed")
        for edge in position.split("-"):
            props.setdefault(edge, _OFFSET)
    elif position is not None:
        props["position"] = position


class _Button(IconButton):
    """The icon button a color mode button renders.

    It has none of the props of the color mode button, which its ``position``
    would otherwise take from the CSS property of that name.
    """

    @classmethod
    def _display_name(cls) -> str:
        """Get the name an app refers to the component by.

        Returns:
            ``rx.ui.color_mode.button``.
        """
        return "rx.ui.color_mode.button"


class ColorModeIconButton(IconButton):
    """Icon Button for toggling light / dark mode via toggle_color_mode."""

    position: LiteralPosition | Var[LiteralPosition] | None = field(
        doc="The position of the icon button. Follow document flow if None.",
        default=None,
        is_javascript_property=False,
    )

    allow_system: bool = field(
        doc='Allow picking the "system" value for the color mode.',
        default=False,
        is_javascript_property=False,
    )

    @classmethod
    def create(
        cls,
        **props,
    ) -> Component:
        """Create an icon button component that calls toggle_color_mode on click.

        Args:
            **props: The props to pass to the component.

        Returns:
            The button component.
        """
        _place(props, props.pop("position", None))
        allow_system = props.pop("allow_system", False)

        # An icon has no text to name the button by.
        props.setdefault(
            "aria_label", "Choose color mode" if allow_system else "Toggle color mode"
        )
        props.setdefault("background", "transparent")
        props.setdefault("color", "inherit")
        props.setdefault("z_index", "20")
        props.setdefault(":hover", {"cursor": "pointer"})

        if allow_system:

            def color_mode_item(_color_mode: Literal["light", "dark", "system"]):
                """Make the menu item that picks a color mode.

                Args:
                    _color_mode: The color mode.

                Returns:
                    The menu item.
                """
                return dropdown_menu.item(
                    _color_mode.title(), on_click=set_color_mode(_color_mode)
                )

            # On the button: Radix merges the props of its trigger into it.
            return dropdown_menu.root(
                dropdown_menu.trigger(_Button.create(ColorModeIcon.create(), **props)),
                dropdown_menu.content(
                    color_mode_item("light"),
                    color_mode_item("dark"),
                    color_mode_item("system"),
                ),
            )
        return _Button.create(
            ColorModeIcon.create(),
            on_click=toggle_color_mode,
            **props,
        )

    @classmethod
    def _display_name(cls) -> str:
        """Get the name an app refers to the component by.

        Returns:
            ``rx.ui.color_mode.button``.
        """
        return "rx.ui.color_mode.button"


class ColorModeSwitch(Switch):
    """Switch for toggling light / dark mode via toggle_color_mode."""

    @classmethod
    def create(cls, *children, **props) -> Component:
        """Create a switch component bound to color_mode.

        Args:
            *children: The children of the component.
            **props: The props to pass to the component.

        Returns:
            The switch component.
        """
        return super().create(
            *children,
            checked=resolved_color_mode != LIGHT_COLOR_MODE,
            on_change=toggle_color_mode,
            **props,
        )

    @classmethod
    def _display_name(cls) -> str:
        """Get the name an app refers to the component by.

        Returns:
            ``rx.ui.color_mode.switch``.
        """
        return "rx.ui.color_mode.switch"


class ColorModeNamespace(Var):
    """Namespace for color mode components."""

    icon = staticmethod(ColorModeIcon.create)
    button = staticmethod(ColorModeIconButton.create)
    switch = staticmethod(ColorModeSwitch.create)


color_mode = ColorModeNamespace(
    _js_expr=color_mode._js_expr,
    _var_type=color_mode._var_type,
    _var_data=color_mode._get_all_var_data(),
)
