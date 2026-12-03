"""The look of the collections of UI SDK: a field, a list of items, and what goes in them.

A combobox and an autocomplete draw a field like a text field's and open a
list like a select's. A command list and a listbox draw their list in the
page, and a tree draws rows that indent by their depth. Each list hands its
items, through custom properties, how large they are and how the one the
keys are on is marked, so an item looks the same in all of them.
"""

from __future__ import annotations

from typing import Any

from reflex_components_ui import tokens
from reflex_components_ui.style import ComponentStyles, CompoundStyle, unchecked
from reflex_components_ui.styles.popup import POPUP, placed
from reflex_components_ui.tokens import Step9

accent, gray, black = tokens.accent, tokens.gray, tokens.black

# What a field hands the elements inside it.
_FIELD_HEIGHT = "--rx-field-height"
_FIELD_PADDING = "--rx-field-padding"
_FIELD_ICON = "--rx-field-icon-size"
_FIELD_COLOR = "--rx-field-placeholder-color"

# What a list hands its items.
_PADDING = "--rx-list-padding"
_ITEM_HEIGHT = "--rx-list-item-height"
_INDENT = "--rx-list-item-indent"
_END = "--rx-list-item-end"
_FONT_SIZE = "--rx-list-font-size"
_LINE_HEIGHT = "--rx-list-line-height"
_LETTER_SPACING = "--rx-list-letter-spacing"
_LABEL_SIZE = "--rx-list-label-font-size"
_LABEL_SPACING = "--rx-list-label-letter-spacing"
_ITEM_RADIUS = "--rx-list-item-radius"
_CHECK = "--rx-list-check-size"
_MARK = "--rx-list-highlight"
_MARK_COLOR = "--rx-list-highlight-color"
_MARK_SECONDARY = "--rx-list-highlight-secondary"
_SELECTED = "--rx-list-selected"
_SELECTED_COLOR = "--rx-list-selected-color"

_POINTER = "@media (hover: hover)"
_DISABLED = "[data-disabled]"
_HIGHLIGHTED = "[data-highlighted]"
_SELECTED_STATE = "[data-selected]"
_FOCUS = ":focus-visible"
# A field that holds the focus, or whose input does.
_FOCUSED = ":focus-within"

# The sunken box of a classic text field.
_CLASSIC_SHADOW = (
    f"inset 0 0 0 1px {gray.a[5]}, inset 0 1.5px 2px 0 {gray.a[2]}, "
    f"inset 0 1.5px 2px 0 {black.a[2]}"
)

_FIELD_SIZES: dict[str, tuple[str, str, Step9, str, str]] = {
    "1": (tokens.space[5], tokens.space[1], 1, tokens.radius[2], "14px"),
    "2": (tokens.space[6], tokens.space[2], 2, tokens.radius[2], "15px"),
    "3": (tokens.space[7], tokens.space[3], 3, tokens.radius[3], "16px"),
}


def _field_size(
    height: str, padding: str, step: Step9, radius: str, icon: str
) -> dict[str, Any]:
    """Make the styles of a field of one size.

    Args:
        height: Its height.
        padding: The room between its edge and its text.
        step: The step of the type scale.
        radius: The radius of its corners.
        icon: The side of the icons of its buttons.

    Returns:
        The styles.
    """
    return {
        _FIELD_HEIGHT: height,
        _FIELD_PADDING: padding,
        _FIELD_ICON: f"calc({icon} * {tokens.scaling})",
        "min_height": height,
        "gap": tokens.space[1],
        "font_size": tokens.font_size[step],
        "line_height": tokens.line_height[step],
        "letter_spacing": tokens.letter_spacing[step],
        "border_radius": f"max({radius}, {tokens.radius.full})",
    }


_FIELD_VARIANTS: dict[str, Any] = {
    "surface": {
        "color": gray[12],
        _FIELD_COLOR: gray.a[10],
        "background_color": {"default": tokens.color.surface, _DISABLED: gray.a[2]},
        "box_shadow": {
            "default": f"inset 0 0 0 1px {gray.a[7]}",
            _DISABLED: f"inset 0 0 0 1px {gray.a[6]}",
        },
        "outline_color": {_FOCUSED: tokens.focus[8]},
    },
    "classic": {
        "color": gray[12],
        _FIELD_COLOR: gray.a[10],
        "background_color": {"default": tokens.color.surface, _DISABLED: gray.a[2]},
        "box_shadow": _CLASSIC_SHADOW,
        "outline_color": {_FOCUSED: tokens.focus[8]},
    },
    "soft": {
        "color": accent[12],
        _FIELD_COLOR: accent[12],
        "background_color": {"default": accent.a[3], _DISABLED: gray.a[3]},
        "outline_color": {_FOCUSED: accent[8]},
    },
}

