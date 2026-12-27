"""Integration tests for forms."""

import functools
import json
import logging
import re
from collections.abc import Generator

import pytest
from playwright.sync_api import ConsoleMessage, Page, expect
from reflex_base.utils import format

from reflex.testing import AppHarness

FORM_CONTENT_WRAPPER_ID = "form_content_wrapper"
FORM_ID = "form_id"
UNTYPED_SUBMIT_WARNING = (
    "DeprecationWarning: A button without a type inside rx.dialog.close or "
    "rx.alert_dialog.action submitted its form. This has been deprecated in "
    'version 0.12.1: in 0.13.0 the button must have type="submit" to submit its '
    'form. Set type="button" on a button that should only close the dialog.'
)


def FormSubmitName(
    form_component,
    form_id=FORM_ID,
    form_content_wrapper_id=FORM_CONTENT_WRAPPER_ID,
):
    """App with a form using on_submit.

    Args:
        form_component: The str name of the form component to use.
        form_id: The form element ID.
        form_content_wrapper_id: The non-control wrapper ID.
    """
    import reflex as rx

    class FormState(rx.State):
        form_data: rx.Field[dict] = rx.field(default_factory=dict)
        tags: rx.Field[list[str]] = rx.field(default_factory=list)
        val: str = "foo"
        options: list[str] = ["option1", "option2"]
        dialog_data: rx.Field[dict] = rx.field(default_factory=dict)
        clicked: rx.Field[list[str]] = rx.field(default_factory=list)

        @rx.event
        def form_submit(self, form_data: dict):
            # The file input submits bytes over Socket.IO, and {} as JSON.
            self.form_data = {
                name: value for name, value in form_data.items() if name != "attachment"
            }

        @rx.event
        def form_submit_all(self, form_data: rx.form.FormData[str, str]):
            self.tags = form_data.getlist("tag")

        @rx.event
        def dialog_submit(self, form_data: dict):
            self.dialog_data = form_data

        @rx.event
        def click(self, label: str):
            """Record a button's click handler running.

            Args:
                label: The name of the button that was clicked.
            """
            self.clicked.append(label)

    @rx.memo
    def memo_button(label: rx.Var[str], on_click: rx.EventHandler) -> rx.Component:
        # The memo calls its on_click prop without the click event.
        return rx.button(label, type="button", on_click=on_click)

    def dialog_form(namespace, close_component):
        # A submit button wrapped in the dialog's close control.
        return namespace.root(
            namespace.trigger(rx.button(f"Open {close_component}")),
            namespace.content(
                namespace.title("Dialog Form"),
                eval(form_component)(
                    rx.input(name="dialog_input", required=True),
                    # Named controls shadow the form methods used by the close control.
                    rx.el.input(type="hidden", name="requestSubmit", disabled=True),
                    rx.el.input(type="hidden", name="addEventListener", disabled=True),
                    rx.el.input(
                        type="hidden", name="removeEventListener", disabled=True
                    ),
                    getattr(namespace, close_component)(
                        rx.button(f"Submit {close_component}", type="submit"),
                    ),
                    # Its on_click wraps the button in a flex, which takes the
                    # type="button" Radix adds: the button stays a submit button.
                    getattr(namespace, close_component)(
                        rx.button(
                            f"Save {close_component}",
                            on_click=FormState.click("save"),
                        ),
                    ),
                    getattr(namespace, close_component)(
                        rx.hstack(rx.button(f"Nested {close_component}")),
                    ),
                    getattr(namespace, close_component)(
                        rx.button(
                            f"Cancel {close_component}",
                            type="button",
                            on_click=FormState.click("cancel"),
                        ),
                    ),
                    # Radix adds type="button" to a direct child.
                    getattr(namespace, close_component)(
                        rx.button(f"Dismiss {close_component}"),
                    ),
                    getattr(namespace, close_component)(
                        memo_button(
                            label=f"Memo {close_component}",
                            on_click=FormState.click("memo"),
                        ),
                    ),
                    on_submit=FormState.dialog_submit,
                ),
            ),
        )

    app = rx.App()

    @app.add_page
    def index():
        return rx.vstack(
            rx.input(
                value=FormState.router.session.client_token,
                is_read_only=True,
                id="token",
            ),
            eval(form_component)(
                rx.vstack(
                    rx.input(name="name_input"),
                    rx.input(name="empty_input"),
                    rx.input(id="id_only_input", default_value="unsubmitted"),
                    # An id equal to a submitted name does not replace its value.
                    rx.input(id="name_input", default_value="id_override"),
                    rx.el.input(type="hidden", name="tag", value="a"),
                    rx.el.input(type="hidden", name="tag", value="b"),
                    # Under transport="socketio", its File makes Socket.IO send
                    # the event as a binary packet.
                    rx.el.input(type="file", name="attachment"),
                    rx.checkbox(name="bool_input"),
                    rx.switch(name="bool_input2"),
                    rx.checkbox(name="bool_input3"),
                    rx.switch(name="bool_input4"),
                    rx.slider(name="slider_input", default_value=[50], width="100%"),
                    # Two thumbs submit their values as "range_input[]".
                    rx.slider(name="range_input", default_value=[20, 80], width="100%"),
                    rx.radio(FormState.options, name="radio_input"),
                    rx.select(
                        FormState.options,
                        name="select_input",
                        default_value=FormState.options[0],
                    ),
                    rx.text_area(name="text_area_input"),
                    rx.input(
                        name="debounce_input",
                        debounce_timeout=0,
                        on_change=rx.console_log,
                    ),
                    rx.button("Submit", type_="submit"),
                    rx.icon_button(rx.icon(tag="plus")),
                    id=form_content_wrapper_id,
                ),
                on_submit=[FormState.form_submit, FormState.form_submit_all],
                custom_attrs={"action": "/invalid"},
                id=form_id,
            ),
            rx.text(FormState.form_data.to_string(), id="form-data"),
            rx.text(FormState.tags.to_string(), id="tags"),
            dialog_form(rx.dialog, "close"),
            dialog_form(rx.alert_dialog, "action"),
            dialog_form(rx.alert_dialog, "cancel"),
            rx.text(FormState.dialog_data.to_string(), id="dialog-data"),
            rx.text(FormState.clicked.to_string(), id="clicked"),
            rx.spacer(),
            height="100vh",
        )


