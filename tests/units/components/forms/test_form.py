import logging
from typing import Any, NotRequired, TypedDict, TypeVar

import pytest
from reflex_base.components.component import Component
from reflex_base.event import EventChain, prevent_default
from reflex_base.utils.exceptions import (
    EventHandlerArgTypeMismatchError,
    EventHandlerValueError,
)
from reflex_base.utils.form import FormData
from reflex_base.vars.base import LiteralVar, Var
from reflex_components_core.core.debounce import DebounceInput
from reflex_components_core.el.elements.base import BaseHTML
from reflex_components_core.el.elements.forms import (
    AUTO_HEIGHT_JS,
    ENTER_KEY_SUBMIT_JS,
    Input,
    Textarea,
)
from reflex_components_core.el.elements.forms import Form as HTMLForm
from reflex_components_radix.primitives.form import Form, FormField, FormMessage

import reflex as rx
from reflex.compiler.utils import _root_only_custom_code

_T = TypeVar("_T")


def test_render_on_submit():
    """Test that on_submit event chain is rendered as a separate function."""
    submit_it = Var(
        _js_expr="submit_it",
        _var_type=EventChain,
    )
    f = Form.create(on_submit=submit_it)
    exp_submit_name = f"handleSubmit_{f.handle_submit_unique_name}"  # pyright: ignore [reportAttributeAccessIssue]
    assert f"onSubmit:{exp_submit_name}" in f.render()["props"]


def test_render_no_on_submit():
    """A form without on_submit should render a prevent_default handler."""
    f = Form.create()
    assert isinstance(f.event_triggers["on_submit"], EventChain)
    assert len(f.event_triggers["on_submit"].events) == 1
    assert f.event_triggers["on_submit"].events[0] == prevent_default


@pytest.mark.parametrize("form_factory", [HTMLForm.create, Form.create])
def test_on_submit_accepts_typed_dict_form_data(form_factory):
    """TypedDict-annotated submit handlers should be accepted."""

    class SignupData(TypedDict):
        name: str
        email: str

    class SignupState(rx.State):
        @rx.event
        def on_submit(self, form_data: SignupData):
            pass

    form = form_factory(
        Input.create(name="name"),
        Input.create(name="email"),
        on_submit=SignupState.on_submit,
    )

    assert isinstance(form.event_triggers["on_submit"], EventChain)


def test_on_submit_rejects_id_backed_typed_dict_form_data():
    """Static ids are not submitted, so they cannot satisfy TypedDict keys."""

    class SignupData(TypedDict):
        email_input: str

    class SignupState(rx.State):
        @rx.event
        def on_submit(self, form_data: SignupData):
            pass

    with pytest.raises(EventHandlerValueError) as excinfo:
        HTMLForm.create(
            Input.create(id="email_input"),
            on_submit=SignupState.on_submit,
        )
    assert str(excinfo.value) == (
        "Form field mismatch for on_submit handler "
        "`test_on_submit_rejects_id_backed_typed_dict_form_data.<locals>.SignupState"
        ".on_submit`.\n\n"
        "The handler expects form data matching `SignupData` with required fields:\n"
        '  - "email_input"\n\n'
        "Fields missing from the form:\n"
        '  - "email_input"\n\n'
        "Matching fields present in the form:\n"
        '  - "(none)"\n\n'
        "Hint: Add controls with matching static `name` values, or make the "
        "TypedDict fields optional."
    )


def test_on_submit_rejects_typed_dict_with_unresolved_field_types():
    """A TypedDict whose field types cannot be resolved fails at compile time."""

    class LooseData(TypedDict):
        tags: _T  # pyright: ignore[reportGeneralTypeIssues]

    class LooseState(rx.State):
        @rx.event
        def on_submit(self, form_data: LooseData):
            pass

    with pytest.raises(EventHandlerValueError, match=r"typing_extensions\.TypedDict"):
        HTMLForm.create(
            Input.create(name="tags"),
            id="loose",
            on_submit=LooseState.on_submit,
        )


class _SubmitState(rx.State):
    @rx.event
    def on_submit(self, form_data: dict):
        pass


def _id_only_warning(control_id: str) -> str:
    """Build the whole warning for a control with a static id but no name.

    Args:
        control_id: The control's id.

    Returns:
        The complete warning message.
    """
    return (
        f"The form control with id {control_id!r} has no `name`, so its value is "
        f"not included in the form data. Set `name={control_id!r}` to submit it; a "
        "checkbox or switch then submits 'on' or nothing rather than True or False, "
        "so read it as a `bool` field of a TypedDict to get a bool."
    )


def test_on_submit_warns_for_controls_with_only_an_id(caplog):
    """A control with a static id but no name is no longer submitted, so warn."""
    with caplog.at_level(logging.WARNING):
        HTMLForm.create(
            Input.create(id="only_id_input"),
            rx.checkbox(id="only_id_checkbox"),
            on_submit=_SubmitState.on_submit,
        )
    assert [record.getMessage() for record in caplog.records] == [
        _id_only_warning("only_id_input"),
        _id_only_warning("only_id_checkbox"),
    ]