# The box of a combobox or an autocomplete: the look of a text field, around
# its input, its buttons and, with several values, its chips.
FIELD: ComponentStyles = {
    "base": unchecked({
        "display": "flex",
        "align_items": "center",
        "flex_wrap": "wrap",
        "box_sizing": "border-box",
        "padding_left": f"var({_FIELD_PADDING})",
        "padding_right": tokens.space[1],
        "font_family": tokens.default.font_family,
        "font_weight": tokens.font_weight.regular,
        "font_style": "normal",
        "text_align": "start",
        "cursor": {"default": "text", _DISABLED: tokens.cursor.disabled},
        "outline_style": {"default": "none", _FOCUSED: "solid"},
        "outline_width": {"default": "medium", _FOCUSED: "2px"},
        "outline_offset": {"default": "0", _FOCUSED: "-1px"},
    }),
    "variants": {
        "size": {
            size: unchecked(_field_size(*args)) for size, args in _FIELD_SIZES.items()
        },
        "variant": {
            variant: unchecked(style) for variant, style in _FIELD_VARIANTS.items()
        },
    },
    "defaults": {"size": "2", "variant": "surface"},
}

# The field of a combobox of several values, which wraps its chips.
CHIPS: ComponentStyles = {
    **FIELD,
    "base": unchecked({
        **FIELD["base"],  # pyright: ignore[reportTypedDictNotRequiredAccess]
        "padding_top": "2px",
        "padding_bottom": "2px",
        "padding_left": "4px",
    }),
}

# The input of a field: no box of its own, the field draws it.
FIELD_INPUT: ComponentStyles = {
    "base": unchecked({
        "appearance": "none",
        "flex_grow": 1,
        "flex_shrink": 1,
        "flex_basis": "4em",
        "min_width": "0",
        "box_sizing": "border-box",
        "height": f"var({_FIELD_HEIGHT}, {tokens.space[6]})",
        "margin": "0",
        "padding": "0",
        "border_width": "0",
        "border_style": "none",
        "background_color": "transparent",
        "font_family": "inherit",
        "font_size": "inherit",
        "font_weight": "inherit",
        "line_height": "inherit",
        "letter_spacing": "inherit",
        "color": "inherit",
        "text_align": "inherit",
        "outline_style": "none",
        "cursor": {"default": "text", ":disabled": tokens.cursor.disabled},
        "_placeholder": {"color": f"var({_FIELD_COLOR}, {gray.a[10]})", "opacity": 1},
    }),
}

# A button inside a field, which opens the list or clears it: a ghost icon
# button, as in Radix Themes.
FIELD_BUTTON: ComponentStyles = {
    "base": unchecked({
        "appearance": "none",
        "display": "inline-flex",
        "align_items": "center",
        "justify_content": "center",
        "flex_shrink": 0,
        "box_sizing": "border-box",
        "width": f"calc(var({_FIELD_HEIGHT}, {tokens.space[6]}) - {tokens.space[2]})",
        "height": f"calc(var({_FIELD_HEIGHT}, {tokens.space[6]}) - {tokens.space[2]})",
        "margin": "0",
        "padding": "0",
        "border_width": "0",
        "border_style": "none",
        "border_radius": f"max({tokens.radius[1]}, {tokens.radius.full})",
        "background_color": {
            "default": "transparent",
            _POINTER: {":hover:not(:disabled)": gray.a[3]},
            "[data-open]": gray.a[3],
        },
        "color": {"default": gray.a[11], ":disabled": gray.a[8]},
        "cursor": {
            "default": tokens.cursor.button,
            ":disabled": tokens.cursor.disabled,
        },
        "outline_style": {"default": "none", _FOCUS: "solid"},
        "outline_width": {"default": "medium", _FOCUS: "2px"},
        "outline_color": {"default": "currentcolor", _FOCUS: tokens.focus[8]},
        "outline_offset": {"default": "0", _FOCUS: "-1px"},
    }),
    "parts": {
        "icon": {
            "base": unchecked({
                "width": f"var({_FIELD_ICON}, 15px)",
                "height": f"var({_FIELD_ICON}, 15px)",
                "flex_shrink": 0,
            }),
        },
    },
}