@pytest.fixture(
    scope="module",
    params=[
        ("rx.form.root", None),
        ("rx.el.form", None),
        ("rx.el.form", "socketio"),
    ],
    ids=[
        "name-radix",
        "name-html",
        "name-html-socketio",
    ],
)
def form_submit(request, tmp_path_factory) -> Generator[AppHarness, None, None]:
    """Start FormSubmit app at tmp_path via AppHarness.

    Args:
        request: pytest request fixture, whose param names the form component
            and the transport, None for the default
        tmp_path_factory: pytest tmp_path_factory fixture

    Yields:
        running AppHarness instance
    """
    form_component, transport = request.param
    param_id = request._pyfuncitem.callspec.id.replace("-", "_")
    with pytest.MonkeyPatch.context() as env:
        if transport is not None:
            env.setenv("REFLEX_TRANSPORT", transport)
        with AppHarness.create(
            root=tmp_path_factory.mktemp("form_submit"),
            app_source=functools.partial(FormSubmitName, form_component=form_component),
            app_name=f"{FormSubmitName.__name__}_{param_id}",
        ) as harness:
            assert harness.app_instance is not None, "app is not running"
            yield harness


def test_submit(page: Page, form_submit: AppHarness):
    """Fill a form with various different output, submit it to backend and verify
    the output.

    Args:
        page: Playwright page.
        form_submit: harness for FormSubmit app
    """
    assert form_submit.frontend_url is not None
    page.goto(form_submit.frontend_url)
    expect(page.locator("#token")).not_to_have_value("", timeout=15_000)
    page.locator('[name="name_input"]').fill("foo")
    page.get_by_role("checkbox").first.click()
    page.get_by_role("switch").first.click()
    page.get_by_role("radio").nth(1).click()
    # Enter in a default text area adds a newline and does not submit the form.
    textarea = page.locator("textarea")
    textarea.press_sequentially("Some")
    textarea.press("Enter")
    textarea.press_sequentially("Text")
    page.locator('[name="debounce_input"]').press_sequentially("bar baz")

    prev_url = page.url
    page.get_by_role("button", name="Submit", exact=True).click()

    form_data_element = page.locator("#form-data")
    expect(form_data_element).not_to_have_text("{}")
    form_data = json.loads(form_data_element.inner_text())
    assert isinstance(form_data, dict)
    form_data = format.collect_form_dict_names(form_data)

    # Only named controls are submitted: neither an id alone nor an id equal to
    # a submitted name adds or replaces a field. A dict keeps the last value of
    # a repeated name, except a name ending in "[]", which holds every value.
    assert form_data == {
        "name_input": "foo",
        "empty_input": "",
        "tag": "b",
        "bool_input": "on",
        "bool_input2": "on",
        "slider_input": "50",
        "range_input[]": ["20", "80"],
        "radio_input": "option2",
        "select_input": "option1",
        "text_area_input": "Some\nText",
        "debounce_input": "bar baz",
    }
    # FormData keeps every value of a repeated name.
    tags = page.locator("#tags")
    expect(tags).not_to_have_text("[]")
    assert json.loads(tags.inner_text()) == ["a", "b"]

    # submitting the form should NOT change the url (preventDefault on_submit event)
    expect(page).to_have_url(prev_url)


