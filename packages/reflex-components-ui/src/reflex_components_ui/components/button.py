"""A button: UI SDK's ``Button``, in the look of Radix Themes.

UI SDK renders a native ``button``, keeps one that renders a link a link that
cannot navigate while disabled, and can keep a disabled button focusable.
"""

from __future__ import annotations

from typing import Any, ClassVar, Literal

from reflex_base.components.component import Component, field
from reflex_base.components.tags import CommonTag
from reflex_base.vars.base import LiteralVar, Var, VarData
from reflex_components_core.core.breakpoints import Responsive
from reflex_components_core.el import elements

from reflex_components_ui.base import Part
from reflex_components_ui.components._sdk import SDKPart, entry
from reflex_components_ui.components.spinner import leaves, while_loading
from reflex_components_ui.props import LiteralVariant, literal_value
from reflex_components_ui.style import ComponentStyles, StyleError
from reflex_components_ui.styles.button import BUTTON
from reflex_components_ui.themes import LiteralAccentColor, LiteralRadius

LiteralButtonSize = Literal["1", "2", "3", "4"]


def _either(first: Var | None, second: Var | None) -> Var | None:
    """Combine two flags, either of which may be left out.

    Args:
        first: A flag.
        second: Another one.

    Returns:
        Whether one of them is set, or None when neither is given.
    """
    if first is None or second is None:
        return second if first is None else first
    if isinstance(first, LiteralVar) and isinstance(second, LiteralVar):
        return LiteralVar.create(bool(first._var_value or second._var_value))
    return Var(
        f"({first!s} || {second!s})",
        _var_type=bool,
        _var_data=VarData.merge(first._get_all_var_data(), second._get_all_var_data()),
    )


class BaseButton(SDKPart, elements.Button):
    """What a button and an icon button share: the ``Button`` of UI SDK."""

    library = entry("button")

    tag = "Button"

    _renders_child: ClassVar[bool] = True

    as_child: Var[bool] = field(
        doc="Change the default rendered element for the one passed as a child, merging their props and behavior."
    )

    size: Var[Responsive[LiteralButtonSize]] = field(doc='Button size "1" - "4"')

    color_scheme: Var[LiteralAccentColor] = field(doc="Override theme color for button")

    high_contrast: Var[bool] = field(
        doc="Whether to render the button with higher contrast color against background"
    )

    radius: Var[LiteralRadius] = field(
        doc='Override theme radius for button: "none" | "small" | "medium" | "large" | "full"'
    )

    loading: Var[bool] = field(
        doc="If set, show an rx.spinner instead of the component children."
    )

    focusable_when_disabled: Var[bool] = field(
        doc="Keep a disabled button in the tab order, with aria-disabled in place of the native attribute, so that it can hold focus and host a tooltip that says why it is disabled. Presses still do nothing."
    )

    pending_announcement: Var[str] = field(
        doc='What screen readers hear once the button has been pending for a second, while a Promise its click handler returned runs. Defaults to "Loading"; an empty string says nothing.'
    )

    @classmethod
    def create(cls, *children, **props) -> Component:
        """Create a button, with a spinner over its children while it loads.

        Args:
            *children: The children of the button.
            **props: The props of the button.

        Returns:
            The button.
        """
        loading = props.get("loading")
        as_child = literal_value(props.get("as_child"))
        if isinstance(as_child, Var):
            msg = (
                f"{cls._display_name()}: as_child is bound to state, but the "  # pyright: ignore[reportAttributeAccessIssue]
                "element is chosen at compile time. Give it True or False, and "
                "choose between two components with rx.cond."
            )
            raise StyleError(msg)
        if loading is not None and not (isinstance(as_child, Var) or as_child):
            # As Radix Themes renders it: the children keep their place
            # without being shown, and are still read out.
            children = while_loading(
                loading,
                [
                    Part.create(
                        *children,
                        part="content",
                        tag="span",
                        custom_attrs={"aria-hidden": True},
                    ),
                    Part.create(*children, part="label", tag="span"),
                    Part.create(
                        Part.create(*leaves(), part="spinner", tag="span"),
                        part="overlay",
                        tag="span",
                    ),
                ],
                children,
            )
        if not as_child:
            # Rendered as its own element: UI SDK's `render` is not given.
            props["as_child"] = False
        return super().create(*children, **props)

    def _exclude_props(self) -> list[str]:
        """Keep the props that are not attributes off the element.

        Returns:
            The props read as styles, and the one that shows the spinner.
        """
        return [*super()._exclude_props(), "loading"]

    def _render(self, props: dict[str, Any] | None = None) -> CommonTag:
        """Render the button, disabled while it loads, and a submit button by default.

        Args:
            props: The props to render (if None, then use get_props).

        Returns:
            The tag. UI SDK says a disabled button in ``data-disabled``, which
            its styles select on, and makes a button ``type="button"`` unless
            told otherwise: it stays the submit button a native one is,
            unless a part of UI SDK, such as a trigger, renders it.
        """
        tag = super()._render(props)
        if (
            getattr(self, "type", None) is None
            and self._child is None  # pyright: ignore[reportAttributeAccessIssue]
            and not getattr(self, "_part_child", False)
        ):
            # A trigger that renders the button makes it a plain button.
            tag = tag.add_props(type="submit")
        disabled = _either(getattr(self, "disabled", None), self.loading)
        if disabled is None or (
            isinstance(disabled, LiteralVar) and not disabled._var_value
        ):
            return tag
        return tag.add_props(disabled=disabled)


class Button(BaseButton):
    """Trigger an action or event, such as submitting a form or displaying a dialog."""

    styles: ClassVar[ComponentStyles] = BUTTON

    variant: Var[LiteralVariant] = field(
        doc='Variant of button: "solid" | "soft" | "outline" | "ghost"'
    )


button = Button.create
