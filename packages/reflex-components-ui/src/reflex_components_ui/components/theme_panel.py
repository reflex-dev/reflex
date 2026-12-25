"""The theme panel: a fixed card that changes the theme around it while the page runs.

It is made of rx.ui components and native radio buttons. A script swaps the
classes of the theme element around the panel, shows and hides it with the
`T` key and copies the theme as code. It is a development aid: it imports
every theme an option could name, which a page without it does not.
"""

from __future__ import annotations

import dataclasses
import json
from typing import Any, ClassVar, get_args

from reflex_base.components.component import Component, field
from reflex_base.components.tags import CommonTag
from reflex_base.plugins import get_plugin
from reflex_base.style import Style
from reflex_base.utils.imports import ImportDict
from reflex_base.vars.base import Var
from reflex_base.vars.function import FunctionStringVar
from reflex_components_core.el import elements

from reflex_components_ui import tokens
from reflex_components_ui.base import UIComponent, own_scope, scope_ids
from reflex_components_ui.components._script import listen, script
from reflex_components_ui.components.button import button
from reflex_components_ui.components.icon_button import IconButton
from reflex_components_ui.components.popover import popover
from reflex_components_ui.components.scroll_area import scroll_area
from reflex_components_ui.components.shortcuts import Shortcut
from reflex_components_ui.components.tooltip import tooltip
from reflex_components_ui.components.visually_hidden import VisuallyHidden
from reflex_components_ui.layout.box import box
from reflex_components_ui.layout.flex import flex
from reflex_components_ui.layout.grid import grid
from reflex_components_ui.layout.theme import ThemeElement
from reflex_components_ui.plugin import UIPlugin
from reflex_components_ui.style import ComponentStyles
from reflex_components_ui.styles.theme_panel import (
    CARD,
    CARD_INPUT,
    GLYPH,
    GRAY_SWATCH,
    SHORTCUT,
    SWATCH,
    SWATCH_INPUT,
    THEME_PANEL,
)
from reflex_components_ui.themes import (
    OPTIONS,
    LiteralRadius,
    LiteralScaling,
    Theme,
    auto_gray,
    theme_panel_tables,
)
from reflex_components_ui.typography.heading import heading
from reflex_components_ui.typography.text import Kbd, text