_CONTENT_SIZES: dict[str, tuple[str, str, str, Step9, Step9, str, str, str]] = {
    # padding, item height, indent, step, label step, radius, item radius, check
    "1": (
        tokens.space[1],
        tokens.space[5],
        f"calc({tokens.space[5]} / 1.2)",
        1,
        1,
        tokens.radius[3],
        tokens.radius[1],
        "8px",
    ),
    "2": (
        tokens.space[2],
        tokens.space[6],
        tokens.space[5],
        2,
        2,
        tokens.radius[4],
        tokens.radius[2],
        "10px",
    ),
    "3": (
        tokens.space[2],
        tokens.space[7],
        tokens.space[6],
        3,
        2,
        tokens.radius[4],
        tokens.radius[2],
        "10px",
    ),
}


def _list_size(
    padding: str,
    height: str,
    indent: str,
    step: Step9,
    label_step: Step9,
    radius: str,
    item_radius: str,
    check: str,
) -> dict[str, Any]:
    """Make the styles of a list of one size, which it hands its items.

    Args:
        padding: The room around its items.
        height: The height of an item.
        indent: The room before the text of an item, for its check.
        step: The step of the type scale of an item.
        label_step: The one of the label of a group.
        radius: The radius of the corners of the list.
        item_radius: The radius of the corners of an item.
        check: The side of the check of a selected item.

    Returns:
        The styles.
    """
    return {
        _PADDING: padding,
        _ITEM_HEIGHT: height,
        _INDENT: indent,
        _END: indent,
        "border_radius": radius,
        _FONT_SIZE: tokens.font_size[step],
        _LINE_HEIGHT: tokens.line_height[label_step],
        _LETTER_SPACING: tokens.letter_spacing[step],
        _LABEL_SIZE: tokens.font_size[label_step],
        _LABEL_SPACING: tokens.letter_spacing[label_step],
        _ITEM_RADIUS: item_radius,
        _CHECK: f"calc({check} * {tokens.scaling})",
    }


_LIST_SIZES = {
    size: unchecked(_list_size(*args)) for size, args in _CONTENT_SIZES.items()
}

# How the item the keys are on is marked: in solid accent, or softly.
_LIST_VARIANTS = {
    "solid": unchecked({
        _MARK: accent[9],
        _MARK_COLOR: accent.contrast,
        _MARK_SECONDARY: accent.contrast,
        _SELECTED: "transparent",
    }),
    "soft": unchecked({
        _MARK: accent.a[4],
        _MARK_COLOR: accent[12],
        _MARK_SECONDARY: accent.a[11],
        _SELECTED: "transparent",
    }),
}

_HIGH_CONTRAST: list[CompoundStyle] = [
    {
        "props": {"variant": "solid", "high_contrast": "true"},
        "style": unchecked({_MARK: accent[12], _MARK_COLOR: accent[1]}),
    },
]

_LIST_TEXT: dict[str, Any] = {
    "color": gray[12],
    "font_family": tokens.default.font_family,
    "font_weight": tokens.font_weight.regular,
    "font_style": "normal",
    "text_align": "start",
}

# The popup of a combobox or an autocomplete: the list of a select.
LIST_CONTENT: ComponentStyles = placed({
    "base": unchecked({
        **POPUP,
        **_LIST_TEXT,
        "background_color": tokens.color.panel_solid,
        "box_shadow": tokens.shadow[5],
        "min_width": "min(var(--anchor-width), calc(100vw - 20px))",
        "outline_style": "none",
        "padding": f"var({_PADDING})",
        "overflow_y": "auto",
        "overscroll_behavior": "contain",
        "scrollbar_width": "thin",
        "scrollbar_color": f"{gray.a[8]} transparent",
    }),
    "variants": {"size": _LIST_SIZES, "variant": _LIST_VARIANTS},
    "defaults": {"size": "2", "variant": "solid"},
    "compound": _HIGH_CONTRAST,
})

