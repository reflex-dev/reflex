"""The look of a menu: a panel of items beside what opens it, and its sub-menus."""

from __future__ import annotations

from typing import Any

from reflex_components_ui import tokens
from reflex_components_ui.style import ComponentStyles, CompoundStyle, unchecked
from reflex_components_ui.styles.popup import POPUP, SDK_PLACED, placement, placements
from reflex_components_ui.tokens import Step9

# What the content of a menu hands its items, as Radix Themes names them.
_PADDING = "--base-menu-content-padding"
_INDENT = "--base-menu-item-padding-left"
_END = "--base-menu-item-padding-right"
_HEIGHT = "--base-menu-item-height"
# And what Radix Themes sets on its items by a selector on the content.
_FONT_SIZE = "--rx-menu-font-size"
_LINE_HEIGHT = "--rx-menu-line-height"
_LETTER_SPACING = "--rx-menu-letter-spacing"
_ITEM_RADIUS = "--rx-menu-item-radius"
_ICON = "--rx-menu-icon-size"
# What an item hands what is inside it: the color of its shortcut and of
# the chevron of a sub-menu, and whether its check is shown.
_SHORTCUT = "--rx-menu-shortcut-color"
_CHEVRON = "--rx-menu-chevron-color"
_CHECK = "--rx-menu-check"

# An item the focus is on is the one Radix highlights: the pointer moves the
# focus to the item under it.
HIGHLIGHTED = ":focus"
_DISABLED = "[aria-disabled='true']"
# A label right after an item.
_AFTER_ITEM = ":is(:is([role=menuitem], [role=menuitemcheckbox]) + *)"


def _size(
    padding: str,
    end: str,
    height: str,
    radius: str,
    step: Step9,
    item_radius: str,
    icon: str,
) -> dict[str, Any]:
    """Make the styles of a menu of one size.

    Args:
        padding: The room around its items.
        end: The room after the text of an item.
        height: The height of an item.
        radius: The radius of the corners of the menu.
        step: The step of the type scale of an item and a label.
        item_radius: The radius of the corners of an item.
        icon: The side of a check and of a chevron, before scaling.

    Returns:
        The styles.
    """
    return {
        _PADDING: padding,
        _END: end,
        _HEIGHT: height,
        "border_radius": radius,
        _FONT_SIZE: tokens.font_size[step],
        _LINE_HEIGHT: tokens.line_height[step],
        _LETTER_SPACING: tokens.letter_spacing[step],
        _ITEM_RADIUS: item_radius,
        _ICON: f"calc({icon} * {tokens.scaling})",
    }


_SIZES = {
    "1": unchecked(
        _size(
            tokens.space[1],
            tokens.space[2],
            tokens.space[5],
            tokens.radius[3],
            1,
            tokens.radius[1],
            "8px",
        )
    ),
    "2": unchecked(
        _size(
            tokens.space[2],
            tokens.space[3],
            tokens.space[6],
            tokens.radius[4],
            2,
            tokens.radius[2],
            "10px",
        )
    ),
}

# The room before the text of an item: more in a menu with checkbox items,
# for their check.
_INDENTS: list[CompoundStyle] = [
    {
        "props": {"size": size, "_indented": indented},
        "style": unchecked({_INDENT: room}),
    }
    for size, indented, room in (
        ("1", "false", tokens.space[2]),
        ("1", "true", f"calc({tokens.space[5]} / 1.2)"),
        ("2", "false", tokens.space[3]),
        ("2", "true", tokens.space[5]),
    )
]

_CONTENT_BASE: dict[str, Any] = {
    **POPUP,
    "color": tokens.gray[12],
    "font_family": tokens.default.font_family,
    "font_weight": tokens.font_weight.regular,
    "font_style": "normal",
    "text_align": "start",
    "display": {"default": "none", ":popover-open": "flex"},
    "flex_direction": "column",
    "box_sizing": "border-box",
    "overflow": "hidden",
    "background_color": tokens.color.panel_solid,
    "box_shadow": tokens.shadow[5],
    "outline_style": "none",
}

# As far up as the padding of an item, for its text to be at the pointer or
# at the item it opens from.
_RAISED = {
    size: unchecked({**style, "--rx-popup-shift": f"-{4 * int(size)}px"})
    for size, style in _SIZES.items()
}