# The icons of the panel, as Radix Themes draws them.
_SUN = (
    "M7.5 0C7.77614 0 8 0.223858 8 0.5V2.5C8 2.77614 7.77614 3 7.5 3C7.22386 3 7 "
    "2.77614 7 2.5V0.5C7 0.223858 7.22386 0 7.5 0ZM2.1967 2.1967C2.39196 2.00144 "
    "2.70854 2.00144 2.90381 2.1967L4.31802 3.61091C4.51328 3.80617 4.51328 4.12276 "
    "4.31802 4.31802C4.12276 4.51328 3.80617 4.51328 3.61091 4.31802L2.1967 "
    "2.90381C2.00144 2.70854 2.00144 2.39196 2.1967 2.1967ZM0.5 7C0.223858 7 0 "
    "7.22386 0 7.5C0 7.77614 0.223858 8 0.5 8H2.5C2.77614 8 3 7.77614 3 7.5C3 "
    "7.22386 2.77614 7 2.5 7H0.5ZM2.1967 12.8033C2.00144 12.608 2.00144 12.2915 "
    "2.1967 12.0962L3.61091 10.682C3.80617 10.4867 4.12276 10.4867 4.31802 "
    "10.682C4.51328 10.8772 4.51328 11.1938 4.31802 11.3891L2.90381 12.8033C2.70854 "
    "12.9986 2.39196 12.9986 2.1967 12.8033ZM12.5 7C12.2239 7 12 7.22386 12 7.5C12 "
    "7.77614 12.2239 8 12.5 8H14.5C14.7761 8 15 7.77614 15 7.5C15 7.22386 14.7761 7 "
    "14.5 7H12.5ZM10.682 4.31802C10.4867 4.12276 10.4867 3.80617 10.682 "
    "3.61091L12.0962 2.1967C12.2915 2.00144 12.608 2.00144 12.8033 2.1967C12.9986 "
    "2.39196 12.9986 2.70854 12.8033 2.90381L11.3891 4.31802C11.1938 4.51328 10.8772 "
    "4.51328 10.682 4.31802ZM8 12.5C8 12.2239 7.77614 12 7.5 12C7.22386 12 7 12.2239 "
    "7 12.5V14.5C7 14.7761 7.22386 15 7.5 15C7.77614 15 8 14.7761 8 14.5V12.5ZM10.682 "
    "10.682C10.8772 10.4867 11.1938 10.4867 11.3891 10.682L12.8033 12.0962C12.9986 "
    "12.2915 12.9986 12.608 12.8033 12.8033C12.608 12.9986 12.2915 12.9986 12.0962 "
    "12.8033L10.682 11.3891C10.4867 11.1938 10.4867 10.8772 10.682 10.682ZM5.5 "
    "7.5C5.5 6.39543 6.39543 5.5 7.5 5.5C8.60457 5.5 9.5 6.39543 9.5 7.5C9.5 8.60457 "
    "8.60457 9.5 7.5 9.5C6.39543 9.5 5.5 8.60457 5.5 7.5ZM7.5 4.5C5.84315 4.5 4.5 "
    "5.84315 4.5 7.5C4.5 9.15685 5.84315 10.5 7.5 10.5C9.15685 10.5 10.5 9.15685 "
    "10.5 7.5C10.5 5.84315 9.15685 4.5 7.5 4.5Z"
)
_MOON = (
    "M2.89998 0.499976C2.89998 0.279062 2.72089 0.0999756 2.49998 0.0999756C2.27906 "
    "0.0999756 2.09998 0.279062 2.09998 0.499976V1.09998H1.49998C1.27906 1.09998 "
    "1.09998 1.27906 1.09998 1.49998C1.09998 1.72089 1.27906 1.89998 1.49998 "
    "1.89998H2.09998V2.49998C2.09998 2.72089 2.27906 2.89998 2.49998 "
    "2.89998C2.72089 2.89998 2.89998 2.72089 2.89998 2.49998V1.89998H3.49998C3.72089 "
    "1.89998 3.89998 1.72089 3.89998 1.49998C3.89998 1.27906 3.72089 1.09998 3.49998 "
    "1.09998H2.89998V0.499976ZM5.89998 3.49998C5.89998 3.27906 5.72089 3.09998 "
    "5.49998 3.09998C5.27906 3.09998 5.09998 3.27906 5.09998 "
    "3.49998V4.09998H4.49998C4.27906 4.09998 4.09998 4.27906 4.09998 4.49998C4.09998 "
    "4.72089 4.27906 4.89998 4.49998 4.89998H5.09998V5.49998C5.09998 5.72089 5.27906 "
    "5.89998 5.49998 5.89998C5.72089 5.89998 5.89998 5.72089 5.89998 "
    "5.49998V4.89998H6.49998C6.72089 4.89998 6.89998 4.72089 6.89998 4.49998C6.89998 "
    "4.27906 6.72089 4.09998 6.49998 4.09998H5.89998V3.49998ZM1.89998 "
    "6.49998C1.89998 6.27906 1.72089 6.09998 1.49998 6.09998C1.27906 6.09998 1.09998 "
    "6.27906 1.09998 6.49998V7.09998H0.499976C0.279062 7.09998 0.0999756 7.27906 "
    "0.0999756 7.49998C0.0999756 7.72089 0.279062 7.89998 0.499976 "
    "7.89998H1.09998V8.49998C1.09998 8.72089 1.27906 8.89997 1.49998 "
    "8.89997C1.72089 8.89997 1.89998 8.72089 1.89998 8.49998V7.89998H2.49998C2.72089 "
    "7.89998 2.89998 7.72089 2.89998 7.49998C2.89998 7.27906 2.72089 7.09998 2.49998 "
    "7.09998H1.89998V6.49998ZM8.54406 0.98184L8.24618 0.941586C8.03275 0.917676 "
    "7.90692 1.1655 8.02936 1.34194C8.17013 1.54479 8.29981 1.75592 8.41754 "
    "1.97445C8.91878 2.90485 9.20322 3.96932 9.20322 5.10022C9.20322 8.37201 6.82247 "
    "11.0878 3.69887 11.6097C3.45736 11.65 3.20988 11.6772 2.96008 11.6906C2.74563 "
    "11.702 2.62729 11.9535 2.77721 12.1072C2.84551 12.1773 2.91535 12.2458 2.98667 "
    "12.3128L3.05883 12.3795L3.31883 12.6045L3.50684 12.7532L3.62796 12.8433L3.81491 "
    "12.9742L3.99079 13.089C4.11175 13.1651 4.23536 13.2375 4.36157 13.3059L4.62496 "
    "13.4412L4.88553 13.5607L5.18837 13.6828L5.43169 13.7686C5.56564 13.8128 5.70149 "
    "13.8529 5.83857 13.8885C5.94262 13.9155 6.04767 13.9401 6.15405 13.9622C6.27993 "
    "13.9883 6.40713 14.0109 6.53544 14.0298L6.85241 14.0685L7.11934 14.0892C7.24637 "
    "14.0965 7.37436 14.1002 7.50322 14.1002C11.1483 14.1002 14.1032 11.1453 14.1032 "
    "7.50023C14.1032 7.25044 14.0893 7.00389 14.0623 6.76131L14.0255 6.48407C13.991 "
    "6.26083 13.9453 6.04129 13.8891 5.82642C13.8213 5.56709 13.7382 5.31398 13.6409 "
    "5.06881L13.5279 4.80132L13.4507 4.63542L13.3766 4.48666C13.2178 4.17773 13.0353 "
    "3.88295 12.8312 3.60423L12.6782 3.40352L12.4793 3.16432L12.3157 2.98361L12.1961 "
    "2.85951L12.0355 2.70246L11.8134 2.50184L11.4925 2.24191L11.2483 2.06498L10.9562 "
    "1.87446L10.6346 1.68894L10.3073 1.52378L10.1938 1.47176L9.95488 1.3706L9.67791 "
    "1.2669L9.42566 1.1846L9.10075 1.09489L8.83599 1.03486L8.54406 0.98184ZM10.4032 "
    "5.30023C10.4032 4.27588 10.2002 3.29829 9.83244 2.40604C11.7623 3.28995 13.1032 "
    "5.23862 13.1032 7.50023C13.1032 10.593 10.596 13.1002 7.50322 13.1002C6.63646 "
    "13.1002 5.81597 12.9036 5.08355 12.5522C6.5419 12.0941 7.81081 11.2082 8.74322 "
    "10.0416C8.87963 10.2284 9.10028 10.3497 9.34928 10.3497C9.76349 10.3497 10.0993 "
    "10.0139 10.0993 9.59971C10.0993 9.24256 9.84965 8.94373 9.51535 8.86816C9.57741 "
    "8.75165 9.63653 8.63334 9.6926 8.51332C9.88358 8.63163 10.1088 8.69993 10.35 "
    "8.69993C11.0403 8.69993 11.6 8.14028 11.6 7.44993C11.6 6.75976 11.0406 6.20024 "
    "10.3505 6.19993C10.3853 5.90487 10.4032 5.60464 10.4032 5.30023Z"
)
_INFO = (
    "M7.49991 0.876892C3.84222 0.876892 0.877075 3.84204 0.877075 7.49972C0.877075 "
    "11.1574 3.84222 14.1226 7.49991 14.1226C11.1576 14.1226 14.1227 11.1574 14.1227 "
    "7.49972C14.1227 3.84204 11.1576 0.876892 7.49991 0.876892ZM1.82707 "
    "7.49972C1.82707 4.36671 4.36689 1.82689 7.49991 1.82689C10.6329 1.82689 13.1727 "
    "4.36671 13.1727 7.49972C13.1727 10.6327 10.6329 13.1726 7.49991 "
    "13.1726C4.36689 13.1726 1.82707 10.6327 1.82707 7.49972ZM8.24992 "
    "4.49999C8.24992 4.9142 7.91413 5.24999 7.49992 5.24999C7.08571 5.24999 6.74992 "
    "4.9142 6.74992 4.49999C6.74992 4.08577 7.08571 3.74999 7.49992 "
    "3.74999C7.91413 3.74999 8.24992 4.08577 8.24992 4.49999ZM6.00003 "
    "5.99999H6.50003H7.50003C7.77618 5.99999 8.00003 6.22384 8.00003 "
    "6.49999V9.99999H8.50003H9.00003V11H8.50003H7.50003H6.50003H6.00003V9.99999H6."
    "50003H7.00003V6.99999H6.50003H6.00003V5.99999Z"
)
_CIRCLE = (
    "M0.877075 7.49988C0.877075 3.84219 3.84222 0.877045 7.49991 0.877045C11.1576 "
    "0.877045 14.1227 3.84219 14.1227 7.49988C14.1227 11.1575 11.1576 14.1227 "
    "7.49991 14.1227C3.84222 14.1227 0.877075 11.1575 0.877075 7.49988ZM7.49991 "
    "1.82704C4.36689 1.82704 1.82708 4.36686 1.82708 7.49988C1.82708 10.6329 4.36689 "
    "13.1727 7.49991 13.1727C10.6329 13.1727 13.1727 10.6329 13.1727 7.49988C13.1727 "
    "4.36686 10.6329 1.82704 7.49991 1.82704Z"
)
# The arcs of the translucent panel, each a little more opaque than the last.
_ARCS = (
    (
        ".05",
        (
            "M6.78296 13.376C8.73904 9.95284 8.73904 5.04719 6.78296 1.62405L7.21708 "
            "1.37598C9.261 4.95283 9.261 10.0472 7.21708 13.624L6.78296 13.376Z"
        ),
    ),
    (
        ".1",
        (
            "M7.28204 13.4775C9.23929 9.99523 9.23929 5.00475 7.28204 1.52248L7.71791 "
            "1.2775C9.76067 4.9119 9.76067 10.0881 7.71791 13.7225L7.28204 13.4775Z"
        ),
    ),
    (
        ".15",
        (
            "M7.82098 13.5064C9.72502 9.99523 9.72636 5.01411 7.82492 1.50084L8.26465 "
            "1.26285C10.2465 4.92466 10.2451 10.085 8.26052 13.7448L7.82098 13.5064Z"
        ),
    ),
    (
        ".2",
        (
            "M8.41284 13.429C10.1952 9.92842 10.1957 5.07537 8.41435 1.57402L8.85999 "
            "1.34729C10.7139 4.99113 10.7133 10.0128 8.85841 13.6559L8.41284 13.429Z"
        ),
    ),
    (
        ".25",
        (
            "M9.02441 13.2956C10.6567 9.8379 10.6586 5.17715 9.03005 1.71656L9.48245 "
            "1.50366C11.1745 5.09919 11.1726 9.91629 9.47657 13.5091L9.02441 13.2956Z"
        ),
    ),
    (
        ".3",
        (
            "M9.66809 13.0655C11.1097 9.69572 11.1107 5.3121 9.67088 1.94095L10.1307 "
            "1.74457C11.6241 5.24121 11.6231 9.76683 10.1278 13.2622L9.66809 13.0655Z"
        ),
    ),
    (
        ".35",
        (
            "M10.331 12.7456C11.5551 9.52073 11.5564 5.49103 10.3347 2.26444L10.8024 "
            "2.0874C12.0672 5.42815 12.0659 9.58394 10.7985 12.9231L10.331 12.7456Z"
        ),
    ),
    (
        ".4",
        (
            "M11.0155 12.2986C11.9938 9.29744 11.9948 5.71296 11.0184 2.71067L11.4939 "
            "2.55603C12.503 5.6589 12.502 9.35178 11.4909 12.4535L11.0155 12.2986Z"
        ),
    ),
    (
        ".45",
        (
            "M11.7214 11.668C12.4254 9.01303 12.4262 5.99691 11.7237 3.34116L12.2071 "
            "3.21329C12.9318 5.95292 12.931 9.05728 12.2047 11.7961L11.7214 11.668Z"
        ),
    ),
    (
        ".5",
        (
            "M12.4432 10.752C12.8524 8.63762 12.8523 6.36089 12.4429 4.2466L12.9338 "
            "4.15155C13.3553 6.32861 13.3554 8.66985 12.9341 10.847L12.4432 10.752Z"
        ),
    ),
)