def test_select_root_id_fallback(caplog):
    """Use a static root ID only when the trigger supplies no static ID."""
    with caplog.at_level(logging.WARNING):
        HTMLForm.create(
            rx.select.root(rx.select.trigger(), id="rootid"),
            rx.select.root(rx.select.trigger(), custom_attrs={"id": "attrid"}),
            rx.select.root(rx.select.trigger(id="visible"), id="ignored"),
            on_submit=_SubmitState.on_submit,
        )
    assert caplog.messages == [
        _id_only_warning(key) for key in ("rootid", "attrid", "visible")
    ]


def test_select_interpolated_id(caplog):
    """An interpolated ID cannot serve as a static name suggestion."""
    with caplog.at_level(logging.WARNING):
        HTMLForm.create(
            rx.select(["a"], id=f"s-{_SubmitState.router.page.path}"),
            on_submit=_SubmitState.on_submit,
        )
    assert not caplog.messages


def test_select_empty_id(caplog):
    """An empty ID cannot supply a submission name."""
    with caplog.at_level(logging.WARNING):
        HTMLForm.create(rx.select(["a"], id=""), on_submit=_SubmitState.on_submit)
    assert not caplog.messages


def test_select_submission_names(caplog):
    """Only the root names a select, even when fields or triggers have names."""
    shared = rx.select(["US"], id="country")
    with caplog.at_level(logging.WARNING):
        for field_name in ("shipping", "billing"):
            caplog.clear()
            Form.create(
                rx.form.field(
                    rx.form.label("Country"),
                    rx.box(shared),
                    rx.form.control(rx.el.select(id="native")),
                    rx.form.field(
                        rx.select(["US"], name="override"),
                        rx.select(["US"], name="inner", id="named"),
                        name="inner",
                    ),
                    name=field_name,
                ),
                on_submit=_SubmitState.on_submit,
            )
            assert caplog.messages == [_id_only_warning("country")]

        caplog.clear()
        Form.create(
            shared,
            rx.select(["US"]),
            rx.select(["US"], id="empty", name=""),
            rx.select(["US"], id="dynamic", name=_SubmitState.router.page.path),
            rx.select(["US"], id="disabled", disabled=True),
            rx.select.root(
                rx.select.trigger(id="disabled_attr"), custom_attrs={"disabled": True}
            ),
            rx.select.root(
                rx.select.trigger(id="trigger"),
                name="ignored",
                custom_attrs={"name": ""},
            ),
            on_submit=_SubmitState.on_submit,
        )
        assert caplog.messages == [
            _id_only_warning(control_id)
            for control_id in ("country", "empty", "trigger")
        ]


def test_select_without_form_data_handler(caplog):
    """An id alone needs no warning when no handler reads the data."""
    with caplog.at_level(logging.WARNING):
        control = rx.select(["US"], id="unsubmitted")
        Form.create(control)
        Form.create(control, on_submit=rx.console_log("submitted"))
    assert caplog.records == []


def test_on_submit_warns_for_select_with_only_an_id(caplog):
    """rx.select moves its id onto the trigger, but the select is still unnamed."""
    with caplog.at_level(logging.WARNING):
        HTMLForm.create(
            rx.select(["apple", "grape"], id="only_id_select"),
            rx.select(["apple", "grape"], id="named_select", name="named_select"),
            rx.select(["apple", "grape"], custom_attrs={"id": "attrs_id_select"}),
            rx.select(["apple"], id="original", custom_attrs={"id": "rendered"}),
            rx.select(
                ["apple"],
                id="hidden",
                custom_attrs={"id": _SubmitState.router.page.path},
            ),
            rx.select.root(
                rx.cond(
                    _SubmitState.is_hydrated,
                    rx.select.trigger(id="nested_trigger_select"),
                ),
                rx.select.content(rx.select.item("apple", value="apple")),
            ),
            rx.select.root(
                rx.cond(
                    _SubmitState.is_hydrated,
                    rx.select.trigger(),
                    rx.select.trigger(id="fallback_select"),
                ),
            ),
            rx.select.root(
                rx.cond(
                    _SubmitState.is_hydrated,
                    rx.select.trigger(id=_SubmitState.router.page.path),
                    rx.select.trigger(custom_attrs={"id": "static_select"}),
                ),
            ),
            rx.select(["apple", "grape"], id=_SubmitState.router.page.path),
            rx.select.root(
                rx.select.content(
                    rx.select(["apple"], id="inner_select", name="inner_select")
                ),
            ),
            rx.select.root(
                rx.box(rx.select(["apple"], id="boxed_select")),
                rx.select.content(rx.select.item("apple", value="apple")),
            ),
            on_submit=_SubmitState.on_submit,
        )
    assert [record.getMessage() for record in caplog.records] == [
        _id_only_warning("only_id_select"),
        _id_only_warning("attrs_id_select"),
        _id_only_warning("rendered"),
        _id_only_warning("nested_trigger_select"),
        _id_only_warning("fallback_select"),
        _id_only_warning("static_select"),
        _id_only_warning("boxed_select"),
    ]


def _native_control(tag: str) -> Component:
    """Create a custom component rendering a native form control.

    Args:
        tag: The native element.

    Returns:
        The component, with an id but no name.
    """

    class NativeControl(BaseHTML):
        pass

    NativeControl.tag = tag
    return NativeControl.create(id=f"native_{tag}")