# A list of items that holds no box: the list inside a popup, or the one of
# a command list, which its root boxes.
LIST: ComponentStyles = {
    "base": unchecked({
        "display": "flex",
        "flex_direction": "column",
        "outline_style": "none",
        "box_sizing": "border-box",
        "scroll_padding_top": f"var({_PADDING}, 0px)",
        "scroll_padding_bottom": f"var({_PADDING}, 0px)",
    }),
}

# A list in the page that takes the focus: a listbox, boxed like a field.
LISTBOX: ComponentStyles = {
    "base": unchecked({
        **_LIST_TEXT,
        "display": "flex",
        "flex_direction": "column",
        "box_sizing": "border-box",
        "padding": f"var({_PADDING})",
        "overflow_y": "auto",
        "outline_style": {"default": "none", _FOCUSED: "solid"},
        "outline_width": {"default": "medium", _FOCUSED: "2px"},
        "outline_offset": {"default": "0", _FOCUSED: "-1px"},
        "outline_color": {_FOCUSED: tokens.focus[8]},
        "scrollbar_width": "thin",
        "scrollbar_color": f"{gray.a[8]} transparent",
        _SELECTED: accent.a[3],
        _SELECTED_COLOR: accent[12],
    }),
    "variants": {
        "size": _LIST_SIZES,
        "variant": {
            "surface": unchecked({
                "background_color": tokens.color.surface,
                "box_shadow": f"inset 0 0 0 1px {gray.a[7]}",
                _MARK: accent[9],
                _MARK_COLOR: accent.contrast,
                _MARK_SECONDARY: accent.contrast,
            }),
            "classic": unchecked({
                "background_color": tokens.color.surface,
                "box_shadow": _CLASSIC_SHADOW,
                _MARK: accent[9],
                _MARK_COLOR: accent.contrast,
                _MARK_SECONDARY: accent.contrast,
            }),
            "soft": unchecked({
                "background_color": accent.a[2],
                _MARK: accent.a[5],
                _MARK_COLOR: accent[12],
                _MARK_SECONDARY: accent.a[11],
            }),
            "ghost": unchecked({
                _MARK: accent.a[4],
                _MARK_COLOR: accent[12],
                _MARK_SECONDARY: accent.a[11],
            }),
        },
        "orientation": {
            "vertical": {},
            "horizontal": unchecked({
                "flex_direction": "row",
                "overflow_y": "visible",
                "overflow_x": "auto",
                "gap": tokens.space[1],
            }),
        },
    },
    "defaults": {"size": "2", "variant": "surface", "orientation": "vertical"},
    "compound": [
        {
            "props": {"variant": variant, "high_contrast": "true"},
            "style": unchecked({_MARK: accent[12], _MARK_COLOR: accent[1]}),
        }
        for variant in ("surface", "classic")
    ],
}

# A command list: a panel holding its search field and its commands.
COMMAND: ComponentStyles = {
    "base": unchecked({
        **_LIST_TEXT,
        "display": "flex",
        "flex_direction": "column",
        "box_sizing": "border-box",
        "overflow": "hidden",
        "width": "100%",
    }),
    "variants": {
        "size": _LIST_SIZES,
        "variant": {
            "surface": unchecked({
                "background_color": tokens.color.panel_solid,
                "box_shadow": f"inset 0 0 0 1px {gray.a[6]}",
                _MARK: accent.a[4],
                _MARK_COLOR: accent[12],
                _MARK_SECONDARY: accent.a[11],
            }),
            "solid": unchecked({
                "background_color": tokens.color.panel_solid,
                "box_shadow": tokens.shadow[5],
                _MARK: accent[9],
                _MARK_COLOR: accent.contrast,
                _MARK_SECONDARY: accent.contrast,
            }),
            # In a dialog or a popover, which draws the panel.
            "ghost": unchecked({
                "border_radius": "0",
                _MARK: accent.a[4],
                _MARK_COLOR: accent[12],
                _MARK_SECONDARY: accent.a[11],
            }),
        },
    },
    "defaults": {"size": "2", "variant": "surface"},
    "compound": [
        {
            "props": {"variant": "solid", "high_contrast": "true"},
            "style": unchecked({_MARK: accent[12], _MARK_COLOR: accent[1]}),
        },
    ],
}

