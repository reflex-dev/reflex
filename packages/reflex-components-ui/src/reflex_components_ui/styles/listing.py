"""The look of a list of options, which a select and the collections of rx.ui share.

A list hands its items, through custom properties, how large they are and
how the one the keys are on is marked: the item, the label of a group and a
separator read them. Each component names the properties after itself, so
two lists on one page never read each other's.
"""

from __future__ import annotations

import dataclasses
from typing import Any

from reflex_components_ui import tokens
from reflex_components_ui.tokens import Step9

gray = tokens.gray


@dataclasses.dataclass(frozen=True)
class ListVars:
    """The custom properties a list hands its items.

    Attributes:
        padding: The room around the items.
        item_height: The height of an item.
        indicator: The room before the text of an item, for its check.
        separator: The room after a separator.
        font_size: The size of the text of an item.
        line_height: The height of its lines.
        letter_spacing: The spacing of its letters.
        label_size: The size of the text of the label of a group.
        label_spacing: The spacing of its letters.
        item_radius: The radius of the corners of an item.
        check: The side of the check of a selected item.
        mark: The fill of the highlighted item.
        mark_color: The color of its text.
    """

    padding: str
    item_height: str
    indicator: str
    separator: str
    font_size: str
    line_height: str
    letter_spacing: str
    label_size: str
    label_spacing: str
    item_radius: str
    check: str
    mark: str
    mark_color: str


def list_size(
    names: ListVars,
    padding: str,
    height: str,
    indicator: str,
    separator: str,
    radius: str,
    step: Step9,
    label_step: Step9,
    item_radius: str,
    check: str,
) -> dict[str, Any]:
    """Make the styles of a list of one size.

    Args:
        names: The custom properties of the list.
        padding: The room around its items.
        height: The height of an item.
        indicator: The room before the text of an item, for its check.
        separator: The room after a separator.
        radius: The radius of the corners of the list.
        step: The step of the type scale of an item.
        label_step: The one of the label of a group, and of the height of
            the lines of both: no larger than the text of size 2.
        item_radius: The radius of the corners of an item.
        check: The side of the check of the chosen item.

    Returns:
        The styles.
    """
    return {
        names.padding: padding,
        names.item_height: height,
        names.indicator: indicator,
        names.separator: separator,
        "border_radius": radius,
        names.font_size: tokens.font_size[step],
        names.line_height: tokens.line_height[label_step],
        names.letter_spacing: tokens.letter_spacing[step],
        names.label_size: tokens.font_size[label_step],
        names.label_spacing: tokens.letter_spacing[label_step],
        names.item_radius: item_radius,
        names.check: f"calc({check} * {tokens.scaling})",
    }


def list_row(names: ListVars) -> dict[str, Any]:
    """Make the styles of a row of a list: an item or the label of a group.

    Args:
        names: The custom properties of the list.

    Returns:
        The styles.
    """
    return {
        "display": "flex",
        "align_items": "center",
        "height": f"var({names.item_height})",
        "padding_left": f"var({names.indicator})",
        "padding_right": f"var({names.indicator})",
        "user_select": "none",
        "font_size": f"var({names.font_size})",
        "line_height": f"var({names.line_height})",
        "letter_spacing": f"var({names.letter_spacing})",
    }


def list_popup(names: ListVars, popup: dict[str, Any]) -> dict[str, Any]:
    """Make the styles of a popup that holds a list, as Radix Themes draws a select's.

    Args:
        names: The custom properties of the list.
        popup: The styles of a popup placed beside what opens it.

    Returns:
        The styles.
    """
    return {
        **popup,
        "color": gray[12],
        "font_family": tokens.default.font_family,
        "font_weight": tokens.font_weight.regular,
        "font_style": "normal",
        "text_align": "start",
        "background_color": tokens.color.panel_solid,
        "box_shadow": tokens.shadow[5],
        "min_width": "var(--anchor-width)",
        "outline_style": "none",
        "padding": f"var({names.padding})",
        "overflow_y": "auto",
        "scrollbar_width": "thin",
        "scrollbar_color": f"{gray.a[8]} transparent",
    }


def list_item(names: ListVars, highlighted: str, disabled: str) -> dict[str, Any]:
    """Make the styles of an item of a list, marked where it is highlighted.

    Args:
        names: The custom properties of the list.
        highlighted: The condition of the highlighted item.
        disabled: The condition of a disabled item.

    Returns:
        The styles.
    """
    return {
        **list_row(names),
        "position": "relative",
        "box_sizing": "border-box",
        "outline_style": "none",
        "scroll_margin_top": f"var({names.padding})",
        "scroll_margin_bottom": f"var({names.padding})",
        "border_radius": f"var({names.item_radius})",
        "cursor": {"default": tokens.cursor.menu_item, disabled: "default"},
        "color": {
            "default": "inherit",
            highlighted: f"var({names.mark_color}, inherit)",
            disabled: gray.a[8],
        },
        "background_color": {highlighted: f"var({names.mark})"},
    }


def list_label(names: ListVars) -> dict[str, Any]:
    """Make the styles of the label of a group of a list.

    Args:
        names: The custom properties of the list.

    Returns:
        The styles.
    """
    return {
        **list_row(names),
        "font_size": f"var({names.label_size})",
        "letter_spacing": f"var({names.label_spacing})",
        "color": gray.a[10],
        "cursor": "default",
    }


def list_separator(names: ListVars) -> dict[str, Any]:
    """Make the styles of a line between the items of a list.

    Args:
        names: The custom properties of the list.

    Returns:
        The styles.
    """
    return {
        "height": "1px",
        "margin_top": tokens.space[2],
        "margin_bottom": tokens.space[2],
        "margin_left": f"var({names.indicator})",
        "margin_right": f"var({names.separator})",
        "background_color": gray.a[6],
    }