def _opted_in_control() -> Component:
    """Create a custom component that opts in as a form control.

    Returns:
        The component, with an id but no name.
    """

    class CustomControl(rx.Component):
        tag = "CustomControl"
        _is_form_control = True

    return CustomControl.create(id="custom_control")


def _memoized_control() -> Component:
    """Create a component whose memoized type is a form control.

    Returns:
        The component, with an id but no name.
    """

    class MemoizedInput(Input):
        _is_form_control = False
        _wrapped_component_type = Input

    return MemoizedInput.create(id="memoized_input")


@pytest.mark.parametrize(
    ("control", "control_id"),
    [
        (lambda: _native_control("input"), "native_input"),
        (lambda: _native_control("select"), "native_select"),
        (lambda: _native_control("textarea"), "native_textarea"),
        (_opted_in_control, "custom_control"),
        (_memoized_control, "memoized_input"),
        (
            lambda: DebounceInput.create(
                Input.create(id="debounced_input", on_change=rx.console_log)
            ),
            "debounced_input",
        ),
    ],
)
def test_on_submit_warns_for_custom_controls_with_only_an_id(
    control, control_id, caplog
):
    """Custom, memoized and debounced controls count as form controls."""
    with caplog.at_level(logging.WARNING):
        HTMLForm.create(control(), on_submit=_SubmitState.on_submit)
    (record,) = caplog.records
    assert record.getMessage() == _id_only_warning(control_id)


@pytest.mark.parametrize(
    "control",
    [
        lambda: Input.create(id="named_input", name="named_input"),
        lambda: Input.create(id="submit_input", type="submit"),
        lambda: Input.create(id=Var(_js_expr="dynamic_id", _var_type=str)),
        lambda: rx.button("Submit", id="submit_button"),
        lambda: rx.text("Email", id="email_label"),
        lambda: rx.box(Input.create(name="wrapped_input"), id="input_wrapper"),
        lambda: Input.create(id="disabled_input", disabled=True),
        lambda: DebounceInput.create(
            Input.create(
                id="debounced_named", name="debounced_named", on_change=rx.console_log
            )
        ),
        lambda: DebounceInput.create(
            Input.create(
                id="debounced_disabled", disabled=True, on_change=rx.console_log
            )
        ),
    ],
)
def test_on_submit_does_not_warn_for_submitted_or_valueless_controls(control, caplog):
    """Named, disabled and value-less controls and dynamic ids need no warning."""
    with caplog.at_level(logging.WARNING):
        HTMLForm.create(control(), on_submit=_SubmitState.on_submit)
    assert caplog.records == []


def test_form_without_form_data_handler_does_not_warn(caplog):
    """A form whose submit handler takes no form data has nothing to miss."""
    with caplog.at_level(logging.WARNING):
        HTMLForm.create(Input.create(id="unsubmitted_input"))
    assert caplog.records == []


@pytest.mark.parametrize(
    "control",
    [
        lambda: rx.form.control(rx.input(id="field_input"), as_child=True),
        # Without a child, the form control renders the input itself.
        lambda: rx.form.control(id="field_control"),
        lambda: rx.form.control(
            rx.debounce_input(rx.input(id="field_debounced", on_change=rx.console_log)),
            as_child=True,
        ),
        lambda: rx.form.control(
            rx.input(id="named_control_input"), name="other", as_child=True
        ),
    ],
)
def test_on_submit_does_not_warn_for_controls_named_by_form_field(control, caplog):
    """A form control submits under the name of its form field."""
    with caplog.at_level(logging.WARNING):
        Form.create(
            rx.form.field(
                rx.flex(rx.form.label("Field"), control()),
                name="field",
            ),
            on_submit=_SubmitState.on_submit,
        )
    assert caplog.records == []


@pytest.mark.parametrize(
    ("control", "control_id"),
    [
        # Only a form control takes the form field's name.
        (
            lambda: rx.form.field(rx.checkbox(id="stray_checkbox"), name="field"),
            "stray_checkbox",
        ),
        (lambda: rx.form.control(id="bare_control"), "bare_control"),
        # The form control names the input it renders, not one nested in it.
        (
            lambda: rx.form.field(
                rx.form.control(
                    rx.input(
                        rx.input.slot(rx.el.input(id="slot_input", type="hidden"))
                    ),
                    as_child=True,
                ),
                name="field",
            ),
            "slot_input",
        ),
    ],
)
def test_on_submit_warns_for_controls_not_named_by_a_form_field(
    control, control_id, caplog
):
    """A form field names nothing but the controls its form controls render."""
    with caplog.at_level(logging.WARNING):
        Form.create(control(), on_submit=_SubmitState.on_submit)
    (record,) = caplog.records
    assert record.getMessage() == _id_only_warning(control_id)