# The search field of a command list: a row across the top of the panel.
COMMAND_INPUT: ComponentStyles = {
    "base": unchecked({
        "appearance": "none",
        "display": "block",
        "box_sizing": "border-box",
        "width": "100%",
        "height": f"calc(var({_ITEM_HEIGHT}, {tokens.space[6]}) + {tokens.space[4]})",
        "margin": "0",
        "padding_top": "0",
        "padding_bottom": "0",
        "padding_left": f"calc(var({_PADDING}, 0px) + var({_INDENT}, 0px))",
        "padding_right": f"calc(var({_PADDING}, 0px) + var({_INDENT}, 0px))",
        "border_width": "0",
        "border_style": "solid",
        "border_bottom_width": "1px",
        "border_color": gray.a[6],
        "background_color": "transparent",
        "font_family": "inherit",
        "font_size": f"calc(var({_FONT_SIZE}, {tokens.font_size[2]}) * 1.1)",
        "letter_spacing": f"var({_LETTER_SPACING}, inherit)",
        "color": "inherit",
        "outline_style": "none",
        "_placeholder": {"color": gray.a[10], "opacity": 1},
    }),
}

# The commands of a command list, which scroll below its field.
COMMAND_LIST: ComponentStyles = {
    "base": unchecked({
        "display": "flex",
        "flex_direction": "column",
        "box_sizing": "border-box",
        "outline_style": "none",
        "padding": f"var({_PADDING})",
        "max_height": "min(330px, 60vh)",
        "overflow_y": "auto",
        "overscroll_behavior": "contain",
        "scroll_padding_top": f"var({_PADDING})",
        "scroll_padding_bottom": f"var({_PADDING})",
        "scrollbar_width": "thin",
        "scrollbar_color": f"{gray.a[8]} transparent",
    }),
}

_ROW: dict[str, Any] = {
    "display": "flex",
    "align_items": "center",
    "gap": tokens.space[2],
    "box_sizing": "border-box",
    "min_height": f"var({_ITEM_HEIGHT})",
    "padding_left": f"var({_INDENT})",
    "padding_right": f"var({_END})",
    "user_select": "none",
    "font_size": f"var({_FONT_SIZE})",
    "line_height": f"var({_LINE_HEIGHT})",
    "letter_spacing": f"var({_LETTER_SPACING})",
}

# What an item of a list draws while it is highlighted, by the keys or the
# pointer, and while it is disabled.
_ITEM_STATES: dict[str, Any] = {
    "position": "relative",
    "outline_style": "none",
    "scroll_margin_top": f"var({_PADDING})",
    "scroll_margin_bottom": f"var({_PADDING})",
    "border_radius": f"var({_ITEM_RADIUS})",
    "cursor": {"default": tokens.cursor.menu_item, _DISABLED: "default"},
    "color": {
        "default": "inherit",
        _SELECTED_STATE: f"var({_SELECTED_COLOR}, inherit)",
        _HIGHLIGHTED: f"var({_MARK_COLOR}, inherit)",
        _DISABLED: gray.a[8],
    },
    "background_color": {
        _SELECTED_STATE: f"var({_SELECTED}, transparent)",
        _HIGHLIGHTED: f"var({_MARK})",
    },
}

# An item of a list: its check, if it has one, sits in the room before its text.
ITEM: ComponentStyles = {"base": unchecked({**_ROW, **_ITEM_STATES})}

# The check of a selected item, in the room before its text, and the dash
# of an option that selects all while only some are.
INDICATOR: ComponentStyles = {
    "base": unchecked({
        "position": "absolute",
        "left": "0",
        "top": "0",
        "bottom": "0",
        "width": f"var({_INDENT})",
        "display": "inline-flex",
        "align_items": "center",
        "justify_content": "center",
    }),
    "parts": {
        "check": {
            "base": unchecked({
                "width": f"var({_CHECK})",
                "height": f"var({_CHECK})",
                "display": {
                    "default": "block",
                    ":is([aria-checked] > * > *)": "none",
                    ":is([aria-checked='true'] > * > *)": "block",
                },
            }),
        },
        "dash": {
            "base": unchecked({
                "width": f"var({_CHECK})",
                "height": f"var({_CHECK})",
                "display": {
                    "default": "none",
                    ":is([aria-checked='mixed'] > * > *)": "block",
                },
            }),
        },
    },
}