# The accents in the order the panel of Radix Themes lists them, by hue.
_ACCENTS = (
    "gray",
    "gold",
    "bronze",
    "brown",
    "yellow",
    "amber",
    "orange",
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
    "lime",
    "mint",
    "sky",
)


def _title(word: str) -> str:
    """Capitalize a word, as the panel names a value.

    Args:
        word: The word.

    Returns:
        The word with its first letter in upper case.
    """
    return word[:1].upper() + word[1:]


def _nine(color: Any) -> str:
    """Name the ninth step of a color, as a swatch shows it.

    Args:
        color: The color.

    Returns:
        Its token: the gray of the theme for gray, which has no scale of its own.
    """
    return tokens.gray[9] if color == "gray" else tokens.scale(color)[9]


class _Choice(UIComponent, elements.Label):
    """What holds a radio button of the panel: a swatch or a card."""

    tag = "label"


class _Swatch(_Choice):
    """A round swatch of a color."""

    styles: ClassVar[ComponentStyles] = SWATCH


class _GraySwatch(_Choice):
    """A round swatch of a gray, which centers what it holds."""

    styles: ClassVar[ComponentStyles] = GRAY_SWATCH


class _Card(_Choice):
    """A card that shows what a value looks like."""

    styles: ClassVar[ComponentStyles] = CARD