@pytest.mark.parametrize(
    "control",
    [
        lambda: rx.input(),
        lambda: rx.input(
            value=Var(_js_expr="typed", _var_type=str), on_change=rx.console_log
        ),
        lambda: rx.debounce_input(rx.input(on_change=rx.console_log)),
        lambda: rx.text_area(),
        lambda: rx.el.input(),
        lambda: rx.el.textarea(),
        lambda: rx.el.select(rx.el.option("Apple", value="apple")),
    ],
)
@pytest.mark.parametrize("props", [{}, {"as_child": True}, {"as_child": False}])
def test_form_control_renders_native_controls_as_child(control, props):
    """A form control renders a component backed by a native form control."""
    form_control = rx.form.control(control(), **props)
    assert form_control.render()["props"] == ["asChild:true", 'className:"Control "']


@pytest.mark.parametrize(
    "control",
    [
        lambda: rx.checkbox(),
        lambda: rx.select(["apple"]),
        lambda: rx.switch(),
        lambda: rx.box(),
    ],
)
def test_form_control_rejects_other_components(control):
    """A form control composes with nothing but native form controls."""
    child = control()
    with pytest.raises(TypeError) as excinfo:
        rx.form.control(child)
    assert str(excinfo.value) == (
        "The child of rx.form.control must render a native form control: "
        "rx.input, rx.text_area, rx.debounce_input, rx.el.input, rx.el.select or "
        f"rx.el.textarea, not {type(child).__name__}. Radix forms do not compose "
        "with other controls such as rx.checkbox or rx.select; give those a "
        "`name` and place them under rx.form.root or rx.form.field instead."
    )


def test_form_control_name_is_passed_to_radix_and_names_its_child():
    """A form control's own name reaches Radix and replaces the field's name."""

    class OtherData(TypedDict):
        other: str

    class OtherState(rx.State):
        @rx.event
        def on_submit(self, form_data: OtherData):
            pass

    control = rx.form.control(rx.input(), name="other", as_child=True)
    assert control.render()["props"] == [
        "asChild:true",
        'className:"Control "',
        'name:"other"',
    ]
    assert control.style == {}
    Form.create(
        rx.form.field(control, name="email"),
        on_submit=OtherState.on_submit,
    )


@pytest.mark.parametrize(
    "field_props",
    [
        {},
        {"name": None},
        {"name": ""},
        {"name": "email", "custom_attrs": {"name": ""}},
    ],
)
@pytest.mark.parametrize(
    ("part", "part_name"),
    [
        (lambda: rx.form.label("Email"), "label"),
        (lambda: rx.form.control(rx.input()), "control"),
        # Radix does not look at the name of the child it renders.
        (lambda: rx.form.control(rx.input(name="email")), "control"),
        (lambda: rx.form.message("Required"), "message"),
        (lambda: rx.form.validity_state(), "validity_state"),
        (lambda: rx.flex(rx.form.label("Email")), "label"),
        (
            lambda: rx.cond(Var(_js_expr="shown"), rx.form.message("Required")),
            "message",
        ),
    ],
)
def test_form_field_without_name_rejects_parts_needing_one(
    part, part_name, field_props
):
    """Radix throws in the browser for an unnamed part, so fail at compile time."""
    with pytest.raises(ValueError) as excinfo:
        rx.form.field(part(), **field_props)
    assert str(excinfo.value) == (
        f"rx.form.{part_name} takes its `name` from the enclosing rx.form.field, "
        'which has none. Set one, such as `rx.form.field(..., name="email")`.'
    )


@pytest.mark.parametrize(
    ("part", "part_name"),
    [
        (rx.form.label, "label"),
        (rx.form.message, "message"),
        (rx.form.validity_state, "validity_state"),
    ],
)
@pytest.mark.parametrize(
    "props",
    [
        {"name": ""},
        {"name": LiteralVar.create("")},
        {"name": "email", "custom_attrs": {"name": ""}},
    ],
)
def test_empty_part_name_overrides_field_name(part, part_name, props):
    """An empty name prevents Radix from inheriting even a named field."""
    with pytest.raises(ValueError) as excinfo:
        rx.form.field(part(**props), name="email")
    assert str(excinfo.value) == (
        f"rx.form.{part_name} received an empty `name`. "
        "Omit it to inherit the field name or pass a non-empty name."
    )


def test_empty_control_name_falls_back_to_field_name():
    """Only FormControl falls back to its field for an empty string."""
    control = rx.form.control(rx.input(), name="")
    assert isinstance(rx.form.field(control, name="email"), FormField)
    with pytest.raises(ValueError) as excinfo:
        rx.form.field(control)
    assert str(excinfo.value) == (
        "rx.form.control takes its `name` from the enclosing rx.form.field, "
        'which has none. Set one, such as `rx.form.field(..., name="email")`.'
    )


@pytest.mark.parametrize(
    "create_field",
    [
        lambda: rx.form.field(),
        lambda: rx.form.field(rx.form.label(name=None), name="email"),
        lambda: rx.form.field(
            rx.form.message(name=Var(_js_expr="field", _var_type=str))
        ),
        lambda: rx.form.field(rx.form.label(name="", custom_attrs={"name": "email"})),
        lambda: rx.form.field(rx.input(name="email")),
        lambda: rx.form.field(
            rx.form.label("Email", name="email"),
            rx.form.control(rx.input(), name="email"),
            rx.form.message("Required", name="email"),
            rx.form.validity_state(name="email"),
        ),
        lambda: rx.form.field(
            rx.form.label("Email"), name=Var(_js_expr="dynamic_name", _var_type=str)
        ),
        lambda: rx.form.field(rx.form.label("Email"), custom_attrs={"name": "email"}),
        lambda: rx.form.field(
            rx.form.validity_state(custom_attrs={"name": "email"}),
        ),
        # Custom attributes override the prop.
        lambda: rx.form.field(
            rx.form.label("Email"), name="", custom_attrs={"name": "email"}
        ),
        # The nested field names its own parts.
        lambda: rx.form.field(rx.form.field(rx.form.label("Email"), name="email")),
    ],
)
def test_form_field_accepts_parts_with_a_name(create_field):
    """A field needs no name when every part in it has one, or may at runtime."""
    assert isinstance(create_field(), FormField)


