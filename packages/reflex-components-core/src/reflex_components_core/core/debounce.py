"""Wrapper around react-debounce-input."""

from __future__ import annotations

from typing import Any, ClassVar

from reflex_base.components.component import Component, field
from reflex_base.constants import EventTriggers
from reflex_base.event import EventHandler, no_args_event_spec
from reflex_base.style import Style
from reflex_base.utils import format
from reflex_base.vars import VarData
from reflex_base.vars.base import Var

DEFAULT_DEBOUNCE_TIMEOUT = 300


class DebounceInput(Component):
    """The DebounceInput component is used to buffer input events on the client side.

    It is intended to wrap various form controls and should be used whenever a
    fully-controlled input is needed to prevent lost input data when the backend
    is experiencing high latency.
    """

    library = "react-debounce-input@3.3.0"
    tag = "DebounceInput"
    is_default = True
    _is_form_control = True

    # DebounceInput is a class component: a plain ``ref`` resolves to the
    # instance (``_render`` strips it), and the real ``<input>`` is exposed
    # through ``inputRef``. Runtime-injected refs are routed there.
    _dom_ref_prop: ClassVar[str | None] = "input_ref"

    min_length: Var[int] = field(
        doc="Minimum input characters before triggering the on_change event"
    )

    debounce_timeout: Var[int] = field(
        default=Var.create(DEFAULT_DEBOUNCE_TIMEOUT),
        doc="Time to wait between end of input and triggering on_change",
    )

    force_notify_by_enter: Var[bool] = field(
        doc="If true, notify when Enter key is pressed"
    )

    force_notify_on_blur: Var[bool] = field(
        doc="If true, notify when form control loses focus"
    )

    value: Var[str | int | float] = field(
        doc="If provided, create a fully-controlled input"
    )

    input_ref: Var[str] = field(doc="The ref to attach to the created input")

    element: Var[type[Component]] = field(doc="The element to wrap")

    on_change: EventHandler[no_args_event_spec] = field(
        doc="Fired when the input value changes"
    )

    @classmethod
    def create(cls, *children: Component, **props: Any) -> Component:
        """Create a DebounceInput component.

        Carry first child props directly on this tag.

        Since react-debounce-input wants to create and manage the underlying
        input component itself, we carry all props, events, and styles from
        the child, and then neuter the child's render method so it produces no output.

        Args:
            *children: The child component to wrap.
            **props: The component props.

        Returns:
            The DebounceInput component.

        Raises:
            RuntimeError: unless exactly one child element is provided.
            ValueError: if the child element does not have an on_change handler.
        """
        if len(children) != 1:
            msg = (
                "Provide a single child for DebounceInput, such as rx.input() or "
                "rx.text_area()"
            )
            raise RuntimeError(msg)

        child = children[0]
        if "on_change" not in child.event_triggers:
            msg = "DebounceInput child requires an on_change handler"
            raise ValueError(msg)

        # Carry known props and event_triggers from the child.
        props_from_child = {
            p: getattr(child, p)
            for p in cls.get_props()
            if getattr(child, p, None) is not None
        }
        on_change = child.event_triggers[EventTriggers.ON_CHANGE]
        child_event_triggers_minus_on_change = {
            k: v
            for k, v in child.event_triggers.items()
            if k != EventTriggers.ON_CHANGE
        }
        props[EventTriggers.ON_CHANGE] = on_change
        props = {**props_from_child, **props}

        # Carry all other child props directly via custom_attrs
        other_props = {
            p: getattr(child, p)
            for p in child.get_props()
            if p not in props_from_child and getattr(child, p) is not None
        }
        props.setdefault("custom_attrs", {}).update(other_props, **child.custom_attrs)

        # Carry base Component props. Drop any keys from child.style that
        # collide with DebounceInput's own props — Reflex routes unknown child
        # kwargs (e.g. ``debounce_timeout`` passed through ``rx.input``) into
        # ``style``.
        debounce_input_prop_names = {
            format.to_camel_case(prop) for prop in cls.get_props()
        }
        cleaned_child_style = Style({
            k: v for k, v in child.style.items() if k not in debounce_input_prop_names
        })
        cleaned_child = child.copy_with(style=cleaned_child_style)
        props.setdefault("style", {}).update(cleaned_child_style)
        if child.class_name is not None:
            props["class_name"] = f"{props.get('class_name', '')} {child.class_name}"
        for prop_name in ("key", "special_props"):
            if getattr(child, prop_name) is not None:
                props[prop_name] = getattr(child, prop_name)
        child_ref = child.get_ref()
        if props.get("input_ref") is None and child_ref:
            props["input_ref"] = Var(_js_expr=child_ref, _var_type=str)
        if child.id is not None:
            props["id"] = child.id

        # Set the child element to wrap, including any imports/hooks from the child.
        props.setdefault(
            "element",
            Var(
                _js_expr=child._get_tag_name(),
                _var_type=type[Component],
                _var_data=VarData(
                    imports=child._get_imports(),
                    hooks=child._get_all_hooks(),
                ),
            ),
        )

        component = super().create(**props)
        outer_get_all_custom_code = component._get_all_custom_code
        return component.copy_with(
            children=child.children,
            event_triggers={
                **component.event_triggers,
                **child_event_triggers_minus_on_change,
            },
            _get_style=cleaned_child._get_style,
            _rename_props=cleaned_child._rename_props,
            _get_all_custom_code=lambda: (
                outer_get_all_custom_code() | child._get_all_custom_code()
            ),
        )

    def _render(self):
        return super()._render().remove_props("ref")


debounce_input = DebounceInput.create