class _Radio(UIComponent, elements.Input):
    """A radio button of the panel, over what holds it."""

    tag = "input"


class _SwatchRadio(_Radio):
    """The radio button of a swatch."""

    styles: ClassVar[ComponentStyles] = SWATCH_INPUT


class _CardRadio(_Radio):
    """The radio button of a card."""

    styles: ClassVar[ComponentStyles] = CARD_INPUT


class _Glyph(UIComponent, elements.Svg):
    """An icon of the panel."""

    tag = "svg"

    styles: ClassVar[ComponentStyles] = GLYPH

    def _post_init(self, *args, **kwargs):
        """Initialize the icon, drawn a pixel or two into the space around it.

        Args:
            *args: Args to initialize the component.
            **kwargs: Kwargs to initialize the component, ``inset`` among them.
        """
        self._inset = kwargs.pop("inset", None)
        super()._post_init(*args, **kwargs)


class _Shortcut(Kbd):
    """The key that shows and hides the panel, rendered as the button inside it."""

    def _post_init(self, *args, **kwargs):
        """Initialize the key, rendered as its only child, the button.

        Args:
            *args: Args to initialize the component.
            **kwargs: Kwargs to initialize the component.
        """
        super()._post_init(*args, **kwargs)
        self._as_child = True
        # The button has to stay the child: a compile would otherwise move
        # one bound to state into a component of its own.
        self._memoization_mode = dataclasses.replace(
            self._memoization_mode, recursive=False
        )


