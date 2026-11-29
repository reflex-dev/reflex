"""The look of a popup: a native popover, placed beside what opens it."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from reflex_components_ui.style import ComponentStyles, CompoundStyle, unchecked

# A popup that is open, and the element that opens it: the one before it, or
# a trigger of UI SDK, which says it has opened its popup.
OPEN = ":popover-open"
OPENS = ":is([data-state='open'], [data-open], :has(+ :popover-open))"

# How far a popup stays from the edge of the viewport, as in Radix.
_EDGE = "10px"

# Where a popup goes for each side of its anchor and each alignment along
# that side: the part of the page the browser lays it out in.
_AREAS = {
    ("bottom", "start"): "bottom span-right",
    ("bottom", "center"): "bottom span-all",
    ("bottom", "end"): "bottom span-left",
    ("top", "start"): "top span-right",
    ("top", "center"): "top span-all",
    ("top", "end"): "top span-left",
    ("left", "start"): "left span-bottom",
    ("left", "center"): "left span-all",
    ("left", "end"): "left span-top",
    ("right", "start"): "right span-bottom",
    ("right", "center"): "right span-all",
    ("right", "end"): "right span-top",
}

# What a table sets on a popup: how far it is from its anchor, how far
# along it, and where it comes from when it opens.
OFFSET = "--rx-popup-offset"
SHIFT = "--rx-popup-shift"
_FROM = "--rx-popup-from"
# What the script of a popup sets on it once it is open: how far it is from
# whole pixels, across and down. Radix puts what it places on whole pixels.
_SNAP_X = "var(--rx-popup-snap-x, 0px)"
_SNAP_Y = "var(--rx-popup-snap-y, 0px)"

_MOTION = "@media (prefers-reduced-motion: no-preference)"

# Where a popup on each side comes from, as in Radix Themes.
_ENTRY = {
    "bottom": "translateY(-4px) scale(0.97)",
    "top": "translateY(4px) scale(0.97)",
    "left": "translateX(4px) scale(0.97)",
    "right": "translateX(-4px) scale(0.97)",
}
_OPPOSITE = {"bottom": "top", "top": "bottom", "left": "right", "right": "left"}

# What a popover is before a table draws it: nothing of the box the browser
# gives one, and placed by its anchor instead of in the middle of the page.
POPUP: dict[str, Any] = {
    "position": "fixed",
    "inset": "auto",
    "margin": "0",
    "padding": "0",
    "border_width": "0",
    "border_style": "solid",
    "box_sizing": "border-box",
    "width": "max-content",
    "height": "auto",
    "max_width": f"calc(100vw - {_EDGE} * 2)",
    # It turns over where it would leave the viewport.
    "position_try_fallbacks": "flip-block, flip-inline",
    # It comes in when it opens, and goes out before it leaves the top
    # layer, for whoever has not asked for less motion.
    "opacity": {"default": 0, OPEN: {"default": 1, "@starting-style": 0}},
    "transform": {
        "default": f"var({_FROM})",
        OPEN: {"default": "none", "@starting-style": f"var({_FROM})"},
    },
    "transition_property": "opacity, transform, display, overlay",
    "transition_duration": {
        "default": "0s",
        _MOTION: {"default": "100ms", OPEN: "160ms"},
    },
    "transition_timing_function": "cubic-bezier(0.16, 1, 0.3, 1)",
}


def placement(side: str, align: str, default_offset: str = "0px") -> dict[str, Any]:
    """Make the styles that place a popup beside its anchor.

    Args:
        side: The side of the anchor the popup is on.
        align: Where along that side: at its start, its center or its end.
        default_offset: How far from the anchor, for a popup that does not say.

    Returns:
        The styles: the popup is no taller, or no wider, than the room the
        viewport leaves on that side.
    """
    vertical = side in ("top", "bottom")
    offset = f"var({OFFSET}, {default_offset})"
    shift = f"var({SHIFT}, 0px)"
    # The room between the popup and each side: the offset on the side that
    # faces the anchor, the room Radix keeps from the edge of the viewport on
    # the side opposite it, where the popup turns over only when it would
    # come closer, and the shift on the side the popup is aligned to. A
    # margin and the one opposite it move the popup together, by what its
    # script found it off whole pixels.
    across = {
        "start": (f"calc({shift} + {_SNAP_X})", f"calc(0px - {_SNAP_X})"),
        "center": (_SNAP_X, f"calc(0px - {_SNAP_X})"),
        "end": (_SNAP_X, f"calc({shift} - {_SNAP_X})"),
    }
    down = {
        "start": (f"calc({shift} + {_SNAP_Y})", f"calc(0px - {_SNAP_Y})"),
        "center": (_SNAP_Y, f"calc(0px - {_SNAP_Y})"),
        "end": (_SNAP_Y, f"calc({shift} - {_SNAP_Y})"),
    }
    before, after = (offset, _EDGE) if side in ("bottom", "right") else (_EDGE, offset)
    if vertical:
        left, right = across[align]
        top, bottom = f"calc({before} + {_SNAP_Y})", f"calc({after} - {_SNAP_Y})"
    else:
        top, bottom = down[align]
        left, right = f"calc({before} + {_SNAP_X})", f"calc({after} - {_SNAP_X})"
    start, end = ("left", "right") if vertical else ("top", "bottom")
    style: dict[str, Any] = {
        "position_area": _AREAS[side, align],
        "margin_top": top,
        "margin_right": right,
        "margin_bottom": bottom,
        "margin_left": left,
        ("max_height" if vertical else "max_width"): (
            f"calc(100% - {offset} - {_EDGE})"
        ),
        _FROM: _ENTRY[side],
        "transform_origin": (
            f"{_OPPOSITE[side]} "
            f"{'center' if align == 'center' else start if align == 'start' else end}"
        ),
    }
    if align == "center":
        style["justify_self" if vertical else "align_self"] = "anchor-center"
    return style


def placements(default_offset: str = "0px") -> list[CompoundStyle]:
    """Make the compound variants that place a popup by its side and alignment.

    Args:
        default_offset: How far from the anchor, for a popup that does not say.

    Returns:
        One compound variant for each side and each alignment along it.
    """
    return [
        {
            "props": {"side": side, "align": align},
            "style": unchecked(placement(side, align, default_offset)),
        }
        for side, align in _AREAS
    ]


# What a popup of UI SDK has while it goes out: UI SDK keeps it open and in
# the page until its transitions end.
_ENDING = "[data-ending-style]"

# A popup UI SDK places: it sets where, the side the popup ended up on and
# the point of its anchor the popup opens from. The popup comes in from
# that side, and goes out the way it came.
SDK_PLACED: dict[str, Any] = {
    "transform_origin": "var(--transform-origin)",
    _FROM: {f"[data-side='{side}']": entry for side, entry in _ENTRY.items()},
    "opacity": {"default": 1, "@starting-style": 0, _ENDING: 0},
    "transform": {
        "default": "none",
        "@starting-style": f"var({_FROM})",
        _ENDING: f"var({_FROM})",
    },
    "transition_property": "opacity, transform",
    "transition_duration": {
        "default": "0s",
        _MOTION: {"default": "160ms", _ENDING: "100ms"},
    },
}

# A popup of UI SDK before a table draws it: what a native popover is not,
# placed by UI SDK where `placement` would put it.
SDK_POPUP: dict[str, Any] = {
    **{
        key: value
        for key, value in POPUP.items()
        if key
        not in (
            "position_try_fallbacks",
            "opacity",
            "transform",
            "transition_property",
            "transition_duration",
        )
    },
    **SDK_PLACED,
    "max_height": "var(--available-height)",
}


def sdk_popup(base: Mapping[str, Any]) -> dict[str, Any]:
    """Make the base style of a popup of UI SDK from the one of a native popover.

    Args:
        base: The base style of a native popover, made over ``POPUP``.

    Returns:
        The same style over ``SDK_POPUP``: what it took from ``POPUP`` is
        replaced, what it sets of its own stays.
    """
    return {
        **SDK_POPUP,
        **{
            key: value
            for key, value in base.items()
            if key not in POPUP or POPUP[key] != value
        },
    }


def placed(styles: ComponentStyles) -> ComponentStyles:
    """Make the side and the alignment variants of a style table of placed content.

    Args:
        styles: The style table.

    Returns:
        The table, with ``side`` and ``align`` as variants without styles.
    """
    return {
        **styles,
        "variants": {
            **styles.get("variants", {}),
            "side": {side: {} for side in ("top", "right", "bottom", "left")},
            "align": {align: {} for align in ("start", "center", "end")},
        },
    }
