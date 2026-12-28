"""Tests for reflex_components_ui.components.form."""

from collections.abc import Callable
from typing import Any, TypedDict

import pytest
from reflex_base.components.component import Component
from reflex_base.utils.imports import ImportVar
from reflex_components_ui.plugin import UIPlugin

import reflex as rx
from tests.units.reflex_components_ui.render import tree

# The class of a message.
MESSAGE = "className:sx_71d77c9098_c"

# The ref of a field the server finds invalid: the first control of the form
# that is not valid takes the focus.
FOCUS_INVALID = (
    "((field) => { const form = field?.closest('form'); if (!form) return;"
    " const control = [...form.elements].find((element) =>"
    " element.matches?.('input, select, textarea') &&"
    " (element.ariaInvalid === 'true' || !element.validity.valid));"
    " control?.focus(); })"
)


class FormState(rx.State):
    """What a form is bound to."""

    taken: bool = False
    email: str = ""

    @rx.event
    def set_email(self, email: str):
        """Keep what is typed.

        Args:
            email: The typed address.
        """
        self.email = email

    @rx.event
    def clear(self):
        """Forget what the server found."""
        self.taken = False

    @rx.event
    def submit(self, data: dict[str, Any]):
        """Take what the form submits.

        Args:
            data: The values of the form.
        """


def _submit(form: Component) -> str:
    """Get the name of the submit handler Reflex generates for a form.

    Args:
        form: The form.

    Returns:
        The name of its handler, which hashes the handler's code.
    """
    return f"handleSubmit_{form.handle_submit_unique_name}"  # pyright: ignore[reportAttributeAccessIssue]


class Choice(TypedDict):
    """What a form with one required field submits."""

    choice: str


class TypedFormState(rx.State):
    """A state whose submit handler names the field it needs."""

    @rx.event
    def submit(self, data: Choice):
        """Take the one field the form submits.

        Args:
            data: The values of the form.
        """