def _content(
    base: dict[str, Any],
    sizes: dict[str, Any],
    defaults: dict[str, str],
    compound: list[CompoundStyle],
) -> ComponentStyles:
    """Make the look of the content of a menu, which scrolls its items.

    Args:
        base: Its styles, its placement included where it has no choice.
        sizes: The styles of each size.
        defaults: The values its props select styles by when left out.
        compound: Its compound styles: the room before the items, and the
            placement by side and alignment.

    Returns:
        The look.
    """
    return {
        "base": unchecked(base),
        "variants": {
            "size": sizes,
            "_indented": {"true": {}, "false": {}},
            # What the items of the menu read: they are given it.
            "variant": {"solid": {}, "soft": {}},
            "high_contrast": {"true": {}, "false": {}},
        },
        "defaults": {"_indented": "false", "size": "2", **defaults},
        "compound": [*_INDENTS, *compound],
        "parts": {
            # What scrolls the items, inside a menu no taller than the viewport.
            "scroll": {
                "base": unchecked({
                    "flex_grow": "1",
                    "flex_shrink": "1",
                    "flex_basis": "0%",
                    "min_height": "0",
                    "overflow": "auto",
                    "scrollbar_width": "thin",
                    "scrollbar_color": f"{tokens.gray.a[8]} transparent",
                }),
            },
            # The items, as tall as they are.
            "viewport": {
                "base": unchecked({
                    "flex_grow": "1",
                    "flex_shrink": "1",
                    "flex_basis": "0%",
                    "min_width": "0",
                    "min_height": "0",
                    "display": "flex",
                    "flex_direction": "column",
                    "overflow": "auto",
                    "padding": f"var({_PADDING})",
                    "box_sizing": "border-box",
                }),
            },
        },
    }


DROPDOWN_MENU_CONTENT = _content(
    _CONTENT_BASE, _SIZES, {"side": "bottom", "align": "start"}, placements("4px")
)

CONTEXT_MENU_CONTENT = _content(
    _CONTENT_BASE, _RAISED, {"side": "right", "align": "start"}, placements("2px")
)

MENU_SUB_CONTENT = _content(
    {**_CONTENT_BASE, **placement("right", "start", "1px")}, _RAISED, {}, []
)


# The content of a menu of UI SDK, which places it: no taller than the room
# it measures, which it says in `--available-height`.
_SDK_CONTENT_BASE: dict[str, Any] = {
    **{
        key: value
        for key, value in _CONTENT_BASE.items()
        if key != "position_try_fallbacks"
    },
    **SDK_PLACED,
    "max_height": "var(--available-height)",
}

SDK_DROPDOWN_MENU_CONTENT = _content(_SDK_CONTENT_BASE, _SIZES, {}, [])
# Where UI SDK places the menu: props of the content, which no style reads.
# They are variants, so that `align` is not the one of a flex container.
SDK_DROPDOWN_MENU_CONTENT["variants"] = {
    **SDK_DROPDOWN_MENU_CONTENT["variants"],
    "side": {side: {} for side in ("top", "right", "bottom", "left")},
    "align": {align: {} for align in ("start", "center", "end")},
}

SDK_MENU_SUB_CONTENT = _content(_SDK_CONTENT_BASE, _RAISED, {}, [])