@pytest.mark.usefixtures("preserve_memo_registries")
def test_form_field_without_name_accepts_parts_passed_to_a_memo():
    """A memo's body may render its children in a named field, so do not reject."""

    @rx.memo
    def memoized_form_field(children: rx.Var[rx.Component]) -> rx.Component:
        return rx.form.field(children, name="email")

    form_field = rx.form.field(memoized_form_field(rx.form.label("Email")))
    assert isinstance(form_field, FormField)


@pytest.mark.parametrize(
    ("create_part", "class_name"),
    [
        (rx.form.field, "Field "),
        (rx.form.label, "Label "),
        (rx.form.control, "Control "),
        (rx.form.message, "Message "),
        (rx.form.validity_state, "Validitystate "),
    ],
)
def test_form_part_name_is_passed_to_radix(create_part, class_name):
    """Every part reads its name from a prop, not from its style."""
    part = create_part(name="email")
    assert part.render()["props"] == [f'className:"{class_name}"', 'name:"email"']
    assert part.style == {}


def test_on_submit_typed_dict_accepts_form_field_name():
    """A form field's name fills a TypedDict field for the control it names."""

    class EmailData(TypedDict):
        email: str

    class EmailState(rx.State):
        @rx.event
        def on_submit(self, form_data: EmailData):
            pass

    def email_form(field_name: str | Var, **control_props) -> Component:
        return Form.create(
            rx.form.field(
                rx.form.control(rx.input(type="email"), as_child=True, **control_props),
                name=field_name,
            ),
            on_submit=EmailState.on_submit,
        )

    email_form("email")
    email_form("email", name="")
    email_form("wrong_field", name="wrong_control", custom_attrs={"name": "email"})
    email_form("email", name="wrong_control", custom_attrs={"name": ""})
    Form.create(
        rx.form.field(
            rx.form.control(),
            name="wrong_field",
            custom_attrs={"name": "email"},
        ),
        on_submit=EmailState.on_submit,
    )
    # A dynamic field name could resolve to "email" at runtime.
    email_form(Var(_js_expr="dynamic_name", _var_type=str))
    with pytest.raises(EventHandlerValueError) as overridden:
        email_form("email", name="email", custom_attrs={"name": "wrong_field"})
    with pytest.raises(EventHandlerValueError) as excinfo:
        email_form("wrong_field")
    assert str(overridden.value) == str(excinfo.value)
    assert str(excinfo.value) == (
        "Form field mismatch for on_submit handler "
        "`test_on_submit_typed_dict_accepts_form_field_name.<locals>.EmailState"
        ".on_submit`.\n\n"
        "The handler expects form data matching `EmailData` with required fields:\n"
        '  - "email"\n\n'
        "Fields missing from the form:\n"
        '  - "email"\n\n'
        "Matching fields present in the form:\n"
        '  - "(none)"\n\n'
        "Hint: Add controls with matching static `name` values, or make the "
        "TypedDict fields optional."
    )


def test_on_submit_accepts_typed_dict_with_unresolvable_field_types():
    """A field type that cannot be resolved, as under TYPE_CHECKING, still compiles."""

    class OrderData(TypedDict):
        name: str
        amount: "Decimal"  # noqa: F821 # pyright: ignore[reportUndefinedVariable]
        tip: "NotRequired[Decimal]"  # noqa: F821 # pyright: ignore[reportUndefinedVariable]
        fee: "NotRequired[billing.Money]"  # noqa: F821 # pyright: ignore[reportUndefinedVariable]
        tags: "Seq[str]"  # noqa: F821 # pyright: ignore[reportUndefinedVariable]

    class OrderState(rx.State):
        @rx.event
        def on_submit(self, form_data: OrderData):
            pass

    HTMLForm.create(
        Input.create(name="name"),
        Input.create(name="amount"),
        Input.create(name="tags"),
        on_submit=OrderState.on_submit,
    )
    with pytest.raises(EventHandlerValueError, match="amount"):
        HTMLForm.create(Input.create(name="name"), on_submit=OrderState.on_submit)


def test_on_submit_typed_dict_ignores_dynamic_ids():
    """A dynamic id cannot contribute a form_data key, so validation still runs."""

    class SignupData(TypedDict):
        email: str

    class SignupState(rx.State):
        @rx.event
        def on_submit(self, form_data: SignupData):
            pass

    with pytest.raises(EventHandlerValueError):
        HTMLForm.create(
            Input.create(id=Var(_js_expr="dynamic_id", _var_type=str)),
            on_submit=SignupState.on_submit,
        )