@pytest.mark.parametrize("close_component", ["close", "action"])
def test_submit_from_dialog_close(
    page: Page, form_submit: AppHarness, close_component: str
):
    """A submit button wrapped in a dialog's close control submits, then closes.

    With reduced motion the dialog has no exit animation, so closing it on
    click unmounted the form before the browser submitted it.

    Args:
        page: Playwright page.
        form_submit: harness for FormSubmit app
        close_component: The dialog namespace's close control.
    """
    assert form_submit.frontend_url is not None
    page.emulate_media(reduced_motion="reduce")
    page.goto(form_submit.frontend_url)
    expect(page.locator("#token")).not_to_have_value("", timeout=15_000)

    page.get_by_role("button", name=f"Open {close_component}").click()
    dialog = page.get_by_role(
        "alertdialog" if close_component == "action" else "dialog"
    )
    submit = dialog.get_by_role("button", name=f"Submit {close_component}")

    # An invalid form is not submitted and keeps the dialog open.
    submit.click()
    dialog_input = dialog.locator('[name="dialog_input"]')
    expect(dialog_input).to_be_focused()

    dialog_input.fill(close_component)
    submit.click()
    expect(dialog).not_to_be_attached()
    expect(page.locator("#dialog-data")).to_have_text(
        f'{{"dialog_input":"{close_component}"}}'
    )


def test_cancel_control_does_not_submit(page: Page, form_submit: AppHarness):
    """Cancel dismisses both valid and invalid forms without submitting.

    Args:
        page: Playwright page.
        form_submit: Running form app.
    """
    assert form_submit.frontend_url is not None
    page.emulate_media(reduced_motion="reduce")
    page.goto(form_submit.frontend_url)
    expect(page.locator("#token")).not_to_have_value("", timeout=15_000)
    for value in ("", "valid"):
        page.get_by_role("button", name="Open cancel").click()
        dialog = page.get_by_role("alertdialog")
        dialog.locator('[name="dialog_input"]').fill(value)
        dialog.get_by_role("button", name="Submit cancel").click()
        expect(dialog).not_to_be_attached()
        expect(page.locator("#dialog-data")).to_have_text("{}")


def capture_console_warnings(page: Page) -> list[str]:
    """Collect the warnings a page logs to its console.

    Args:
        page: Playwright page.

    Returns:
        A list that receives the text of each warning as it is logged.
    """
    warnings: list[str] = []

    def on_console(message: ConsoleMessage):
        """Keep the text of each console warning.

        Args:
            message: The console message the page logged.
        """
        if message.type == "warning":
            warnings.append(message.text)

    page.on("console", on_console)
    return warnings