def _item(highlighted: str, open_: str) -> ComponentStyles:
    """Make the look of an item, by what it has while highlighted or open.

    Args:
        highlighted: What an item has while it is highlighted.
        open_: What an item that opens a sub-menu has while it is open.

    Returns:
        The look.
    """
    open_beside = f":not({highlighted}){open_}"
    return {
        "base": unchecked({
            "display": "flex",
            "align_items": "center",
            "gap": tokens.space[2],
            "height": f"var({_HEIGHT})",
            "padding_left": f"var({_INDENT})",
            "padding_right": f"var({_END})",
            "box_sizing": "border-box",
            "position": "relative",
            "outline_style": "none",
            "outline_width": "medium",
            "outline_color": "currentColor",
            "scroll_margin_top": f"var({_PADDING})",
            "scroll_margin_bottom": f"var({_PADDING})",
            # Fixes sticky text highlighting after a choice in Firefox.
            "user_select": "none",
            "cursor": {"default": tokens.cursor.menu_item, _DISABLED: "default"},
            # The pointer goes through a disabled item, which it cannot choose.
            "pointer_events": {"default": "auto", _DISABLED: "none"},
            "font_size": f"var({_FONT_SIZE})",
            "line_height": f"var({_LINE_HEIGHT})",
            "letter_spacing": f"var({_LETTER_SPACING})",
            "border_radius": f"var({_ITEM_RADIUS})",
            "color": {_DISABLED: tokens.gray.a[8]},
            _SHORTCUT: {
                "default": tokens.gray.a[11],
                highlighted: "currentColor",
                _DISABLED: "currentColor",
                open_: "currentColor",
            },
            _CHEVRON: tokens.gray[12],
            _CHECK: {"default": "none", "[aria-checked='true']": "inline-flex"},
        }),
        "variants": {
            "color_scheme": {
                "true": unchecked({
                    "color": {
                        "default": tokens.accent.a[11],
                        _DISABLED: tokens.gray.a[8],
                    }
                })
            },
            "_variant": {
                "solid": unchecked({
                    "background_color": {
                        highlighted: tokens.accent[9],
                        open_beside: tokens.gray.a[3],
                    },
                    "color": {highlighted: tokens.accent.contrast},
                    _CHEVRON: {
                        "default": tokens.gray[12],
                        highlighted: tokens.accent.contrast,
                    },
                }),
                "soft": unchecked({
                    "background_color": {
                        highlighted: tokens.accent.a[4],
                        open_beside: tokens.accent.a[3],
                    },
                }),
            },
            "_contrast": {"true": {}, "false": {}},
        },
        "defaults": {"_variant": "solid", "_contrast": "false"},
        "compound": [
            {
                "props": {"_variant": "solid", "_contrast": "true"},
                "style": unchecked({
                    "background_color": {
                        highlighted: tokens.accent[12],
                        open_beside: tokens.gray.a[3],
                    },
                    "color": {highlighted: tokens.accent[1]},
                    _CHEVRON: {
                        "default": tokens.gray[12],
                        highlighted: tokens.accent[1],
                    },
                }),
            },
            {
                # An item of its own color keeps the highlight of a solid menu.
                "props": {
                    "_variant": "solid",
                    "_contrast": "true",
                    "color_scheme": "true",
                },
                "style": unchecked({
                    "background_color": {
                        highlighted: tokens.accent[9],
                        open_beside: tokens.gray.a[3],
                    },
                    "color": {highlighted: tokens.accent.contrast},
                    _CHEVRON: {
                        "default": tokens.gray[12],
                        highlighted: tokens.accent.contrast,
                    },
                }),
            },
        ],
        "parts": {
            "shortcut": {
                "base": unchecked({
                    "display": "flex",
                    "align_items": "center",
                    "margin_left": "auto",
                    "padding_left": tokens.space[4],
                    "color": f"var({_SHORTCUT})",
                }),
            },
            "chevron": {
                "base": unchecked({
                    "color": f"var({_CHEVRON})",
                    "margin_right": f"calc(-2px * {tokens.scaling})",
                    "width": f"var({_ICON})",
                    "height": f"var({_ICON})",
                }),
            },
            "indicator": {
                "base": unchecked({
                    "position": "absolute",
                    "left": "0",
                    "width": f"var({_INDENT})",
                    "display": f"var({_CHECK})",
                    "align_items": "center",
                    "justify_content": "center",
                }),
            },
            "check": {
                "base": unchecked({
                    "width": f"var({_ICON})",
                    "height": f"var({_ICON})",
                }),
            },
        },
    }


# The items of the menus whose script moves the focus, and those of UI SDK,
# which highlights an item, the one the focus is on or under the pointer.
MENU_ITEM = _item(HIGHLIGHTED, "[data-state='open']")
SDK_MENU_ITEM = _item("[data-highlighted]", "[data-open]")


MENU_LABEL: ComponentStyles = {
    "base": unchecked({
        "display": "flex",
        "align_items": "center",
        "height": f"var({_HEIGHT})",
        "padding_left": f"var({_INDENT})",
        "padding_right": f"var({_END})",
        "box_sizing": "border-box",
        "color": tokens.gray.a[10],
        "user_select": "none",
        "cursor": "default",
        "font_size": f"var({_FONT_SIZE})",
        "line_height": f"var({_LINE_HEIGHT})",
        "letter_spacing": f"var({_LETTER_SPACING})",
        "margin_top": {_AFTER_ITEM: tokens.space[2]},
    }),
}

MENU_SEPARATOR: ComponentStyles = {
    "base": unchecked({
        "height": "1px",
        "margin_top": tokens.space[2],
        "margin_bottom": tokens.space[2],
        "margin_left": f"var({_INDENT})",
        "margin_right": f"var({_END})",
        "background_color": tokens.gray.a[6],
    }),
}

MENU_GROUP: ComponentStyles = {"base": {}}