@pytest.mark.parametrize("form_factory", [HTMLForm.create, Form.create])
def test_on_submit_collects_form_data_by_name_only(form_factory):
    """The submit handler reads FormData by name and never reads id refs."""
    form = form_factory(
        Input.create(id="email_input", name="email"),
        on_submit=Var(_js_expr="submit_it", _var_type=EventChain),
    )
    assert form.add_hooks() == [
        f"""
    const handleSubmit_{form.handle_submit_unique_name} = useCallback((ev) => {{
        const $form = ev.target
        ev.preventDefault()
        const form_data = getFormData($form);

        (((...args) => (submit_it(...args)))(ev));

        if (false) {{
            $form.reset()
        }}
    }})
    """
    ]


def test_on_submit_accepts_typed_dict_with_optional_fields():
    """Optional TypedDict keys should not be required in the form."""

    class SignupData(TypedDict):
        email: str
        nickname: NotRequired[str]

    class SignupState(rx.State):
        @rx.event
        def on_submit(self, form_data: SignupData):
            pass

    # RED: without NotRequired handling, nickname would be treated as required
    # and the form below (which only has "email") would raise.
    form = HTMLForm.create(
        Input.create(name="email"),
        on_submit=SignupState.on_submit,
    )
    assert isinstance(form.event_triggers["on_submit"], EventChain)

    # Prove validation is active: a truly missing required field still raises.
    class StrictData(TypedDict):
        email: str
        nickname: str

    class StrictState(rx.State):
        @rx.event
        def on_submit(self, form_data: StrictData):
            pass

    with pytest.raises(EventHandlerValueError):
        HTMLForm.create(
            Input.create(name="email"),
            on_submit=StrictState.on_submit,
        )


def test_on_submit_typed_dict_accepts_debounced_control_name():
    """A debounced control's name, carried in its custom attributes, fills a field."""

    class EmailData(TypedDict):
        email: str

    class EmailState(rx.State):
        @rx.event
        def on_submit(self, form_data: EmailData):
            pass

    HTMLForm.create(
        DebounceInput.create(Input.create(name="email", on_change=rx.console_log)),
        on_submit=EmailState.on_submit,
    )


def test_on_submit_typed_dict_list_field_accepts_bracketed_control_name():
    """A required list field is filled by controls named ``name[]``."""

    class TagsData(TypedDict):
        tags: list[str]
        pick: str

    class TagsState(rx.State):
        @rx.event
        def on_submit(self, form_data: TagsData):
            pass

    HTMLForm.create(
        Input.create(name="tags[]"),
        Input.create(name="pick"),
        on_submit=TagsState.on_submit,
    )
    # Only a list field takes the bracketed name.
    with pytest.raises(EventHandlerValueError, match="pick"):
        HTMLForm.create(
            Input.create(name="tags"),
            Input.create(name="pick[]"),
            on_submit=TagsState.on_submit,
        )


def test_on_submit_allows_extra_typed_dict_form_fields():
    """Forms may include more fields than the TypedDict requires."""

    class SignupData(TypedDict):
        email: str

    class SignupState(rx.State):
        @rx.event
        def on_submit(self, form_data: SignupData):
            pass

    form = HTMLForm.create(
        Input.create(name="email"),
        Input.create(name="nickname"),
        on_submit=SignupState.on_submit,
    )

    assert isinstance(form.event_triggers["on_submit"], EventChain)


def test_on_submit_resolves_typed_dict_after_bound_args():
    """The final submit payload parameter should still resolve after binding args."""

    class SignupData(TypedDict):
        email: str

    class SignupState(rx.State):
        @rx.event
        def on_submit(self, source: str, form_data: SignupData):
            pass

    form = HTMLForm.create(
        Input.create(name="email"),
        on_submit=SignupState.on_submit("marketing"),  # pyright: ignore [reportCallIssue]
    )

    assert isinstance(form.event_triggers["on_submit"], EventChain)


def test_on_submit_typed_dict_missing_fields_raises_helpful_error():
    """Missing required TypedDict keys should produce a focused compile-time error."""

    class SignupData(TypedDict):
        fname: str
        lname: str
        email: str

    class SignupState(rx.State):
        @rx.event
        def on_submit(self, form_data: SignupData):
            pass

    with pytest.raises(EventHandlerValueError) as err:
        HTMLForm.create(
            Input.create(name="email"),
            on_submit=SignupState.on_submit,
        )

    error = str(err.value)
    assert "Form field mismatch for on_submit handler" in error
    assert "SignupState.on_submit" in error
    assert "SignupData" in error
    assert '"fname"' in error
    assert '"lname"' in error
    assert '"email"' in error
    assert "Matching fields present in the form" in error