@pytest.mark.parametrize("motion", ["reduce", "no-preference"])
@pytest.mark.parametrize("close_component", ["close", "action"])
@pytest.mark.parametrize("button", ["Save", "Nested"])
def test_untyped_submit_from_dialog_close(
    page: Page, form_submit: AppHarness, motion, close_component: str, button: str
):
    """An untyped submit button in a close control still submits, with a warning.

    On an invalid form it closes the dialog without submitting, as in 0.12.0.

    Args:
        page: Playwright page.
        form_submit: Running form app.
        motion: Browser motion preference.
        close_component: The dialog namespace's close control.
        button: Which untyped button to click.
    """
    assert form_submit.frontend_url is not None
    warnings = capture_console_warnings(page)
    page.emulate_media(reduced_motion=motion)
    page.goto(form_submit.frontend_url)
    expect(page.locator("#token")).not_to_have_value("", timeout=15_000)
    dialog = page.get_by_role(
        "alertdialog" if close_component == "action" else "dialog"
    )
    dialog_input = dialog.locator('[name="dialog_input"]')
    submit = dialog.get_by_role("button", name=f"{button} {close_component}")
    clicked = ["save"] if button == "Save" else []

    # An invalid form is not submitted, and the untyped button still closes the
    # dialog as in 0.12.0: it may be a Cancel without a type.
    page.get_by_role("button", name=f"Open {close_component}").click()
    submit.click()
    expect(dialog).not_to_be_attached()
    expect(page.locator("#clicked")).to_have_text(
        json.dumps(clicked, separators=(",", ":"))
    )
    expect(page.locator("#dialog-data")).to_have_text("{}")
    assert warnings == []

    page.get_by_role("button", name=f"Open {close_component}").click()
    dialog_input.fill("first")
    submit.click()
    expect(dialog).not_to_be_attached()
    expect(page.locator("#dialog-data")).to_have_text('{"dialog_input":"first"}')
    expect(page.locator("#clicked")).to_have_text(
        json.dumps(clicked * 2, separators=(",", ":"))
    )

    # A second submission is not logged again.
    page.get_by_role("button", name=f"Open {close_component}").click()
    dialog_input.fill("second")
    submit.click()
    expect(dialog).not_to_be_attached()
    expect(page.locator("#dialog-data")).to_have_text('{"dialog_input":"second"}')

    assert warnings == [UNTYPED_SUBMIT_WARNING]


@pytest.mark.parametrize("motion", ["reduce", "no-preference"])
@pytest.mark.parametrize("close_component", ["close", "action"])
@pytest.mark.parametrize("button", ["Cancel", "Dismiss"])
def test_button_typed_dialog_close(
    page: Page, form_submit: AppHarness, motion, close_component: str, button: str
):
    """A close button of type "button" skips submission even with exit animations.

    Args:
        page: Playwright page.
        form_submit: Running form app.
        motion: Browser motion preference.
        close_component: The dialog namespace's close control.
        button: Which close-only button to click.
    """
    assert form_submit.frontend_url is not None
    warnings = capture_console_warnings(page)
    page.emulate_media(reduced_motion=motion)
    page.goto(form_submit.frontend_url)
    expect(page.locator("#token")).not_to_have_value("", timeout=15_000)
    page.evaluate(
        "document.addEventListener('submit', () => window.submitted = true, true)"
    )
    dialog = page.get_by_role(
        "alertdialog" if close_component == "action" else "dialog"
    )
    clicked = ["cancel"] if button == "Cancel" else []
    for count, value in enumerate(("", "valid"), 1):
        page.get_by_role("button", name=f"Open {close_component}").click()
        dialog.locator('[name="dialog_input"]').fill(value)
        dialog.get_by_role("button", name=f"{button} {close_component}").click()
        expect(dialog).not_to_be_attached()
        expect(page.locator("#clicked")).to_have_text(
            json.dumps(clicked * count, separators=(",", ":"))
        )
        assert not page.evaluate("window.submitted")
    expect(page.locator("#dialog-data")).to_have_text("{}")
    assert warnings == []