class _InfoButton(IconButton):
    """The button that explains the panel background, as Radix Themes draws it."""

    def add_style(self) -> Style:
        """Give the button the padding of a small ghost icon button of Radix Themes.

        Returns:
            The padding, over the one the icon button of Reflex adds.
        """
        return Style({"padding": tokens.space[1]})


def _glyph(
    *paths: tuple[str | None, str], inset: str | None = None, **props
) -> Component:
    """Draw an icon of 15 by 15 pixels.

    Args:
        *paths: The opacity, or None, and the outline of each path.
        inset: How many pixels the icon is drawn into the space around it.
        **props: The attributes of the icon.

    Returns:
        The icon.
    """
    return _Glyph.create(
        *(
            elements.svg.path(
                d=path,
                custom_attrs={
                    "fill": "currentColor",
                    "fillRule": "evenodd",
                    "clipRule": "evenodd",
                    **({} if opacity is None else {"opacity": opacity}),
                },
            )
            for opacity, path in paths
        ),
        width="15",
        height="15",
        view_box="0 0 15 15",
        xmlns="http://www.w3.org/2000/svg",
        inset=inset,
        **props,
    )


def _scoped(component: Component, **ids: str) -> Component:
    """Set props of an element from the id of the panel's scope.

    Args:
        component: The element.
        **ids: Each prop, and what follows the id in it.

    Returns:
        The element.
    """
    scope_ids(component, ids)
    return component


def _title_text(label: str, id_: str, **props) -> Component:
    """Create the title of a group of choices.

    Args:
        label: The title.
        id_: The id the group is labelled by.
        **props: The props of the text.

    Returns:
        The text.
    """
    title = text(label, as_="p", size="2", weight="medium", **props)
    # The id of the panel's scope: each panel a page renders has its own.
    scope_ids(title, {"id": f"-{id_}"})
    return title


def _group(title_id: str, *children: Component, columns: str) -> Component:
    """Lay the choices of an option out in a grid.

    Args:
        title_id: The id of the title of the option.
        *children: The choices.
        columns: How many there are in a row.

    Returns:
        The grid, labelled by the title.
    """
    group = grid(
        *children,
        columns=columns,
        spacing="2",
        margin_top=tokens.space[3],
        role="group",
    )
    scope_ids(group, {"aria-labelledby": f"-{title_id}"})
    return group


def _radio(
    kind: type[_Radio], name: str, value: str, checked: bool, **props
) -> Component:
    """Create the radio button of a value.

    Args:
        kind: The radio button of a swatch or of a card.
        name: The option, as the script names it.
        value: The value.
        checked: Whether the theme of the app has the value.
        **props: The other props of the radio button.

    Returns:
        The radio button, checked in the server render when the theme of the
        app has the value.
    """
    if checked:
        props["default_checked"] = True
    return kind.create(
        type="radio",
        name=name,
        # The script renames the groups of each panel, and reads the option
        # from its attribute.
        custom_attrs={
            "value": value,
            "data-rx-theme-option": name,
            **props.pop("custom_attrs", {}),
        },
        **props,
    )