_LABEL_STEPS: tuple[tuple[str, Step9], ...] = (("1", 1), ("2", 2), ("3", 3))

# The label of a field, above it.
LABEL: ComponentStyles = {
    "base": unchecked({
        "display": "block",
        "margin_bottom": tokens.space[1],
        "font_family": tokens.default.font_family,
        "font_weight": tokens.font_weight.medium,
        "color": {"default": gray[12], _DISABLED: gray.a[10]},
    }),
    "variants": {
        "size": {
            size: unchecked({
                "font_size": tokens.font_size[step],
                "line_height": tokens.line_height[step],
                "letter_spacing": tokens.letter_spacing[step],
            })
            for size, step in _LABEL_STEPS
        },
    },
    "defaults": {"size": "2"},
}

# An icon at the start of an item, as wide as the icons of the others.
ITEM_ICON: ComponentStyles = {
    "base": unchecked({
        "display": "inline-flex",
        "align_items": "center",
        "justify_content": "center",
        "flex_shrink": 0,
        "width": "1.15em",
        "height": "1.15em",
        "color": {"default": gray.a[11], ":is([data-highlighted] > *)": "inherit"},
        # An icon that points a way flips in right-to-left text.
        "--rx-mirror": {"default": "1", ":dir(rtl)": "-1"},
        "transform": {"default": "none", "[data-mirror]": "scaleX(var(--rx-mirror))"},
    }),
}

# The text of an item.
ITEM_TEXT: ComponentStyles = {
    "base": unchecked({
        "flex_grow": 1,
        "min_width": "0",
        "overflow": "hidden",
        "text_overflow": "ellipsis",
        "white_space": "nowrap",
    }),
}

# What the search matched in the text of an item: bold and underlined, in
# the color of the text, rather than the browser's yellow.
MARK: ComponentStyles = {
    "base": unchecked({
        "background_color": "transparent",
        "color": "inherit",
        "font_weight": tokens.font_weight.bold,
        "text_decoration_line": "underline",
        "text_decoration_thickness": "1px",
        "text_underline_offset": "2px",
    }),
}

# The keys of a command's shortcut, at the end of its row.
SHORTCUT: ComponentStyles = {
    "base": unchecked({
        "margin_left": "auto",
        "padding_left": tokens.space[4],
        "font_size": "0.9em",
        "color": {
            "default": gray.a[11],
            ":is([data-highlighted] > *)": f"var({_MARK_SECONDARY}, inherit)",
        },
        "white_space": "nowrap",
    }),
}

# The label of a group of items.
GROUP_LABEL: ComponentStyles = {
    "base": unchecked({
        **_ROW,
        "font_size": f"var({_LABEL_SIZE})",
        "letter_spacing": f"var({_LABEL_SPACING})",
        "color": gray.a[10],
        "cursor": "default",
    }),
}

GROUP: ComponentStyles = {
    "base": unchecked({"display": "flex", "flex_direction": "column"}),
}

SEPARATOR: ComponentStyles = {
    "base": unchecked({
        "height": "1px",
        "flex_shrink": 0,
        "margin_top": tokens.space[2],
        "margin_bottom": tokens.space[2],
        "margin_left": f"var({_INDENT})",
        "margin_right": f"var({_END})",
        "background_color": gray.a[6],
    }),
}

# A message in a list: nothing matches, or how many do, or that more load.
MESSAGE: ComponentStyles = {
    "base": unchecked({
        "box_sizing": "border-box",
        "padding_top": tokens.space[2],
        "padding_bottom": tokens.space[2],
        "padding_left": f"var({_INDENT})",
        "padding_right": f"var({_END})",
        "font_size": f"var({_FONT_SIZE})",
        "line_height": f"var({_LINE_HEIGHT})",
        "letter_spacing": f"var({_LETTER_SPACING})",
        "color": gray.a[11],
        "text_align": "center",
        "display": {"default": "block", ":empty": "none"},
    }),
}