def test_form_parts(
    ui_plugin: UIPlugin,
    declared_styles: Callable[[Any], list[dict[str, Any]]],
):
    """A field is UI SDK's, which names its control and points its label at it; a message with a condition is an error of UI SDK, shown when it holds, and one without is always shown."""
    component = rx.ui.form(
        rx.ui.form.field(
            rx.ui.form.label("Email"),
            rx.ui.form.control(rx.ui.input(type="email", required=True, id="email")),
            rx.ui.form.message("Needed", match="valueMissing"),
            rx.ui.form.message("Always"),
            rx.ui.form.message("Forced", match="typeMismatch", force_match=True),
            name="email",
        ),
        rx.ui.form.message("Outside", match="valueMissing", name="email"),
        rx.ui.form.submit("Send"),
        id="signup",
    )
    assert tree(component.render()) == (
        '"form"',
        [
            "className:sx_5073704993_c",
            'id:"signup"',
            f"onSubmit:{_submit(component)}",
            "ref:ref_signup",
        ],
        [
            (
                "UISDKField",
                ["className:sx_7fb5ccb001_c", 'name:"email"'],
                [
                    (
                        '"label"',
                        ["className:sx_3f1c4be050_c", 'htmlFor:"email"'],
                        ['"Email"'],
                    ),
                    (
                        '"div"',
                        ["className:sx_629705dd3e_c"],
                        [
                            (
                                '"input"',
                                [
                                    "className:sx_345c25de08_c",
                                    '"data-rx-text-field-input":""',
                                    'id:"email"',
                                    'name:"email"',
                                    "ref:ref_email",
                                    "required:true",
                                    "spellCheck:false",
                                    'type:"email"',
                                ],
                                [],
                            )
                        ],
                    ),
                    (
                        "UISDKFieldError",
                        [MESSAGE, 'match:"valueMissing"'],
                        ['"Needed"'],
                    ),
                    ('"span"', [MESSAGE], ['"Always"']),
                    ("UISDKFieldError", [MESSAGE, "match:true"], ['"Forced"']),
                ],
            ),
            # UI SDK shows an error outside a field only when it is forced.
            ("UISDKFieldError", [MESSAGE, 'match:"valueMissing"'], ['"Outside"']),
            ('"button"', ['type:"submit"'], ['"Send"']),
        ],
    )
    assert declared_styles(component) == [
        {"width": "100%"},
        {"display": "grid", "marginBottom": "10px"},
        {"fontSize": "15px", "fontWeight": "500", "lineHeight": "35px"},
        {
            "display": {
                "default": "flex",
                ":has(> input:is([hidden], [type='hidden' i]))": "none",
            },
            "alignItems": "stretch",
            "fontFamily": "var(--default-font-family)",
            "fontWeight": "var(--font-weight-regular)",
            "fontStyle": "normal",
            "textAlign": "start",
            "boxSizing": "border-box",
            "height": "var(--text-field-height)",
            "padding": "var(--text-field-border-width)",
            "borderRadius": "var(--text-field-border-radius)",
            "outlineWidth": {":has(> :is(input, textarea):focus)": "2px"},
            "outlineStyle": {":has(> :is(input, textarea):focus)": "solid"},
            "outlineColor": {
                ":has(> :is(input, textarea):focus)": "var(--text-field-focus-color)"
            },
            "outlineOffset": {":has(> :is(input, textarea):focus)": "-1px"},
            "backgroundColor": {
                "default": "var(--color-surface)",
                "::selection": "var(--text-field-selection-color)",
            },
            "--rx-text-field-indent": {
                "default": "var(--text-field-padding)",
                ":has(> [data-side='left'])": "0",
            },
            "--rx-text-field-padding-left": {
                "default": "var(--text-field-padding)",
                ":has(> [data-side='left'])": "0",
            },
            "--rx-text-field-padding-right": {
                "default": "var(--text-field-padding)",
                ":has(> [data-side='right'])": "0",
            },
            "--rx-text-field-radius-left": {
                "default": "calc(var(--text-field-border-radius) - var(--text-field-border-width))",
                ":has(> [data-side='left'])": "0",
            },
            "--rx-text-field-radius-right": {
                "default": "calc(var(--text-field-border-radius) - var(--text-field-border-width))",
                ":has(> [data-side='right'])": "0",
            },
            "--rx-text-field-slot-cursor": {
                "default": "text",
                ":has(> :is(input, textarea):is(:disabled, :read-only):placeholder-shown)": "var(--cursor-disabled)",
            },
            "--text-field-height": "var(--space-6)",
            "--text-field-padding": "calc(var(--space-2) - var(--text-field-border-width))",
            "--text-field-border-radius": "max(var(--radius-2), var(--radius-full))",
            "--text-field-native-icon-size": "var(--space-4)",
            "fontSize": "var(--font-size-2)",
            "letterSpacing": "var(--letter-spacing-2)",
            "--rx-text-field-slot-gap": "var(--space-2)",
            "--rx-text-field-slot-padding": "var(--space-2)",
            "--text-field-selection-color": {
                "default": "var(--focus-a5)",
                ":has(> :is(input, textarea):is(:disabled, :read-only))": "var(--gray-a5)",
            },
            "--text-field-focus-color": {
                "default": "var(--focus-8)",
                ":has(> :is(input, textarea):is(:disabled, :read-only))": "var(--gray-8)",
                ":has(> :is(input, textarea)[aria-invalid='true']:not(:is(:disabled, :read-only)))": "var(--red-8)",
            },
            "--text-field-border-width": "1px",
            "color": "var(--gray-12)",
            "--rx-text-field-slot-color": "var(--gray-a11)",
            "boxShadow": {
                "default": "inset 0 0 0 var(--text-field-border-width) var(--gray-a7)",
                ":has(> :is(input, textarea):is(:disabled, :read-only))": "inset 0 0 0 var(--text-field-border-width) var(--gray-a6)",
                ":has(> :is(input, textarea):autofill:not(:is(:disabled, :read-only)))": "inset 0 0 0 1px var(--focus-a5), inset 0 0 0 1px var(--gray-a5)",
                ":has(> :is(input, textarea)[aria-invalid='true']:not(:is(:disabled, :read-only)))": "inset 0 0 0 1px var(--red-a8)",
            },
            "backgroundImage": {
                ":has(> :is(input, textarea):is(:disabled, :read-only))": "linear-gradient(var(--gray-a2), var(--gray-a2))",
                ":has(> :is(input, textarea):autofill:not(:is(:disabled, :read-only)))": "linear-gradient(var(--focus-a2), var(--focus-a2))",
            },
            "backgroundClip": "content-box",
        },
        {
            "appearance": {
                "default": "none",
                "[type='number']": "textfield",
                "::-webkit-inner-spin-button": "none",
                "::-webkit-search-cancel-button": "none",
            },
            "marginTop": "0",
            "marginRight": {
                "default": "0",
                "::-webkit-calendar-picker-indicator": "calc(var(--space-1) * -1)",
            },
            "marginBottom": "0",
            "marginLeft": {
                "default": "0",
                "::-webkit-calendar-picker-indicator": {
                    "default": "var(--space-1)",
                    "[type='time']": "0",
                },
            },
            "borderTopWidth": "0",
            "borderRightWidth": "0",
            "borderBottomWidth": "0",
            "borderLeftWidth": "0",
            "borderTopStyle": "none",
            "borderRightStyle": "none",
            "borderBottomStyle": "none",
            "borderLeftStyle": "none",
            "backgroundColor": {
                "default": "transparent",
                "::selection": "var(--text-field-selection-color)",
            },
            "backgroundImage": "none",
            "boxSizing": {
                "default": "border-box",
                "::-webkit-calendar-picker-indicator": "content-box",
            },
            "color": {
                "default": "inherit",
                ":is(:disabled, :read-only)": "var(--gray-a11)",
                "::placeholder": "var(--gray-a10)",
            },
            "fontFamily": "inherit",
            "fontSize": "inherit",
            "fontWeight": "normal",
            "fontStyle": "normal",
            "lineHeight": "inherit",
            "letterSpacing": "inherit",
            "textTransform": "inherit",
            "wordSpacing": "inherit",
            "outlineStyle": "none",
            "outlineWidth": "medium",
            "outlineColor": "currentcolor",
            "outlineOffset": "0",
            "whiteSpace": "pre-wrap",
            "WebkitTapHighlightColor": "transparent",
            "cursor": {
                "default": "text",
                ":is(:disabled, :read-only):placeholder-shown": "var(--cursor-disabled)",
            },
            "WebkitTextFillColor": {
                ":is(:disabled, :read-only)": "var(--gray-a11)",
                ":autofill": "var(--gray-12)",
            },
            "width": {
                "default": "100%",
                "::-webkit-calendar-picker-indicator": "var(--text-field-native-icon-size)",
            },
            "display": "flex",
            "alignItems": "center",
            "textAlign": "inherit",
            "borderRadius": {
                "::-webkit-calendar-picker-indicator": "calc(var(--text-field-border-radius) - 2px)"
            },
            "borderTopLeftRadius": "var(--rx-text-field-radius-left)",
            "borderBottomLeftRadius": "var(--rx-text-field-radius-left)",
            "borderTopRightRadius": "var(--rx-text-field-radius-right)",
            "borderBottomRightRadius": "var(--rx-text-field-radius-right)",
            "textIndent": {
                "default": "var(--rx-text-field-indent)",
                ":is([type='date'], [type='datetime-local'], [type='time'], [type='week'], [type='month'])": "0",
            },
            "paddingTop": {
                "default": "0",
                "::-webkit-calendar-picker-indicator": "var(--space-1)",
            },
            "paddingLeft": {
                "default": "0",
                ":is([type='date'], [type='datetime-local'], [type='time'], [type='week'], [type='month'])": "var(--rx-text-field-padding-left)",
                "::-webkit-calendar-picker-indicator": "var(--space-1)",
            },
            "paddingRight": {
                "default": "0",
                ":is([type='date'], [type='datetime-local'], [type='time'], [type='week'], [type='month'])": "var(--rx-text-field-padding-right)",
                "::-webkit-calendar-picker-indicator": "var(--space-1)",
            },
            "height": {
                "::-webkit-calendar-picker-indicator": "var(--text-field-native-icon-size)"
            },
            "paddingBottom": {
                "default": "0.5px",
                "::-webkit-calendar-picker-indicator": "var(--space-1)",
            },
            "backgroundClip": {":autofill": "text"},
            "userSelect": {"::placeholder": "none"},
            "opacity": {
                "::placeholder": {"default": 1, ":is(:disabled, :read-only)": 0.5}
            },
        },
        {"fontSize": "13px", "opacity": "0.8", "color": "white"},
        {"fontSize": "13px", "opacity": "0.8", "color": "white"},
        {"fontSize": "13px", "opacity": "0.8", "color": "white"},
        {"fontSize": "13px", "opacity": "0.8", "color": "white"},
        {},
    ]