def _named_swatch(name: str, value: str, checked: bool, title: str) -> Component:
    """Create the radio button of a swatch, under the tooltip that names it.

    A swatch shows only a color, and a tooltip describes what it is over
    without naming it: the radio button carries the tooltip's text as its
    name too, and the panel's script changes both as the theme does.

    Args:
        name: The option, as the script names it.
        value: The color.
        checked: Whether the theme of the app has the color.
        title: The name of the color.

    Returns:
        The tooltip around the radio button.
    """
    return tooltip(
        _radio(_SwatchRadio, name, value, checked, custom_attrs={"aria-label": title}),
        content=title,
    )


def _accents(theme: Theme, gray: str) -> Component:
    """Create the swatches of the accent colors.

    Args:
        theme: The theme the panel starts with.
        gray: The gray of that theme.

    Returns:
        The grid of the swatches.
    """
    # As in Radix Themes, every swatch names the gray while the accent is gray.
    suffix = (
        f" ({_title(gray)})" if theme.accent_color == "gray" and gray != "gray" else ""
    )
    return _group(
        "accent-color-title",
        *(
            _Swatch.create(
                _named_swatch(
                    "accentColor",
                    color,
                    color == theme.accent_color,
                    f"{_title(color)}{suffix}",
                ),
                background_color=_nine(color),
            )
            for color in _ACCENTS
        ),
        columns="10",
    )


def _grays(theme: Theme, matching: str) -> Component:
    """Create the swatches of the grays.

    Args:
        theme: The theme the panel starts with.
        matching: The gray that matches its accent, which "auto" shows.

    Returns:
        The grid of the swatches.
    """

    def swatch(gray: str) -> Component:
        """Create the swatch of one gray.

        Args:
            gray: The gray.

        Returns:
            The swatch.
        """
        shown = matching if gray == "auto" else gray
        style: dict[str, Any] = {"background_color": _nine(shown)}
        if gray == "gray":
            # The gray of the theme stands in for the pure gray: desaturated.
            style = {"background_color": tokens.gray[9], "filter": "saturate(0)"}
        return _GraySwatch.create(
            _named_swatch(
                "grayColor",
                gray,
                gray == theme.gray_color,
                f"{_title(gray)} ({_title(matching)})"
                if gray == "auto"
                else _title(gray),
            ),
            **style,
        )

    return _group(
        "gray-color-title",
        *(swatch(gray) for gray in OPTIONS["gray_color"]),
        columns="10",
    )


def _card_body(*children: Component, **props) -> Component:
    """Lay out what a card shows.

    Args:
        *children: What the card shows.
        **props: The props of the row.

    Returns:
        A centered row 32 pixels high.
    """
    return flex(*children, align="center", justify="center", height="32px", **props)


def _label(value: str) -> Component:
    """Name a value on a card.

    Args:
        value: The value.

    Returns:
        Its name, in small text.
    """
    return text(_title(value), as_="span", size="1", weight="medium")


def _appearances(theme: Theme) -> Component:
    """Create the cards of the appearances.

    Args:
        theme: The theme the panel starts with.

    Returns:
        The grid of the cards. Which one is checked depends on the page when
        the theme follows its color mode, and is shown once the page runs.
    """
    icons = {"light": _SUN, "dark": _MOON}
    return _group(
        "appearance-title",
        *(
            _Card.create(
                _radio(_CardRadio, "appearance", value, value == theme.appearance),
                _card_body(
                    _glyph((None, icons[value]), inset="1", fill="none"),
                    _label(value),
                    spacing="2",
                ),
            )
            for value in ("light", "dark")
        ),
        columns="2",
    )