def test_on_submit_accepts_typed_dict_with_inherited_optional_fields():
    """Inherited optional TypedDict keys should remain optional."""

    class BaseSignupData(TypedDict, total=False):
        nickname: str

    class SignupData(BaseSignupData):
        email: str

    class SignupState(rx.State):
        @rx.event
        def on_submit(self, form_data: SignupData):
            pass

    # RED: without proper inheritance handling, nickname (from the total=False
    # parent) would be treated as required, and this form would raise.
    form = HTMLForm.create(
        Input.create(name="email"),
        on_submit=SignupState.on_submit,
    )
    assert isinstance(form.event_triggers["on_submit"], EventChain)

    # Prove the inherited field IS accepted when provided.
    form_with_both = HTMLForm.create(
        Input.create(name="email"),
        Input.create(name="nickname"),
        on_submit=SignupState.on_submit,
    )
    assert isinstance(form_with_both.event_triggers["on_submit"], EventChain)


@pytest.mark.parametrize(
    "annotation",
    [
        FormData,
        FormData[str, Any],
        FormData[str, str],
        FormData[str, str] | None,
        rx.form.FormData,
    ],
)
@pytest.mark.parametrize("form_factory", [HTMLForm.create, Form.create])
def test_on_submit_accepts_form_data_annotation(form_factory, annotation, caplog):
    """FormData-annotated submit handlers are accepted without a mismatch warning."""

    class TagsState(rx.State):
        @rx.event
        def on_submit(self, form_data: annotation):  # pyright: ignore[reportInvalidTypeForm]
            pass

    with caplog.at_level(logging.WARNING):
        form = form_factory(
            Input.create(name="tag"),
            on_submit=TagsState.on_submit,
        )

    assert isinstance(form.event_triggers["on_submit"], EventChain)
    assert "intentionally ignored" not in caplog.text


@pytest.mark.parametrize(
    "control",
    [
        lambda: rx.checkbox("Subscribe", name="subscribe"),
        lambda: rx.switch(name="subscribe"),
        lambda: Input.create(type="checkbox", name="subscribe"),
    ],
)
def test_on_submit_typed_dict_bool_field_accepts_toggle_controls(control):
    """Checkboxes and switches satisfy a required TypedDict bool field."""

    class PrefsData(TypedDict):
        subscribe: bool

    class PrefsState(rx.State):
        @rx.event
        def on_submit(self, form_data: PrefsData):
            pass

    form = HTMLForm.create(control(), on_submit=PrefsState.on_submit)
    assert isinstance(form.event_triggers["on_submit"], EventChain)


def test_form_data_is_exported_on_the_form_namespace():
    """Apps annotate form data with rx.form.FormData."""
    assert rx.form.FormData is FormData


def test_on_submit_rejects_non_mapping_form_data():
    """A non-mapping annotation is a type mismatch, not a failed comparison."""

    class TagsState(rx.State):
        @rx.event
        def on_submit(self, form_data: list[str]):
            pass

    with pytest.raises(EventHandlerArgTypeMismatchError):
        HTMLForm.create(on_submit=TagsState.on_submit)  # pyright: ignore[reportArgumentType]


def test_on_submit_accepts_controls_associated_via_form_attribute():
    """Controls associated via the HTML form attribute should not fail validation."""

    class SignupData(TypedDict):
        email: str

    class SignupState(rx.State):
        @rx.event
        def on_submit(self, form_data: SignupData):
            pass

    # RED: without the form-id escape hatch, this would raise
    # EventHandlerValueError because the form has no child inputs
    # matching the TypedDict's required "email" field.
    # (The input is associated externally via form="signup".)
    form = HTMLForm.create(
        id="signup",
        on_submit=SignupState.on_submit,
    )
    Input.create(name="email", form="signup")

    assert isinstance(form.event_triggers["on_submit"], EventChain)

    # Verify it WOULD fail without the id (proving the escape hatch matters).
    with pytest.raises(EventHandlerValueError):
        HTMLForm.create(
            on_submit=SignupState.on_submit,
        )


def test_on_submit_typed_dict_skips_dynamic_field_identifiers():
    """Dynamic field names should skip strict validation instead of raising."""

    class SignupData(TypedDict):
        email: str

    class SignupState(rx.State):
        @rx.event
        def on_submit(self, form_data: SignupData):
            pass

    # RED: without the dynamic-field escape hatch, this would raise
    # because "email" isn't statically present.  The dynamic Var name
    # could resolve to "email" at runtime, so validation must be skipped.
    form = HTMLForm.create(
        Input.create(name=Var(_js_expr="dynamic_name", _var_type=str)),
        on_submit=SignupState.on_submit,
    )

    assert isinstance(form.event_triggers["on_submit"], EventChain)

    # Verify it WOULD fail with a static non-matching name.
    with pytest.raises(EventHandlerValueError):
        HTMLForm.create(
            Input.create(name="wrong_field"),
            on_submit=SignupState.on_submit,
        )


def test_textarea_enter_key_submit_emits_helper():
    """`enter_key_submit=True` must inject the onKeyDown helper into the page."""
    ta = Textarea.create(enter_key_submit=True)
    assert ENTER_KEY_SUBMIT_JS in _root_only_custom_code(ta)


def test_textarea_auto_height_emits_helper():
    """`auto_height=True` must inject the onInput helper into the page."""
    ta = Textarea.create(auto_height=True)
    assert AUTO_HEIGHT_JS in _root_only_custom_code(ta)


def test_textarea_without_features_emits_no_helpers():
    """A bare textarea should not pull in either helper snippet."""
    collected = _root_only_custom_code(Textarea.create())
    assert ENTER_KEY_SUBMIT_JS not in collected
    assert AUTO_HEIGHT_JS not in collected