@pytest.mark.parametrize("close_component", ["close", "action"])
def test_dialog_close_child_calls_on_click_without_event(
    page: Page, form_submit: AppHarness, close_component: str
):
    """A close control closes without submitting when its child calls onClick without the event.

    Radix merges the control's click handler into its child's onClick, and a
    memo calls the on_click prop it declares without the click event.

    Args:
        page: Playwright page.
        form_submit: Running form app.
        close_component: The dialog namespace's close control.
    """
    assert form_submit.frontend_url is not None
    page.goto(form_submit.frontend_url)
    expect(page.locator("#token")).not_to_have_value("", timeout=15_000)
    page.evaluate(
        "document.addEventListener('submit', () => window.submitted = true, true)"
    )
    dialog = page.get_by_role(
        "alertdialog" if close_component == "action" else "dialog"
    )
    for count, value in enumerate(("", "valid"), 1):
        page.get_by_role("button", name=f"Open {close_component}").click()
        dialog.locator('[name="dialog_input"]').fill(value)
        dialog.get_by_role("button", name=f"Memo {close_component}").click()
        expect(dialog).not_to_be_attached()
        expect(page.locator("#clicked")).to_have_text(
            json.dumps(["memo"] * count, separators=(",", ":"))
        )
        assert not page.evaluate("window.submitted")
    expect(page.locator("#dialog-data")).to_have_text("{}")


@pytest.mark.ignore_console_error
def test_submit_over_message_limit(
    page: Page,
    form_submit: AppHarness,
    caplog: pytest.LogCaptureFixture,
    request: pytest.FixtureRequest,
):
    """A submission too large for one message is shown and logged, not sent.

    Args:
        page: Playwright page.
        form_submit: harness for FormSubmit app
        caplog: pytest log capture fixture.
        request: pytest request fixture, naming the app's transport.
    """
    if request.node.callspec.params["form_submit"][1] != "socketio":
        pytest.skip("Only Socket.IO sends a file input's contents; JSON sends {}.")
    assert form_submit.frontend_url is not None
    assert form_submit.app_module is not None
    state_name = form_submit.app_module.FormState.get_full_name()
    page.goto(form_submit.frontend_url)
    expect(page.locator("#token")).not_to_have_value("", timeout=15_000)
    # The file rides the event as a websocket frame of its own.
    page.locator('input[type="file"]').set_input_files({
        "name": "big.bin",
        "mimeType": "application/octet-stream",
        "buffer": b"x" * 2_000_000,
    })
    page.get_by_role("button", name="Submit", exact=True).click()

    def too_large(handler: str) -> str:
        return (
            f"The event {state_name}.{handler} is too large to send (2000000 of "
            "the 1000000 bytes the backend accepts in one message). Send less "
            "data, upload files with rx.upload, or raise "
            "REFLEX_SOCKET_MAX_HTTP_BUFFER_SIZE on the backend."
        )

    # Both handlers' events are rejected; the second replaces the first's toast.
    toast = page.locator("[data-sonner-toast]")
    expect(toast).to_have_count(1)
    expect(toast).to_have_text(
        "The data is too large to send." + too_large("form_submit_all")
    )

    def reported() -> list[str]:
        # The browser's stack trace differs by run: keep only its first line.
        return [
            re.sub(r"(\n    at .*)+", "\n    at <stack>", record.getMessage())
            for record in caplog.records
            if record.name == "reflex.app" and record.levelno == logging.ERROR
        ]

    expected = [
        f"[Reflex Frontend Exception]\n RangeError: {too_large(handler)}\n"
        f"RangeError: {too_large(handler)}\n    at <stack>\n"
        for handler in ("form_submit", "form_submit_all")
    ]
    assert AppHarness._poll_for(lambda: reported() == expected), reported()
    # Neither handler ran.
    expect(page.locator("#form-data")).to_have_text("{}")
    expect(page.locator("#tags")).to_have_text("[]")