# A selected value of a combobox, as a soft badge in its field.
CHIP: ComponentStyles = {
    "base": unchecked({
        "display": "inline-flex",
        "align_items": "center",
        "gap": tokens.space[1],
        "box_sizing": "border-box",
        "max_width": "100%",
        "height": f"calc(var({_FIELD_HEIGHT}, {tokens.space[6]}) - {tokens.space[2]})",
        "padding_left": tokens.space[2],
        "padding_right": tokens.space[1],
        "border_radius": f"max({tokens.radius[1]}, {tokens.radius.full})",
        "background_color": accent.a[3],
        "color": accent.a[11],
        "font_size": "0.9em",
        "font_weight": tokens.font_weight.medium,
        "white_space": "nowrap",
        "outline_style": {"default": "none", _FOCUS: "solid"},
        "outline_width": {"default": "medium", _FOCUS: "2px"},
        "outline_color": {"default": "currentcolor", _FOCUS: tokens.focus[8]},
        "outline_offset": {"default": "0", _FOCUS: "-1px"},
    }),
}

# The button that removes a chip.
CHIP_REMOVE: ComponentStyles = {
    "base": unchecked({
        "appearance": "none",
        "display": "inline-flex",
        "align_items": "center",
        "justify_content": "center",
        "flex_shrink": 0,
        "width": "1.25em",
        "height": "1.25em",
        "margin": "0",
        "padding": "0",
        "border_width": "0",
        "border_style": "none",
        "border_radius": f"max({tokens.radius[1]}, {tokens.radius.full})",
        "background_color": {
            "default": "transparent",
            _POINTER: {":hover:not(:disabled)": accent.a[4]},
        },
        "color": "inherit",
        "cursor": {
            "default": tokens.cursor.button,
            ":disabled": tokens.cursor.disabled,
        },
        "outline_style": {"default": "none", _FOCUS: "solid"},
        "outline_width": {"default": "medium", _FOCUS: "2px"},
        "outline_color": {"default": "currentcolor", _FOCUS: tokens.focus[8]},
    }),
    "parts": {
        "icon": {"base": unchecked({"width": "0.8em", "height": "0.8em"})},
    },
}

# How many chips are hidden, after the last one shown.
CHIPS_OVERFLOW: ComponentStyles = {
    "base": unchecked({
        "font_size": "0.9em",
        "color": gray.a[11],
        "white_space": "nowrap",
    }),
}

# The arrow on the edge of a popup, which points at its field.
ARROW: ComponentStyles = {
    "base": unchecked({
        "width": "10px",
        "height": "10px",
        "background_color": tokens.color.panel_solid,
        "transform": "rotate(45deg)",
        "top": {"[data-side='bottom']": "-5px"},
        "bottom": {"[data-side='top']": "-5px"},
        "left": {"[data-side='right']": "-5px"},
        "right": {"[data-side='left']": "-5px"},
    }),
}

# What a tree hands its rows: how far each level indents, and how the
# selected row is marked.
_TREE_INDENT = "--rx-tree-indent"
_TREE_SELECTED = "--rx-tree-selected"
_TREE_SELECTED_COLOR = "--rx-tree-selected-color"
# The row of an item whose own element has the focus: the item takes it,
# and its label draws it.
_ITEM_FOCUSED = ":is(:focus-visible > *)"

# A tree: rows that indent by their depth, the selected one marked.
TREE: ComponentStyles = {
    "base": unchecked({
        **_LIST_TEXT,
        "display": "flex",
        "flex_direction": "column",
        "box_sizing": "border-box",
        "outline_style": "none",
    }),
    "variants": {
        "size": {
            size: unchecked({
                **_list_size(*args),
                _TREE_INDENT: indent,
                "border_radius": "0",
            })
            for (size, args), indent in zip(
                _CONTENT_SIZES.items(),
                (tokens.space[3], tokens.space[4], tokens.space[5]),
                strict=True,
            )
        },
        "variant": {
            "soft": unchecked({
                _TREE_SELECTED: accent.a[4],
                _TREE_SELECTED_COLOR: accent.a[11],
            }),
            "solid": unchecked({
                _TREE_SELECTED: accent[9],
                _TREE_SELECTED_COLOR: accent.contrast,
            }),
        },
    },
    "defaults": {"size": "2", "variant": "soft"},
    "compound": [
        {
            "props": {"variant": "solid", "high_contrast": "true"},
            "style": unchecked({
                _TREE_SELECTED: accent[12],
                _TREE_SELECTED_COLOR: accent[1],
            }),
        },
        {
            "props": {"variant": "soft", "high_contrast": "true"},
            "style": unchecked({_TREE_SELECTED_COLOR: accent[12]}),
        },
    ],
}