def test_form_message_force_match_requires_match():
    """force_match is only rendered when match is set, since Radix ignores it otherwise."""
    props = FormMessage.create("msg", name="field", force_match=True).render()["props"]
    assert not any(prop.startswith("forceMatch") for prop in props)

    props = FormMessage.create(
        "msg", name="field", match="valueMissing", force_match=True
    ).render()["props"]
    assert "forceMatch:true" in props


def test_on_submit_typed_dict_ignores_controls_in_disabled_fieldset():
    """Static disabled fieldsets omit controls except in the first direct legend."""

    class EmailData(TypedDict):
        email: str

    class EmailState(rx.State):
        @rx.event
        def on_submit(self, form_data: EmailData):
            pass

    # Disabled fieldset with no legend omits the field.
    with pytest.raises(EventHandlerValueError, match='"email"'):
        HTMLForm.create(
            rx.el.fieldset(rx.el.input(name="email"), disabled=True),
            on_submit=EmailState.on_submit,
        )

    # custom_attrs={"disabled": True} disables the fieldset too.
    with pytest.raises(EventHandlerValueError, match='"email"'):
        HTMLForm.create(
            rx.el.fieldset(rx.el.input(name="email"), custom_attrs={"disabled": True}),
            on_submit=EmailState.on_submit,
        )

    # First direct legend remains enabled (even after non-legend children).
    HTMLForm.create(
        rx.el.fieldset(
            rx.el.input(name="other"),
            rx.el.legend(rx.el.input(name="email")),
            disabled=True,
        ),
        on_submit=EmailState.on_submit,
    )

    # Second direct legend is still disabled.
    with pytest.raises(EventHandlerValueError, match='"email"'):
        HTMLForm.create(
            rx.el.fieldset(
                rx.el.legend(rx.el.input(name="other")),
                rx.el.legend(rx.el.input(name="email")),
                disabled=True,
            ),
            on_submit=EmailState.on_submit,
        )

    # Nested (non-direct) legend does not exempt descendants.
    with pytest.raises(EventHandlerValueError, match='"email"'):
        HTMLForm.create(
            rx.el.fieldset(
                rx.el.div(rx.el.legend(rx.el.input(name="email"))),
                disabled=True,
            ),
            on_submit=EmailState.on_submit,
        )

    # Another enabled control with the same name still satisfies the contract.
    HTMLForm.create(
        rx.el.fieldset(rx.el.input(name="email"), disabled=True),
        rx.el.input(name="email"),
        on_submit=EmailState.on_submit,
    )

    # Nested disabled fieldset inside outer first legend still disables its body,
    # while keeping its own first legend enabled.
    with pytest.raises(EventHandlerValueError, match='"email"'):
        HTMLForm.create(
            rx.el.fieldset(
                rx.el.legend(rx.el.fieldset(rx.el.input(name="email"), disabled=True)),
                disabled=True,
            ),
            on_submit=EmailState.on_submit,
        )
    HTMLForm.create(
        rx.el.fieldset(
            rx.el.legend(
                rx.el.fieldset(
                    rx.el.legend(rx.el.input(name="email")),
                    disabled=True,
                )
            ),
            disabled=True,
        ),
        on_submit=EmailState.on_submit,
    )

    # Inner enabled fieldset outside outer first legend does not re-enable controls.
    with pytest.raises(EventHandlerValueError, match='"email"'):
        HTMLForm.create(
            rx.el.fieldset(
                rx.el.fieldset(
                    rx.el.legend(rx.el.input(name="email")),
                    disabled=False,
                ),
                disabled=True,
            ),
            on_submit=EmailState.on_submit,
        )

    # Dynamic disabled Var stays conservative and continues to count the field.
    HTMLForm.create(
        rx.el.fieldset(
            rx.el.input(name="email"),
            disabled=Var(_js_expr="is_disabled", _var_type=bool),
        ),
        on_submit=EmailState.on_submit,
    )


def test_on_submit_does_not_warn_for_unnamed_control_in_disabled_fieldset(caplog):
    """Unnamed controls inside a disabled fieldset are omitted and need no warning."""
    with caplog.at_level(logging.WARNING):
        HTMLForm.create(
            rx.el.fieldset(
                rx.el.input(id="disabled_fs_input"),
                rx.el.legend(rx.el.input(id="enabled_legend_input")),
                disabled=True,
            ),
            on_submit=_SubmitState.on_submit,
        )
    assert caplog.messages == [_id_only_warning("enabled_legend_input")]


def test_on_submit_typed_dict_ignores_dynamic_name_in_disabled_fieldset():
    """A dynamic name inside a disabled fieldset cannot fill required fields."""

    class EmailData(TypedDict):
        email: str

    class EmailState(rx.State):
        @rx.event
        def on_submit(self, form_data: EmailData):
            pass

    with pytest.raises(EventHandlerValueError, match='"email"'):
        HTMLForm.create(
            rx.el.fieldset(
                rx.el.input(name=Var(_js_expr="dynamic_name", _var_type=str)),
                disabled=True,
            ),
            on_submit=EmailState.on_submit,
        )