def _radii(theme: Theme) -> Component:
    """Create the cards of the radii, each a corner of that radius.

    Args:
        theme: The theme the panel starts with.

    Returns:
        The grid of the cards, each named under it.
    """

    def card(value: LiteralRadius) -> Component:
        """Create the card of one radius.

        Args:
            value: The radius.

        Returns:
            The card and its name.
        """
        input_id = f"-radius-{value}"
        corner = ThemeElement.create(
            radius=value,
            margin=tokens.space[3],
            width="32px",
            height="32px",
            border_top_left_radius="80%" if value == "full" else tokens.radius[5],
            background_image=f"linear-gradient(to bottom right, {tokens.accent[3]}, {tokens.accent[4]})",
            border_top=f"2px solid {tokens.accent.a[8]}",
            border_left=f"2px solid {tokens.accent.a[8]}",
        )
        return flex(
            _Card.create(
                _scoped(
                    _radio(_CardRadio, "radius", value, value == theme.radius),
                    id=input_id,
                ),
                corner,
            ),
            _scoped(
                text(
                    elements.label(_title(value)),
                    as_child=True,
                    size="1",
                    color_scheme="gray",
                    padding_top=tokens.space[2],
                ),
                htmlFor=input_id,
            ),
            direction="column",
            align="center",
        )

    return _group(
        "radius-title", *(card(value) for value in get_args(LiteralRadius)), columns="5"
    )


def _scalings(theme: Theme) -> Component:
    """Create the cards of the scalings, each a word at that scaling.

    Args:
        theme: The theme the panel starts with.

    Returns:
        The grid of the cards.
    """
    return _group(
        "scaling-title",
        *(
            _Card.create(
                _radio(_CardRadio, "scaling", value, value == theme.scaling),
                _card_body(
                    ThemeElement.create(
                        _label(value),
                        scaling=value,
                        display="flex",
                        align_items="center",
                        justify_content="center",
                    )
                ),
            )
            for value in get_args(LiteralScaling)
        ),
        columns="5",
    )


def _panel_backgrounds(theme: Theme) -> list[Component]:
    """Create the title, the explanation and the cards of the panel background.

    Args:
        theme: The theme the panel starts with.

    Returns:
        The row of the title and of what explains it, then the grid of the cards.
    """
    explanation = popover.root(
        popover.trigger(
            _InfoButton.create(
                _glyph(
                    (None, _INFO),
                    fill="currentColor",
                    custom_attrs={"aria-hidden": "true", "focusable": "false"},
                ),
                VisuallyHidden.create("Learn more about panel background options"),
                size="1",
                variant="ghost",
                color_scheme="gray",
            )
        ),
        popover.content(
            text(
                "Whether Card and Table panels are translucent, showing some of the "
                "background behind them.",
                as_="p",
                size="2",
            ),
            size="1",
            max_width="220px",
            side="top",
            align="center",
        ),
    )
    icons = {"solid": ((None, _CIRCLE),), "translucent": (*_ARCS, (None, _CIRCLE))}
    return [
        flex(
            _title_text("Panel background", "panel-background-title"),
            explanation,
            margin_top=tokens.space[5],
            align="center",
            spacing="2",
        ),
        _group(
            "panel-background-title",
            *(
                _Card.create(
                    _radio(
                        _CardRadio,
                        "panelBackground",
                        value,
                        value == theme.panel_background,
                    ),
                    _card_body(
                        _glyph(*icons[value], inset="2", fill="none"),
                        _label(value),
                        spacing="2",
                    ),
                )
                for value in OPTIONS["panel_background"]
            ),
            columns="2",
        ),
    ]


class _PanelRoot(ThemeElement):
    """The card of the panel: a theme of its own radius and scaling, fixed to the viewport."""

    styles: ClassVar[ComponentStyles] = THEME_PANEL

    @classmethod
    def _display_name(cls) -> str:
        """Get the name an app refers to the component by.

        Returns:
            ``rx.ui.theme_panel``.
        """
        return "rx.ui.theme_panel"

    def _get_vars(
        self, include_children: bool = False, ignore_ids: set[int] | None = None
    ):
        """Walk all Vars used in the panel, its script included.

        Args:
            include_children: Whether to include Vars from children.
            ignore_ids: The ids to ignore.

        Yields:
            Each var referenced by the component.
        """
        yield from super()._get_vars(include_children, ignore_ids)
        yield script("theme-panel", "themePanelEvent")

    def add_imports(self) -> list[ImportDict]:
        """Import the themes of the panel, and every theme it can apply.

        Returns:
            The imports of its own theme, and those of every theme.
        """
        return [super().add_imports(), theme_panel_tables().import_dict()]

    def add_custom_code(self) -> list[str]:
        """Declare the class names of every theme the panel can apply.

        Returns:
            The declarations of the panel's own theme, then the tables.
        """
        return [*super().add_custom_code(), *theme_panel_tables().declarations]

    def _render(self, props: dict[str, Any] | None = None) -> CommonTag:
        """Render the panel.

        Args:
            props: The props to render (if None, then use get_props).

        Returns:
            The tag, whose script hears the choices made inside it.
        """
        return listen(
            super()._render(props),
            script("theme-panel", "themePanelEvent"),
            "onChange",
            "onClick",
        )