def test_form_server_errors(
    ui_plugin: UIPlugin,
):
    """A field the server finds invalid says so to UI SDK and on its control, gives the focus to it, shows the messages it forces, and its errors are cleared on a submit and on a reset."""
    component = rx.ui.form.root(
        rx.ui.form.field(
            rx.ui.form.control(rx.el.input(name="mine", id="code")),
            rx.ui.form.message("Taken", match="valid", force_match=FormState.taken),
            name="code",
            server_invalid=FormState.taken,
        ),
        on_submit=FormState.submit,
        on_clear_server_errors=FormState.clear,
    )
    name = FormState.get_full_name()
    taken = f"{FormState.taken!s}"
    clear = (
        "((event) => { (((...args) => (addEvents([(ReflexEvent("
        f'"{name}.clear", ({{  }}), ({{  }})))], args, ({{  }})))))(event); }})'
    )
    assert tree(component.render()) == (
        '"form"',
        [
            "className:sx_5073704993_c",
            f"onReset:{clear}",
            f"onSubmit:{_submit(component)}",
            f"onSubmitCapture:{clear}",
        ],
        [
            (
                "UISDKField",
                [
                    "className:sx_7fb5ccb001_c",
                    f"invalid:({taken} || undefined)",
                    'name:"code"',
                    f"ref:({taken} ? {FOCUS_INVALID} : undefined)",
                ],
                [
                    (
                        '"input"',
                        [
                            f'"aria-invalid":({taken} || undefined)',
                            'id:"code"',
                            'name:"mine"',
                            "ref:ref_code",
                        ],
                        [],
                    ),
                    (
                        "UISDKFieldError",
                        [MESSAGE, f'match:({taken} ? true : "valid")'],
                        ['"Taken"'],
                    ),
                ],
            )
        ],
    )