# An item of a tree: its row and, for a branch, its group of children.
TREE_ITEM: ComponentStyles = {
    "base": unchecked({
        "display": "flex",
        "flex_direction": "column",
        "outline_style": "none",
    }),
}

# The row of an item, indented by its depth, which UI SDK sets as
# `--tree-level` on the item.
TREE_LABEL: ComponentStyles = {
    "base": unchecked({
        **_ROW,
        "gap": tokens.space[1],
        "padding_left": (
            f"calc({tokens.space[1]} + (var(--tree-level, 1) - 1) * var({_TREE_INDENT}))"
        ),
        "padding_right": tokens.space[2],
        "border_radius": f"var({_ITEM_RADIUS})",
        "cursor": {"default": tokens.cursor.menu_item, _DISABLED: "default"},
        "color": {
            "default": "inherit",
            _SELECTED_STATE: f"var({_TREE_SELECTED_COLOR})",
            _DISABLED: gray.a[8],
        },
        "background_color": {
            "default": "transparent",
            _POINTER: {":hover": gray.a[3]},
            _SELECTED_STATE: f"var({_TREE_SELECTED})",
        },
        "font_weight": {
            "default": "inherit",
            "[data-current]": tokens.font_weight.medium,
        },
        "outline_style": {"default": "none", _ITEM_FOCUSED: "solid"},
        "outline_width": {"default": "medium", _ITEM_FOCUSED: "2px"},
        "outline_color": {"default": "currentcolor", _ITEM_FOCUSED: tokens.focus[8]},
        "outline_offset": {"default": "0", _ITEM_FOCUSED: "-2px"},
        "opacity": {"default": 1, "[data-loading]": 0.6},
    }),
}

# The chevron of a branch, which turns while it is expanded; a leaf keeps
# its room, so its text lines up with its siblings'.
TREE_INDICATOR: ComponentStyles = {
    "base": unchecked({
        "display": "inline-flex",
        "align_items": "center",
        "justify_content": "center",
        "flex_shrink": 0,
        "width": "1.25em",
        "height": "1.25em",
        "color": gray.a[11],
        "visibility": {"default": "hidden", "[data-branch]": "visible"},
        "transform": {"default": "none", "[data-expanded]": "rotate(90deg)"},
        "transition_property": "transform",
        "transition_duration": {
            "default": "0s",
            "@media (prefers-reduced-motion: no-preference)": "150ms",
        },
    }),
    "parts": {
        "icon": {"base": unchecked({"width": "1em", "height": "1em"})},
    },
}

# The checkbox of an item, as the checkbox of Radix Themes: checked or mixed
# in the accent color.
TREE_CHECKBOX: ComponentStyles = {
    "base": unchecked({
        "display": "inline-flex",
        "align_items": "center",
        "justify_content": "center",
        "flex_shrink": 0,
        "box_sizing": "border-box",
        "width": f"calc({tokens.space[4]} * 0.9)",
        "height": f"calc({tokens.space[4]} * 0.9)",
        "border_radius": tokens.radius[1],
        "background_color": {
            "default": tokens.color.surface,
            "[data-checked]": accent[9],
            "[data-indeterminate]": accent[9],
        },
        "box_shadow": {
            "default": f"inset 0 0 0 1px {gray.a[7]}",
            "[data-checked]": "none",
            "[data-indeterminate]": "none",
        },
        "color": accent.contrast,
    }),
    "parts": {
        "check": {
            "base": unchecked({
                "width": "70%",
                "height": "70%",
                "display": {"default": "none", ":is([data-checked] > *)": "block"},
            }),
        },
        "dash": {
            "base": unchecked({
                "width": "70%",
                "height": "70%",
                "display": {
                    "default": "none",
                    ":is([data-indeterminate] > *)": "block",
                },
            }),
        },
    },
}

TREE_GROUP: ComponentStyles = {
    "base": unchecked({"display": "flex", "flex_direction": "column"}),
}