# The keys of the panel, and what the help screen of the shortcuts says of each.
_KEYS = (
    ("t", "Show or hide the theme panel"),
    ("d", "Turn the theme panel's appearance over"),
)


def _keys() -> list[Component]:
    """Make the keys of the panel UI SDK's shortcuts.

    UI SDK matches each key without modifiers, in either case, leaves it to a
    text field and pauses it under a modal; the panel's script waits while a
    list that picks an item by its first letter has the focus.

    Returns:
        A shortcut for each key, which renders no element.
    """
    wait = script("theme-panel", "themePanelKeysWait")
    return [
        Shortcut.create(
            keys=key,
            description=description,
            disabled=Var(f"{wait!s}()", _var_data=wait._get_all_var_data()),
            on_press=FunctionStringVar.create(
                f'(() => themePanelKey("{key}"))',
                _var_data=script("theme-panel", "themePanelKey")._get_all_var_data(),
            ),
        )
        for key, description in _KEYS
    ]


class ThemePanel(UIComponent):
    """Visual editor for creating and editing themes.

    Include as a child component of Theme to use in your app.
    """

    tag = "div"

    default_open: Var[bool] = field(
        doc="Whether the panel is open when the page loads. Defaults to True."
    )

    @classmethod
    def create(cls, *children, **props) -> Component:
        """Create the panel, open unless ``default_open`` says otherwise.

        Args:
            *children: Nothing: the panel holds its own controls.
            **props: The props of the panel.

        Returns:
            The panel, which changes the nearest rx.ui theme element around
            it, and the theme of the app at the root of a page.
        """
        default_open = props.pop("default_open", True)
        plugin = get_plugin(UIPlugin)
        theme = plugin.theme if plugin is not None else Theme()
        matching = auto_gray(theme.accent_color)
        gray = matching if theme.gray_color == "auto" else theme.gray_color
        tables = theme_panel_tables().classes
        ref = Var(
            f"((panel) => themePanel(panel, {tables}, {json.dumps(theme.gray_color)}))",
            _var_data=script("theme-panel", "themePanel")._get_all_var_data(),
        )
        inert = (
            not default_open
            if isinstance(default_open, bool)
            else ~Var.create(default_open).bool()
        )
        shortcut = box(
            tooltip(
                _Shortcut.create(
                    elements.button(
                        "T", custom_attrs={"data-rx-theme-panel": "toggle"}
                    ),
                    size="3",
                    tab_index=0,
                    style=SHORTCUT,
                ),
                content="Press T to show/hide the Theme Panel",
                side="bottom",
                side_offset=6,
            ),
            position="absolute",
            top="0",
            right="0",
            margin=tokens.space[2],
        )
        content = box(
            shortcut,
            *_keys(),
            heading(
                "Theme", size="5", trim="both", as_="h3", margin_bottom=tokens.space[5]
            ),
            _title_text(
                "Accent color", "accent-color-title", margin_top=tokens.space[5]
            ),
            _accents(theme, gray),
            flex(
                _title_text(
                    "Gray color", "gray-color-title", margin_top=tokens.space[5]
                ),
                as_child=True,
                align="center",
                justify="between",
            ),
            _grays(theme, matching),
            _title_text("Appearance", "appearance-title", margin_top=tokens.space[5]),
            _appearances(theme),
            _title_text("Radius", "radius-title", margin_top=tokens.space[5]),
            _radii(theme),
            _title_text("Scaling", "scaling-title", margin_top=tokens.space[5]),
            _scalings(theme),
            *_panel_backgrounds(theme),
            button(
                "Copy Theme",
                margin_top=tokens.space[5],
                width="100%",
                custom_attrs={"data-rx-theme-panel": "copy"},
            ),
            flex_grow="1",
            padding=tokens.space[5],
            position="relative",
        )
        custom_attrs = {
            "ref": ref,
            "inert": inert,
            "data-rx-theme-panel": "panel",
            **props.pop("custom_attrs", {}),
        }
        panel = _PanelRoot.create(
            scroll_area(content),
            radius="medium",
            scaling="100%",
            custom_attrs=custom_attrs,
            **props,
        )
        # What its titles, groups and cards are named by.
        own_scope(panel)
        return panel


theme_panel = ThemePanel.create