def test_form_without_messages(
    ui_plugin: UIPlugin,
):
    """A form is the form element of Reflex, and its fields UI SDK's."""
    component = rx.ui.form(
        rx.ui.form.field(
            rx.ui.form.label("Notes"),
            rx.ui.form.control(rx.ui.text_area(id="notes")),
            name="notes",
        ),
        rx.ui.form.validity_state("x"),
        rx.ui.form.submit(rx.ui.button("Send"), as_child=True),
    )
    assert component.render() == {
        "name": '"form"',
        "props": [
            "className:sx_5073704993_c",
            f"onSubmit:{_submit(component)}",
        ],
        "children": [
            {
                "name": "UISDKField",
                "props": ["className:sx_7fb5ccb001_c", 'name:"notes"'],
                "children": [
                    {
                        "name": '"label"',
                        "props": ["className:sx_3f1c4be050_c", 'htmlFor:"notes"'],
                        "children": [{"contents": '"Notes"'}],
                    },
                    {
                        "name": '"div"',
                        "props": ["className:sx_e203309830_c"],
                        "children": [
                            {
                                "name": "UISDKTextarea",
                                "props": [
                                    "className:sx_8eecb42f44_c",
                                    '"data-rx-text-area-input":""',
                                    'id:"notes"',
                                    'name:"notes"',
                                    "ref:ref_notes",
                                ],
                                "children": [],
                            }
                        ],
                    },
                ],
            },
            {"name": '"span"', "props": [], "children": [{"contents": '"x"'}]},
            {
                "name": "UISDKButton",
                "props": ["className:sx_16addd9092_c", 'type:"submit"'],
                "children": [{"contents": '"Send"'}],
            },
        ],
    }


