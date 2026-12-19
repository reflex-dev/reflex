"""A button: UI SDK's ``Button``, in the look of Radix Themes.

UI SDK renders a native ``button``, keeps one that renders a link a link that
cannot navigate while disabled, and can keep a disabled button focusable. It
makes a button ``type="button"`` unless told otherwise; a button in a form, or
tied to one with ``form``, is a submit button, as a native one is, unless a
trigger renders it: the plugin finds which while compiling the page, with
``mark_form_buttons``. A button in an ``rx.memo`` is compiled once for every
place the memo is used, so it is a submit button only with ``type="submit"``.
"""

from __future__ import annotations

from typing import Any, ClassVar, Literal

from reflex_base.components.component import BaseComponent, Component, field
from reflex_base.components.tags import CommonTag
from reflex_base.vars.base import LiteralVar, Var, VarData
from reflex_components_core.core.breakpoints import Responsive
from reflex_components_core.el import elements

from reflex_components_ui.base import Part, UIComponent
from reflex_components_ui.components._sdk import SDKPart, entry
from reflex_components_ui.components.spinner import leaves, while_loading
from reflex_components_ui.props import LiteralVariant, literal_value
from reflex_components_ui.style import ComponentStyles, StyleError
from reflex_components_ui.styles.button import BUTTON
from reflex_components_ui.themes import LiteralAccentColor, LiteralRadius

# The triggers of Radix Themes, which render their child with their props,
# and the components that render it with their class names and no type: the
# elements of rx.ui and the rest of Radix Themes.
try:
    from reflex_components_radix.themes.base import (
        RadixThemesComponent,
        RadixThemesTriggerComponent,
    )

    _RADIX_TRIGGERS: tuple[type, ...] = (RadixThemesTriggerComponent,)
    _TYPELESS: tuple[type, ...] = (UIComponent, RadixThemesComponent)
except ImportError:  # Without Radix Themes, there is no component of it.
    _RADIX_TRIGGERS = ()
    _TYPELESS = (UIComponent,)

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
        if loading is not None and not as_child:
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

    def _post_init(self, *args, **kwargs):
        """Initialize the button, as one that submits no form.

        Args:
            *args: Args to initialize the component.
            **kwargs: Kwargs to initialize the component.
        """
        # Whether the button is in a form, and no trigger renders it: set by
        # `mark_form_buttons` while the page compiles.
        self._submits = False
        super()._post_init(*args, **kwargs)

    def _exclude_props(self) -> list[str]:
        """Keep the props that are not attributes off the element.

        Returns:
            The props read as styles, and the one that shows the spinner.
        """
        return [*super()._exclude_props(), "loading"]

    def _render(self, props: dict[str, Any] | None = None) -> CommonTag:
        """Render the button, disabled while it loads.

        Args:
            props: The props to render (if None, then use get_props).

        Returns:
            The tag. UI SDK says a disabled button in ``data-disabled``, which
            its styles select on, and makes a button ``type="button"`` unless
            told otherwise: a button of a form submits it, as a native one does.
        """
        tag = super()._render(props)
        # A button of a form, or tied to one by its id, submits it unless it
        # is given a type, as a native one does.
        if getattr(self, "type", None) is None and (
            self._submits or getattr(self, "form", None) is not None
        ):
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


def _is_trigger(component: BaseComponent) -> bool:
    """Tell whether a component hands its child the props of a trigger.

    Args:
        component: A component inside a form.

    Returns:
        Whether it renders its child with props of its own, as a trigger of
        UI SDK, a Radix trigger or another component with ``as_child`` do:
        the button it renders takes its type from it. A layout element of
        rx.ui or of Radix Themes gives it none.
    """
    if isinstance(component, SDKPart):
        return component._child is not None  # pyright: ignore[reportAttributeAccessIssue]
    if isinstance(component, _RADIX_TRIGGERS):
        return True
    return (
        not isinstance(component, _TYPELESS)
        and literal_value(getattr(component, "as_child", None)) is True
    )


def mark_form_buttons(form: BaseComponent, marked: set[int]) -> None:
    """Make the buttons of a form submit it, unless a trigger renders them.

    A native button submits its form; UI SDK's is ``type="button"``. A button
    below a form, through any element, condition or list, is a submit button,
    and one a trigger renders below it is not: the trigger gives it a type.

    Args:
        form: The form.
        marked: The ids of the forms marked already, which this one and the
            forms inside it join.
    """

    def visit(component: BaseComponent, in_form: bool) -> None:
        """Mark the buttons of a component and of what it renders.

        Args:
            component: The component, below the form.
            in_form: Whether a form is around it with no trigger between.
        """
        if isinstance(component, elements.Form):
            marked.add(id(component))
            in_form = True
        elif _is_trigger(component):
            in_form = False
        if isinstance(component, BaseButton):
            component._submits = in_form
        for child in component.children:
            visit(child, in_form)
        if isinstance(component, Component):
            for prop_component in component._get_components_in_props():
                visit(prop_component, in_form)

    visit(form, True)
