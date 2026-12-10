"""Integration tests for forms."""

import functools
import json
import logging
import re
from collections.abc import Generator

import pytest
from playwright.sync_api import Page, expect
from reflex_base.utils import format

from reflex.testing import AppHarness

FORM_CONTENT_WRAPPER_ID = "form_content_wrapper"
FORM_ID = "form_id"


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

        @rx.event
        def form_submit(self, form_data: dict):
            # A file input submits its contents as bytes.
            self.form_data = {
                name: value for name, value in form_data.items() if name != "attachment"
            }

        @rx.event
        def form_submit_all(self, form_data: rx.form.FormData[str, str]):
            self.tags = form_data.getlist("tag")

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
                    # Its File makes Socket.IO send the event as a binary packet.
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
            rx.spacer(),
            height="100vh",
        )


@pytest.fixture(
    scope="module",
    params=[
        functools.partial(FormSubmitName, form_component="rx.form.root"),
        functools.partial(FormSubmitName, form_component="rx.el.form"),
    ],
    ids=[
        "name-radix",
        "name-html",
    ],
)
def form_submit(request, tmp_path_factory) -> Generator[AppHarness, None, None]:
    """Start FormSubmit app at tmp_path via AppHarness.

    Args:
        request: pytest request fixture
        tmp_path_factory: pytest tmp_path_factory fixture

    Yields:
        running AppHarness instance
    """
    param_id = request._pyfuncitem.callspec.id.replace("-", "_")
    with AppHarness.create(
        root=tmp_path_factory.mktemp("form_submit"),
        app_source=request.param,
        app_name=request.param.func.__name__ + f"_{param_id}",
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


@pytest.mark.ignore_console_error
def test_submit_over_message_limit(
    page: Page, form_submit: AppHarness, caplog: pytest.LogCaptureFixture
):
    """A submission too large for one message is shown and logged, not sent.

    Args:
        page: Playwright page.
        form_submit: harness for FormSubmit app
        caplog: pytest log capture fixture.
    """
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