def test_form_control_takes_one_child(ui_plugin: UIPlugin):
    """A control renders one native form control."""
    with pytest.raises(ValueError) as error:
        rx.ui.form.control(rx.el.input(), rx.el.input())
    assert (
        str(error.value)
        == "FormControl can only have at most one child, got 2 children"
    )


def test_form_control_child_is_a_native_control(ui_plugin: UIPlugin):
    """Another kind of child is an error that says what to do with it."""
    with pytest.raises(TypeError) as error:
        rx.ui.form.control(rx.ui.checkbox("Agree"))
    assert (
        str(error.value)
        == "The child of rx.ui.form.control must render a native form control: rx.ui.input, rx.ui.text_area, rx.debounce_input, rx.el.input, rx.el.select or rx.el.textarea, not Text. Give other controls such as rx.ui.checkbox or rx.ui.select a `name` and place them under rx.ui.form.root or rx.ui.form.field instead."
    )


def test_form_control_props_go_on_its_child(ui_plugin: UIPlugin):
    """A control rendered as its child has no element of its own, so props other than its name are an error that says where they go."""
    with pytest.raises(TypeError) as error:
        rx.ui.form.control(rx.el.input(), id="email", name="email", color="red")
    assert (
        str(error.value)
        == "rx.ui.form.control renders its child in its place, so give color, id to the child instead."
    )


def test_form_message_unknown_match(ui_plugin: UIPlugin):
    """A condition a message cannot have is an error."""
    with pytest.raises(TypeError) as error:
        rx.ui.form.message("x", match="wrong")  # pyright: ignore[reportArgumentType]
    assert (
        str(error.value)
        == "Invalid var passed for prop FormMessage.match, expected type typing.Literal['badInput', 'patternMismatch', 'rangeOverflow', 'rangeUnderflow', 'stepMismatch', 'tooLong', 'tooShort', 'typeMismatch', 'valid', 'valueMissing'], got value 'wrong' of type <class 'str'>."
    )


def test_form_field_names_its_control(ui_plugin: UIPlugin):
    """A field names its control unless the control has a name, points its label at the control's id in the page the server sends, and a field the server finds invalid is invalid to UI SDK.

    A control given no id takes one from a scope the field owns, one for each
    field rendered; a given id is kept, and the label points at it.
    """
    field = rx.ui.form.field(
        rx.ui.form.label("Age"),
        rx.ui.form.control(name="years"),
        name="age",
        server_invalid=True,
    )
    given = rx.ui.form.field(
        rx.ui.form.label("Email"),
        rx.ui.form.control(rx.el.input(id="mine")),
        name="email",
    )
    assert [tree(field.render()), tree(given.render())] == [
        (
            "ReflexUIScoped",
            [
                "className:sx_7fb5ccb001_c",
                "invalid:true",
                'name:"age"',
                f"ref:{FOCUS_INVALID}",
                "rxAs:UISDKField",
                "rxScope:true",
            ],
            [
                (
                    "ReflexUIScoped",
                    [
                        "className:sx_3f1c4be050_c",
                        'rxAs:"label"',
                        'rxIds:({ ["htmlFor"] : "-control" })',
                    ],
                    ['"Age"'],
                ),
                (
                    "ReflexUIScoped",
                    [
                        '"aria-invalid":(true || undefined)',
                        'name:"years"',
                        "rxAs:UISDKFieldControl",
                        'rxIds:({ ["id"] : "-control" })',
                    ],
                    [],
                ),
            ],
        ),
        (
            "UISDKField",
            ["className:sx_7fb5ccb001_c", 'name:"email"'],
            [
                (
                    '"label"',
                    ["className:sx_3f1c4be050_c", 'htmlFor:"mine"'],
                    ['"Email"'],
                ),
                ('"input"', ['id:"mine"', 'name:"email"', "ref:ref_mine"], []),
            ],
        ),
    ]


