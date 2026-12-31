"""SegmentedControl from Radix Themes."""

from __future__ import annotations

from collections.abc import Sequence
from types import SimpleNamespace
from typing import Any, ClassVar, Literal, cast

from reflex_base.components.component import field
from reflex_base.event import EventHandler
from reflex_base.vars.base import CustomVarOperationReturn, Var, var_operation
from reflex_base.vars.number import NumberVar
from reflex_base.vars.sequence import ArrayVar
from reflex_components_core.core.breakpoints import Responsive
from reflex_components_core.core.foreach import Foreach

from reflex_components_radix.themes.base import LiteralAccentColor, RadixThemesComponent

# Radix Themes only ships indicator CSS for this many items (radix-ui/themes#730).
_RADIX_MAX_ITEMS = 10


def on_value_change(
    value: Var[str | list[str]],
) -> tuple[Var[str | list[str]]]:
    """Handle the on_value_change event.

    Args:
        value: The value of the event.

    Returns:
        The value of the event.
    """
    return (value,)


def _item_count(children: Sequence[Any]) -> NumberVar | int | None:
    """Return the number of items, or None if the children shape isn't one we handle.

    Supports a single `rx.foreach` producing items, or a flat list of
    `SegmentedControlItem`.

    Args:
        children: Children of the `SegmentedControlRoot`.

    Returns:
        The number of items, or None.
    """
    if len(children) == 1 and isinstance(children[0], Foreach):
        return cast("ArrayVar", children[0].iterable).length()
    if all(isinstance(c, SegmentedControlItem) for c in children):
        return len(children)
    return None


@var_operation
def _indicator_rules(
    count: NumberVar | int,
) -> CustomVarOperationReturn[dict[str, dict[str, str]]]:
    """Build the CSS rules continuing Radix's indicator rules for more items.

    Radix has a width rule for n items and a translate rule for a checked item n.
    The last matching width rule wins, so it follows the number of rendered
    items. With a grid gap the offset stays below one gap, as in Radix's rules.
    Spanning one grid column would be exact, but `grid-column` cannot be
    animated. `nth-of-type` is used because Emotion warns about `nth-child`.

    Args:
        count: The number of items.

    Returns:
        Var yielding the object of CSS rules, empty when Radix's rules suffice.
    """
    return CustomVarOperationReturn.create(
        js_expression=(
            f"Object.fromEntries(Array.from({{length: ({count!s}) - {_RADIX_MAX_ITEMS}}}, "
            f"(_, i) => i + {_RADIX_MAX_ITEMS + 1}).flatMap((n) => ["
            '["& :where(.rt-SegmentedControlItem:nth-of-type(" + n + ")) '
            '~ .rt-SegmentedControlIndicator", {width: "calc(100% / " + n + ")"}], '
            "[\"& :where(.rt-SegmentedControlItem[data-state='on']:nth-of-type(\" + n + "
            '")) ~ .rt-SegmentedControlIndicator", '
            '{transform: "translateX(" + (n - 1) * 100 + "%)"}]]))'
        ),
        _var_type=dict[str, dict[str, str]],
    )


class SegmentedControlRoot(RadixThemesComponent):
    """Root element for a SegmentedControl component."""

    tag = "SegmentedControl.Root"

    size: Var[Responsive[Literal["1", "2", "3"]]] = field(
        doc='The size of the segmented control: "1" | "2" | "3"'
    )

    variant: Var[Literal["classic", "surface"]] = field(
        doc='Variant of button: "classic" | "surface"'
    )

    type: Var[Literal["single", "multiple"]] = field(
        doc='The type of the segmented control, either "single" for selecting one option or "multiple" for selecting multiple options.'
    )

    color_scheme: Var[LiteralAccentColor] = field(doc="Override theme color for button")

    radius: Var[Literal["none", "small", "medium", "large", "full"]] = field(
        doc='The radius of the segmented control: "none" | "small" | "medium" | "large" | "full"'
    )

    default_value: Var[str | Sequence[str]] = field(
        doc="The default value of the segmented control."
    )

    value: Var[str | Sequence[str]] = field(
        doc="The current value of the segmented control."
    )

    on_change: EventHandler[on_value_change] = field(
        doc="Handles the `onChange` event for the SegmentedControl component."
    )

    _rename_props = {"onChange": "onValueChange"}

    def add_style(self) -> dict[str, Any] | None:
        """Position the indicator for more items than Radix's CSS covers.

        Returns:
            Style for the indicator, or ``None`` when the item count is unknown or
            small enough for Radix's own rules.
        """
        count = _item_count(self.children)
        if count is None or (isinstance(count, int) and count <= _RADIX_MAX_ITEMS):
            return None
        # Radix always sets this class on the root. A plain "&" key would be
        # replaced by a user's own "&" or Var style. :where() adds no specificity,
        # so a user's own indicator style, which comes later, still wins.
        return {"&:where(.rt-SegmentedControlRoot)": _indicator_rules(count)}


class SegmentedControlItem(RadixThemesComponent):
    """An item in the SegmentedControl component."""

    tag = "SegmentedControl.Item"

    value: Var[str] = field(doc="The value of the item.")

    _valid_parents: ClassVar[list[str]] = ["SegmentedControlRoot"]


class SegmentedControl(SimpleNamespace):
    """SegmentedControl components namespace."""

    root = staticmethod(SegmentedControlRoot.create)
    item = staticmethod(SegmentedControlItem.create)


segmented_control = SegmentedControl()