def test_form_field_names_a_native_control_through_its_scope(ui_plugin: UIPlugin):
    """A native input given no id reads its id from the field's scope, and imports the scope."""
    field = rx.ui.form.field(
        rx.ui.form.label("Email"), rx.ui.form.control(rx.el.input()), name="email"
    )
    assert tree(field.render())[2][1] == (
        "ReflexUIScoped",
        ['name:"email"', 'rxAs:"input"', 'rxIds:({ ["id"] : "-control" })'],
        [],
    )
    assert {
        module: names
        for module, names in field._get_all_imports().items()
        if "scoped" in module
    } == {"$/reflex-ui/scoped-id.js": [ImportVar(tag="ReflexUIScoped")]}


def test_form_field_names_a_controlled_input_through_its_scope(ui_plugin: UIPlugin):
    """A state-bound input given no id reads its id from the field's scope, imported by name."""
    field = rx.ui.form.field(
        rx.ui.form.label("Email"),
        rx.ui.form.control(
            rx.ui.input(value=FormState.email, on_change=FormState.set_email)
        ),
        name="email",
    )
    assert {
        module: names
        for module, names in field._get_all_imports().items()
        if "scoped" in module
    } == {"$/reflex-ui/scoped-id.js": [ImportVar(tag="ReflexUIScoped")]}


def test_form_imports_ui_sdk(ui_plugin: UIPlugin):
    """A form with fields imports their parts from UI SDK, pinned, and no script."""
    form = rx.ui.form(
        rx.ui.form.field(
            rx.ui.form.label("A"),
            rx.ui.form.control(),
            rx.ui.form.message("x", match="valueMissing"),
            name="a",
        )
    )
    assert {
        module: names
        for module, names in form._get_all_imports().items()
        if "ui-sdk" in module or "behaviors" in module
    } == {
        "@ui-sdk/core@0.1.0-beta.17": [ImportVar(tag=None, render=False)],
        "@ui-sdk/react@0.1.0-beta.17/field": [
            ImportVar(tag="Field", alias="UISDKField"),
            ImportVar(tag="FieldControl", alias="UISDKFieldControl"),
            ImportVar(tag="FieldError", alias="UISDKFieldError"),
        ],
    }


@pytest.mark.parametrize(
    "control",
    [
        pytest.param(lambda: rx.ui.select(["a", "b"], name="choice"), id="select"),
        pytest.param(
            lambda: rx.ui.select.root(
                rx.ui.select.trigger(),
                rx.ui.select.content(rx.ui.select.item("A", value="a")),
                name="choice",
            ),
            id="select.root",
        ),
        pytest.param(lambda: rx.ui.slider(name="choice"), id="slider"),
        pytest.param(
            lambda: rx.ui.radio_group(["a", "b"], name="choice"), id="radio_group"
        ),
        pytest.param(
            lambda: rx.ui.checkbox_group.root(
                rx.ui.checkbox_group.item(value="a"), name="choice"
            ),
            id="checkbox_group",
        ),
        pytest.param(
            lambda: rx.ui.radio_cards.root(
                rx.ui.radio_cards.item("A", value="a"), name="choice"
            ),
            id="radio_cards",
        ),
        pytest.param(
            lambda: rx.ui.checkbox_cards.root(
                rx.ui.checkbox_cards.item("A", value="a"), name="choice"
            ),
            id="checkbox_cards",
        ),
        pytest.param(
            lambda: rx.ui.segmented_control.root(
                rx.ui.segmented_control.item("A", value="a"), name="choice"
            ),
            id="segmented_control",
        ),
        pytest.param(lambda: rx.ui.date_picker(name="choice"), id="date_picker"),
        pytest.param(lambda: rx.ui.date_input(name="choice"), id="date_input"),
        pytest.param(lambda: rx.ui.time_input(name="choice"), id="time_input"),
        pytest.param(lambda: rx.ui.file_input(name="choice"), id="file_input"),
        pytest.param(
            lambda: (
                knob := rx.ui.primitives.slider.create_parts(
                    root="div", thumb="div", thumb_input="input"
                )
            ).root(knob.thumb(knob.thumb_input()), name="choice"),
            id="a primitive of UI SDK",
        ),
        pytest.param(
            lambda: (
                box := rx.ui.primitives.checkbox.create_parts(
                    root="button", input="input"
                )
            ).root(box.input(), name="choice"),
            id="a checkbox primitive",
        ),
        pytest.param(
            lambda: rx.ui.primitives.input.create_parts(root="input").root(
                name="choice"
            ),
            id="a primitive part rendered as a native input",
        ),
        pytest.param(
            lambda: rx.ui.form.field(rx.ui.form.control(), name="choice"),
            id="field with a control of its own",
        ),
        pytest.param(
            lambda: rx.ui.form.field(rx.ui.form.control(rx.ui.input()), name="choice"),
            id="field with an input as its control",
        ),
    ],
)
def test_form_with_a_typed_submit_sees_the_name_of_each_control(
    ui_plugin: UIPlugin,
    primitive_files: dict[str, Any],
    control: Callable[[], Component],
):
    """A control that submits under its name fills the field a typed handler needs.

    Args:
        ui_plugin: The plugin that compiles rx.ui styles.
        primitive_files: The modules of the primitives a control makes, the test's own.
        control: Builds the control, named "choice".
    """
    form = rx.ui.form(control(), on_submit=TypedFormState.submit)
    assert form._get_static_form_field_names() == ({"choice"}, False)  # pyright: ignore[reportAttributeAccessIssue]


class Stay(TypedDict):
    """What a form with a range picker submits."""

    check_in: str
    check_out: str


class StayState(rx.State):
    """A state whose submit handler names both ends of a range."""

    @rx.event
    def submit(self, data: Stay):
        """Take both ends of the range.

        Args:
            data: The values of the form.
        """


def test_form_with_a_typed_submit_sees_both_names_of_a_range_picker(
    ui_plugin: UIPlugin,
):
    """A range picker submits each end under its own name, which a typed handler may need."""
    form = rx.ui.form(
        rx.ui.date_picker(mode="range", start_name="check_in", end_name="check_out"),
        on_submit=StayState.submit,
    )
    assert form._get_static_form_field_names() == (  # pyright: ignore[reportAttributeAccessIssue]
        {"check_in", "check_out"},
        False,
    )


class PickerModeState(rx.State):
    """A date picker's mode, bound to state."""

    mode: str = "range"

    @rx.event
    def submit(self, data: dict[str, Any]):
        """Take what the form submits.

        Args:
            data: The values of the form.
        """


def test_form_with_a_range_picker_of_a_bound_mode_names_both_ends(ui_plugin: UIPlugin):
    """A picker whose mode is bound to state may be a range: it names both ends."""
    form = rx.ui.form(
        rx.ui.date_picker(
            mode=PickerModeState.mode,  # pyright: ignore[reportArgumentType]
            start_name="check_in",
            end_name="check_out",
        ),
        on_submit=PickerModeState.submit,
    )
    assert form._get_static_form_field_names() == (  # pyright: ignore[reportAttributeAccessIssue]
        {"check_in", "check_out"},
        False,
    )
