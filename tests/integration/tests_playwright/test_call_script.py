"""Integration tests for Reflex's browser call_script API."""

from __future__ import annotations

import json
import sys
from collections.abc import Generator
from pathlib import Path

import pytest
from playwright.sync_api import Page, expect

from reflex.config import get_config
from reflex.testing import AppHarness
from tests.integration.utils import CLIENT_TOKEN_JS

# Seconds an awaited call waits for its tab to reconnect, short for the tests
# that wait it out.
GRACE_PERIOD = 2.0


def CallScript():
    """A test app for browser javascript integration."""
    from pathlib import Path

    import reflex as rx
    from reflex.utils.exceptions import (
        BrowserDisconnectedError,
        BrowserResultSerializationError,
        BrowserScriptError,
    )

    inline_scripts = """
    let inline_counter = 0
    function inline1() {
        inline_counter += 1
        return "inline1"
    }
    function inline2() {
        inline_counter += 1
        console.log("inline2")
    }
    function inline3() {
        inline_counter += 1
        return {inline3: 42, a: [1, 2, 3], s: 'js', o: {a: 1, b: 2}}
    }
    async function inline4() {
        inline_counter += 1
        return "async inline4"
    }
    """

    external_scripts = inline_scripts.replace("inline", "external")

    import json

    # A frontend package installed from a directory beside the app's package,
    # which npm links into .web/node_modules. It imports a package of .web.
    local_package = Path(__file__).parent.parent / "local_package"
    local_package.mkdir(exist_ok=True)
    (local_package / "package.json").write_text(
        json.dumps({
            "name": "reflex-local-package",
            "version": "1.0.0",
            "type": "module",
            "main": "index.js",
        })
    )
    (local_package / "index.js").write_text(
        'import { isbot } from "isbot";\n'
        "export const shout = (text) =>\n"
        '  `${text.toUpperCase()}! (bot: ${isbot("Googlebot/2.1")})`;\n'
    )

    # A JavaScript module beside the app, imported from Python. The bundler
    # reads it through a link to the app's package, and finds the packages it
    # imports and the stylesheets it and they import from there.
    Path(__file__).with_name("page_script.js").write_text(
        'import { isbot } from "isbot";\n'
        'import { shout } from "reflex-local-package";\n'
        'import { reflex } from "$/utils/reflex";\n'
        'import "./page_script.css";\n'
        "/** @param {string} id @param {string} text */\n"
        "export function setText(id, text) {\n"
        "  document.getElementById(id).textContent = text;\n"
        "}\n"
        "/** @param {string} handler @param {string} value */\n"
        "export async function report(handler, value) {\n"
        "  await Promise.resolve();\n"
        "  reflex.addEvents([reflex.event(handler, { value })]);\n"
        "}\n"
        "export function detectBot(id, agent) {\n"
        "  setText(id, String(isbot(agent)));\n"
        "}\n"
        "export function shoutText(id, text) {\n"
        "  setText(id, shout(text));\n"
        "}\n"
        "export function echo(value) {\n"
        '  setText("js_module_echo", `echo: ${value}`);\n'
        "}\n"
    )
    Path(__file__).with_name("page_script.css").write_text(
        '@import "./page_script_theme.css";\n'
    )
    Path(__file__).with_name("page_script_theme.css").write_text(
        "#js_module_styled { color: rgb(1, 2, 3); }\n"
    )
    page_script = rx.js.module("page_script.js")

    class CallScriptState(rx.State):
        results: rx.Field[list[str | dict | list | None]] = rx.field([])
        inline_counter: rx.Field[int] = rx.field(0)
        external_counter: rx.Field[int] = rx.field(0)
        value: str = "Initial"
        last_result: rx.Field[int] = rx.field(0)
        reflex_result: str = ""
        forwarded: rx.Field[list[str]] = rx.field(default_factory=list)
        awaited: rx.Field[list[str]] = rx.field([])

        @rx.event
        def record_location(self, location: str):
            """Save the location returned by the browser.

            Args:
                location: The current browser URL.
            """
            self.forwarded.append(location)

        @rx.event
        def record_location_with_prefix(self, prefix: str, location: str):
            """Save the location with the prefix supplied when binding the callback.

            Args:
                prefix: The argument already bound to the callback.
                location: The location returned by the browser.
            """
            self.forwarded.append(prefix + location)

        @rx.event
        def relay_from_backend(self):
            """Start a chain of handlers by passing it an uncalled callback.

            Returns:
                The first event in the chain.
            """
            return CallScriptState.relay_location(CallScriptState.record_location)

        @rx.event
        def relay_location(self, callback: rx.event.EventCallback[str]):
            """Forward the callback to another event.

            Args:
                callback: The event that should receive the browser's location.

            Returns:
                The next event in the chain.
            """
            return CallScriptState.read_location(callback)

        @rx.event
        def read_location(self, callback: rx.event.EventCallback[str]):
            """Read the browser's location and dispatch the forwarded callback.

            Args:
                callback: The event that should receive the browser's location.

            Returns:
                The browser script and its callback.
            """
            return rx.call_script("window.location.href", callback=callback)

        @rx.event(background=True)
        async def await_results(self):
            seen: list[str] = [
                repr(await rx.call_script("inline3()")),
                repr(await rx.call_script("inline4()")),
                repr(await rx.call_function("() => [1, 'two', undefined]")),
                repr(await rx.call_script("undefined")),
            ]
            for code, expected in (
                ("missing_function()", BrowserScriptError),
                ("document.body", BrowserResultSerializationError),
            ):
                try:
                    await rx.call_script(code)
                except expected as e:
                    seen.append(f"{type(e).__name__}: {e}")
            try:
                await rx.call_script("new Promise(() => {})", timeout=0.5)
            except TimeoutError as e:
                seen.append(f"TimeoutError: {e}")
            async with self:
                self.awaited = seen

        @rx.event(background=True)
        async def await_user(self):
            # Settled by the test, which may first drop the socket or reload.
            try:
                answer = repr(
                    await rx.call_script(
                        "new Promise((resolve) => { window.answerAwaited = resolve })"
                    )
                )
            except BrowserDisconnectedError as e:
                answer = f"BrowserDisconnectedError: {e}"
            async with self:
                self.awaited = [answer]

        @rx.event
        def call_script_callback(self, result):
            self.results.append(result)

        @rx.event
        def call_script_callback_other_arg(self, result, other_arg):
            self.results.append([other_arg, result])

        @rx.event
        def call_scripts_inline_yield(self):
            yield rx.call_script("inline1()")
            yield rx.call_script("inline2()")
            yield rx.call_script("inline3()")
            yield rx.call_script("inline4()")

        @rx.event
        def call_script_inline_return(self):
            return rx.call_script("inline2()")

        @rx.event
        def call_scripts_inline_yield_callback(self):
            yield rx.call_script(
                "inline1()", callback=CallScriptState.call_script_callback
            )
            yield rx.call_script(
                "inline2()", callback=CallScriptState.call_script_callback
            )
            yield rx.call_script(
                "inline3()", callback=CallScriptState.call_script_callback
            )
            yield rx.call_script(
                "inline4()", callback=CallScriptState.call_script_callback
            )

        @rx.event
        def call_script_inline_return_callback(self):
            return rx.call_script(
                "inline3()", callback=CallScriptState.call_script_callback
            )

        @rx.event
        def call_script_inline_return_lambda(self):
            return rx.call_script(
                "inline2()",
                callback=lambda result: CallScriptState.call_script_callback_other_arg(
                    result, "lambda"
                ),
            )

        @rx.event
        def get_inline_counter(self):
            return rx.call_script(
                "inline_counter",
                callback=CallScriptState.setvar("inline_counter"),
            )

        @rx.event
        def call_scripts_external_yield(self):
            yield rx.call_script("external1()")
            yield rx.call_script("external2()")
            yield rx.call_script("external3()")
            yield rx.call_script("external4()")

        @rx.event
        def call_script_external_return(self):
            return rx.call_script("external2()")

        @rx.event
        def call_scripts_external_yield_callback(self):
            yield rx.call_script(
                "external1()", callback=CallScriptState.call_script_callback
            )
            yield rx.call_script(
                "external2()", callback=CallScriptState.call_script_callback
            )
            yield rx.call_script(
                "external3()", callback=CallScriptState.call_script_callback
            )
            yield rx.call_script(
                "external4()", callback=CallScriptState.call_script_callback
            )

        @rx.event
        def call_script_external_return_callback(self):
            return rx.call_script(
                "external3()", callback=CallScriptState.call_script_callback
            )

        @rx.event
        def call_script_external_return_lambda(self):
            return rx.call_script(
                "external2()",
                callback=lambda result: CallScriptState.call_script_callback_other_arg(
                    result, "lambda"
                ),
            )

        @rx.event
        def get_external_counter(self):
            return rx.call_script(
                "external_counter",
                callback=CallScriptState.setvar("external_counter"),
            )

        @rx.event
        def call_with_var_f_string(self):
            return rx.call_script(
                f"{rx.Var('inline_counter')} + {rx.Var('external_counter')}",
                callback=CallScriptState.setvar("last_result"),
            )

        @rx.event
        def call_with_var_str_cast(self):
            return rx.call_script(
                f"{rx.Var('inline_counter')!s} + {rx.Var('external_counter')!s}",
                callback=CallScriptState.setvar("last_result"),
            )

        @rx.event
        def call_with_var_f_string_wrapped(self):
            return rx.call_script(
                rx.Var(f"{rx.Var('inline_counter')} + {rx.Var('external_counter')}"),
                callback=CallScriptState.setvar("last_result"),
            )

        @rx.event
        def call_with_var_str_cast_wrapped(self):
            return rx.call_script(
                rx.Var(
                    f"{rx.Var('inline_counter')!s} + {rx.Var('external_counter')!s}"
                ),
                callback=CallScriptState.setvar("last_result"),
            )

        @rx.event
        def set_inline_counter(self, value: str):
            self.inline_counter = int(value)

        @rx.event
        def set_external_counter(self, value: str):
            self.external_counter = int(value)

        @rx.event
        def set_last_result(self, value: str):
            self.last_result = int(value)

        @rx.event
        def set_value(self, value: str):
            self.value = value

        @rx.event
        def set_reflex_result(self, value: str):
            self.reflex_result = value

        @rx.event
        def js_module_backend(self):
            """Call a JavaScript module's function from a backend event.

            Returns:
                The call.
            """
            return page_script.setText("js_module_text", "from the backend")

        @rx.event
        def js_module_then_script(self):
            """Call a module's function, then a script that reads what it did.

            Yields:
                The call, then the script.
            """
            # Each yield is a message of its own, and the script must see what
            # the module's function did.
            yield page_script.setText("js_module_text", "written by the module")
            yield rx.call_script(
                "document.getElementById('js_module_text').textContent",
                callback=CallScriptState.set_reflex_result,
            )

        @rx.event
        def ref_from_backend(self):
            return rx.run_script(
                rx.js.ref("reflex_target").current.value,
                callback=CallScriptState.set_reflex_result,
            )

        @rx.event
        def upload_url_from_backend(self):
            return rx.call_script(
                rx.get_upload_url("a.png"), callback=CallScriptState.set_reflex_result
            )

        @rx.event
        def reset_(self):
            yield rx.call_script("inline_counter = 0; external_counter = 0")
            self.reset()

    app = rx.App()
    Path("assets/external.js").write_text(external_scripts)
    # After rx.App(), which loads the config again.
    rx.config.get_config().frontend_packages.append(
        f"reflex-local-package@file:{local_package.as_posix()}"
    )

    @app.add_page
    def index():
        return rx.vstack(
            rx.input(
                value=CallScriptState.inline_counter.to_string(),
                id="inline_counter",
                read_only=True,
            ),
            rx.input(
                value=CallScriptState.external_counter.to_string(),
                id="external_counter",
                read_only=True,
            ),
            rx.text_area(
                value=CallScriptState.results.to_string(),
                id="results",
                read_only=True,
            ),
            rx.script(inline_scripts),
            rx.script(src="/external.js"),
            rx.button(
                "call_scripts_inline_yield",
                on_click=CallScriptState.call_scripts_inline_yield,
                id="inline_yield",
            ),
            rx.button(
                "call_script_inline_return",
                on_click=CallScriptState.call_script_inline_return,
                id="inline_return",
            ),
            rx.button(
                "call_scripts_inline_yield_callback",
                on_click=CallScriptState.call_scripts_inline_yield_callback,
                id="inline_yield_callback",
            ),
            rx.button(
                "call_script_inline_return_callback",
                on_click=CallScriptState.call_script_inline_return_callback,
                id="inline_return_callback",
            ),
            rx.button(
                "call_script_inline_return_lambda",
                on_click=CallScriptState.call_script_inline_return_lambda,
                id="inline_return_lambda",
            ),
            rx.button(
                "call_scripts_external_yield",
                on_click=CallScriptState.call_scripts_external_yield,
                id="external_yield",
            ),
            rx.button(
                "call_script_external_return",
                on_click=CallScriptState.call_script_external_return,
                id="external_return",
            ),
            rx.button(
                "call_scripts_external_yield_callback",
                on_click=CallScriptState.call_scripts_external_yield_callback,
                id="external_yield_callback",
            ),
            rx.button(
                "call_script_external_return_callback",
                on_click=CallScriptState.call_script_external_return_callback,
                id="external_return_callback",
            ),
            rx.button(
                "call_script_external_return_lambda",
                on_click=CallScriptState.call_script_external_return_lambda,
                id="external_return_lambda",
            ),
            rx.button(
                "Update Inline Counter",
                on_click=CallScriptState.get_inline_counter,
                id="update_inline_counter",
            ),
            rx.button(
                "Update External Counter",
                on_click=CallScriptState.get_external_counter,
                id="update_external_counter",
            ),
            rx.button(
                CallScriptState.value,
                on_click=rx.call_script(
                    "'updated'",
                    callback=CallScriptState.setvar("value"),
                ),
                id="update_value",
            ),
            rx.button("Reset", id="reset", on_click=CallScriptState.reset_),
            rx.button(
                "Relay from backend", on_click=CallScriptState.relay_from_backend
            ),
            rx.button(
                "Relay from browser",
                on_click=CallScriptState.relay_location(
                    CallScriptState.record_location
                ),
            ),
            rx.button(
                "Relay with bound arg",
                on_click=CallScriptState.relay_location(
                    CallScriptState.record_location_with_prefix("bound:")
                ),
            ),
            rx.text(CallScriptState.forwarded.to_string(), id="forwarded"),
            rx.button(
                "await_results",
                on_click=CallScriptState.await_results,
                id="await_results",
            ),
            rx.button(
                "await_user", on_click=CallScriptState.await_user, id="await_user"
            ),
            rx.button(
                "drop_connection",
                # reconnect() connects with the tab's current token, as the
                # frontend does after a dropped connection; socket.connect()
                # would resend the token of the socket's first connect, which
                # a new tab leaves empty for the backend to issue one.
                on_click=rx.call_script(
                    "socket.disconnect();"
                    "socket.once('connect', () => { window.reconnected = true });"
                    "setTimeout(() => socket.reconnect(), window.reconnectAfterMs)"
                ),
                id="drop_connection",
            ),
            rx.button(
                "set_value_busy",
                on_click=CallScriptState.set_value("busy"),
                id="set_value_busy",
            ),
            rx.text(CallScriptState.value, id="value"),
            rx.text_area(
                value=CallScriptState.awaited.join("\n"),
                id="awaited",
                read_only=True,
            ),
            rx.input(
                value=CallScriptState.last_result.to_string(),
                id="last_result",
                read_only=True,
                on_click=CallScriptState.setvar("last_result", 0),
            ),
            rx.button(
                "call_with_var_f_string",
                on_click=CallScriptState.call_with_var_f_string,
                id="call_with_var_f_string",
            ),
            rx.button(
                "call_with_var_str_cast",
                on_click=CallScriptState.call_with_var_str_cast,
                id="call_with_var_str_cast",
            ),
            rx.button(
                "call_with_var_f_string_wrapped",
                on_click=CallScriptState.call_with_var_f_string_wrapped,
                id="call_with_var_f_string_wrapped",
            ),
            rx.button(
                "call_with_var_str_cast_wrapped",
                on_click=CallScriptState.call_with_var_str_cast_wrapped,
                id="call_with_var_str_cast_wrapped",
            ),
            rx.button(
                "call_with_var_f_string_inline",
                on_click=rx.call_script(
                    f"{rx.Var('inline_counter')} + {CallScriptState.last_result}",
                    callback=CallScriptState.setvar("last_result"),
                ),
                id="call_with_var_f_string_inline",
            ),
            rx.button(
                "call_with_var_str_cast_inline",
                on_click=rx.call_script(
                    f"{rx.Var('inline_counter')!s} + {rx.Var('external_counter')!s}",
                    callback=CallScriptState.setvar("last_result"),
                ),
                id="call_with_var_str_cast_inline",
            ),
            rx.button(
                "call_with_var_f_string_wrapped_inline",
                on_click=rx.call_script(
                    rx.Var(
                        f"{rx.Var('inline_counter')} + {CallScriptState.last_result}"
                    ),
                    callback=CallScriptState.setvar("last_result"),
                ),
                id="call_with_var_f_string_wrapped_inline",
            ),
            rx.button(
                "call_with_var_str_cast_wrapped_inline",
                on_click=rx.call_script(
                    rx.Var(
                        f"{rx.Var('inline_counter')!s} + {rx.Var('external_counter')!s}"
                    ),
                    callback=CallScriptState.setvar("last_result"),
                ),
                id="call_with_var_str_cast_wrapped_inline",
            ),
            rx.input(id="reflex_target", default_value="from the ref"),
            rx.input(
                value=CallScriptState.reflex_result, id="reflex_result", read_only=True
            ),
            rx.button(
                "ref_from_string",
                on_click=rx.call_script(
                    "reflex.ref('reflex_target').current.value",
                    callback=CallScriptState.set_reflex_result,
                ),
                id="ref_from_string",
            ),
            rx.button(
                "add_events_from_string",
                on_click=rx.call_script(
                    "reflex.addEvents([reflex.event("
                    f"'{CallScriptState.get_full_name()}.set_reflex_result', "
                    "{value: 'addEvents from a script'})])"
                ),
                id="add_events_from_string",
            ),
            rx.button(
                "ref_from_backend",
                on_click=CallScriptState.ref_from_backend,
                id="ref_from_backend",
            ),
            rx.button(
                "upload_url_from_backend",
                on_click=CallScriptState.upload_url_from_backend,
                id="upload_url_from_backend",
            ),
            rx.text("", id="js_module_text"),
            rx.button(
                "js_module_frontend",
                on_click=page_script.setText("js_module_text", "from a trigger"),
                id="js_module_frontend",
            ),
            rx.button(
                "js_module_backend",
                on_click=CallScriptState.js_module_backend,
                id="js_module_backend",
            ),
            rx.button(
                "js_module_then_script",
                on_click=CallScriptState.js_module_then_script,
                id="js_module_then_script",
            ),
            rx.button(
                "js_module_report",
                on_click=page_script.report(
                    CallScriptState.set_reflex_result, "from a module"
                ),
                id="js_module_report",
            ),
            rx.text("styled by a module's stylesheet", id="js_module_styled"),
            rx.text("", id="js_module_bot"),
            rx.button(
                "js_module_bot",
                on_click=page_script.detectBot(
                    "js_module_bot", "Googlebot/2.1 (+http://www.google.com/bot.html)"
                ),
                id="js_module_bot_button",
            ),
            rx.text("", id="js_module_local"),
            rx.button(
                "js_module_local",
                on_click=page_script.shoutText("js_module_local", "hi"),
                id="js_module_local_button",
            ),
            # Uncalled: the trigger passes the function the input's value.
            rx.el.input(id="js_module_input", on_change=page_script.echo),
            rx.text("", id="js_module_echo"),
        )


@pytest.fixture(scope="module")
def call_script(
    tmp_path_factory, app_harness_env: type[AppHarness]
) -> Generator[AppHarness, None, None]:
    """Start CallScript app at tmp_path via AppHarness.

    In prod mode the bundler builds the JavaScript modules through the link to
    the app's package, as in dev mode its server serves them.

    Args:
        tmp_path_factory: pytest tmp_path_factory fixture
        app_harness_env: harness class for the dev or prod mode under test.

    Yields:
        running AppHarness instance
    """
    with pytest.MonkeyPatch.context() as monkeypatch:
        monkeypatch.setenv("REFLEX_BROWSER_CALL_GRACE_PERIOD", str(GRACE_PERIOD))
        with app_harness_env.create(
            root=tmp_path_factory.mktemp("call_script"),
            app_source=CallScript,
        ) as harness:
            yield harness


@pytest.fixture
def call_script_page(call_script: AppHarness, page: Page) -> Page:
    """Open the app and wait for its session and external scripts.

    Args:
        call_script: harness for the call_script app.
        page: Playwright page.

    Returns:
        The connected Playwright page.
    """
    assert call_script.frontend_url is not None
    page.goto(call_script.frontend_url)
    page.wait_for_function(f"() => {CLIENT_TOKEN_JS} !== null")
    page.wait_for_function("() => typeof external4 !== 'undefined'")
    return page


def test_call_script_with_forwarded_callback(call_script_page: Page):
    """Forward bare and partially bound callbacks through a chain of events.

    Args:
        call_script_page: The hydrated app page.
    """
    page = call_script_page
    location = page.url
    output = page.locator("#forwarded")
    page.get_by_role("button", name="Relay from backend", exact=True).click()
    expect(output).to_have_text(json.dumps([location], separators=(",", ":")))
    page.get_by_role("button", name="Relay from browser", exact=True).click()
    expect(output).to_have_text(json.dumps([location, location], separators=(",", ":")))
    page.get_by_role("button", name="Relay with bound arg", exact=True).click()
    expect(output).to_have_text(
        json.dumps([location, location, "bound:" + location], separators=(",", ":"))
    )


@pytest.mark.parametrize("script", ["inline", "external"])
def test_call_script(
    call_script: AppHarness,
    call_script_page: Page,
    script: str,
):
    """Test calling javascript functions from python.

    Args:
        call_script: harness for CallScript app.
        call_script_page: Playwright page.
        script: The type of script to test.
    """
    reset_button = call_script_page.locator("#reset")
    update_counter_button = call_script_page.locator(f"#update_{script}_counter")
    counter = call_script_page.locator(f"#{script}_counter")
    results = call_script_page.locator("#results")
    yield_button = call_script_page.locator(f"#{script}_yield")
    return_button = call_script_page.locator(f"#{script}_return")
    yield_callback_button = call_script_page.locator(f"#{script}_yield_callback")
    return_callback_button = call_script_page.locator(f"#{script}_return_callback")
    return_lambda_button = call_script_page.locator(f"#{script}_return_lambda")

    yield_button.click()
    update_counter_button.click()
    expect(counter).to_have_value("4", timeout=15_000)
    reset_button.click()
    expect(counter).to_have_value("0", timeout=15_000)
    return_button.click()
    update_counter_button.click()
    expect(counter).to_have_value("1", timeout=15_000)
    reset_button.click()
    expect(counter).to_have_value("0", timeout=15_000)

    yield_callback_button.click()
    update_counter_button.click()
    expect(counter).to_have_value("4", timeout=15_000)
    expect(results).to_have_value(
        f'["{script}1",null,{{"{script}3":42,"a":[1,2,3],"s":"js","o":{{"a":1,"b":2}}}},"async {script}4"]',
        timeout=15_000,
    )
    reset_button.click()
    expect(counter).to_have_value("0", timeout=15_000)

    return_callback_button.click()
    update_counter_button.click()
    expect(counter).to_have_value("1", timeout=15_000)
    expect(results).to_have_value(
        f'[{{"{script}3":42,"a":[1,2,3],"s":"js","o":{{"a":1,"b":2}}}}]',
        timeout=15_000,
    )
    reset_button.click()
    expect(counter).to_have_value("0", timeout=15_000)

    return_lambda_button.click()
    update_counter_button.click()
    expect(counter).to_have_value("1", timeout=15_000)
    expect(results).to_have_value('[["lambda",null]]', timeout=15_000)
    reset_button.click()
    expect(counter).to_have_value("0", timeout=15_000)

    # Check that triggering script from event trigger calls callback
    update_value_button = call_script_page.locator("#update_value")
    update_value_button.click()

    expect(update_value_button).to_have_text("updated", timeout=15_000)


def test_call_script_w_var(
    call_script: AppHarness,
    call_script_page: Page,
):
    """Test evaluating javascript expressions containing Vars.

    Args:
        call_script: harness for CallScript app.
        call_script_page: Playwright page.
    """
    last_result = call_script_page.locator("#last_result")
    expect(last_result).to_have_value("0")
    inline_return_button = call_script_page.locator("#inline_return")
    call_with_var_f_string_button = call_script_page.locator("#call_with_var_f_string")
    call_with_var_str_cast_button = call_script_page.locator("#call_with_var_str_cast")
    call_with_var_f_string_wrapped_button = call_script_page.locator(
        "#call_with_var_f_string_wrapped"
    )
    call_with_var_str_cast_wrapped_button = call_script_page.locator(
        "#call_with_var_str_cast_wrapped"
    )
    call_with_var_f_string_inline_button = call_script_page.locator(
        "#call_with_var_f_string_inline"
    )
    call_with_var_str_cast_inline_button = call_script_page.locator(
        "#call_with_var_str_cast_inline"
    )
    call_with_var_f_string_wrapped_inline_button = call_script_page.locator(
        "#call_with_var_f_string_wrapped_inline"
    )
    call_with_var_str_cast_wrapped_inline_button = call_script_page.locator(
        "#call_with_var_str_cast_wrapped_inline"
    )

    inline_return_button.click()
    call_with_var_f_string_button.click()
    expect(last_result).to_have_value("1")

    inline_return_button.click()
    call_with_var_str_cast_button.click()
    expect(last_result).to_have_value("2")

    inline_return_button.click()
    call_with_var_f_string_wrapped_button.click()
    expect(last_result).to_have_value("3")

    inline_return_button.click()
    call_with_var_str_cast_wrapped_button.click()
    expect(last_result).to_have_value("4")

    inline_return_button.click()
    call_with_var_f_string_inline_button.click()
    expect(last_result).to_have_value("9")

    inline_return_button.click()
    call_with_var_str_cast_inline_button.click()
    expect(last_result).to_have_value("6")

    inline_return_button.click()
    call_with_var_f_string_wrapped_inline_button.click()
    expect(last_result).to_have_value("13")

    inline_return_button.click()
    call_with_var_str_cast_wrapped_inline_button.click()
    expect(last_result).to_have_value("8")


def test_reflex_api(call_script_page: Page):
    """Scripts reach Reflex through `reflex`, from strings and from `rx.js`.

    Args:
        call_script_page: Playwright page.
    """
    result = call_script_page.locator("#reflex_result")

    call_script_page.locator("#ref_from_string").click()
    expect(result).to_have_value("from the ref")

    call_script_page.locator("#add_events_from_string").click()
    expect(result).to_have_value("addEvents from a script")

    call_script_page.locator("#reflex_target").fill("typed, read by the backend")
    call_script_page.locator("#ref_from_backend").click()
    expect(result).to_have_value("typed, read by the backend")

    # A script from the backend still reads `env` from env.json.
    call_script_page.locator("#upload_url_from_backend").click()
    expect(result).to_have_value(f"{get_config().api_url}/_upload/a.png")


def test_js_module(call_script_page: Page):
    """Functions of a JavaScript module imported from Python run by name.

    Args:
        call_script_page: Playwright page.
    """
    text = call_script_page.locator("#js_module_text")

    call_script_page.locator("#js_module_frontend").click()
    expect(text).to_have_text("from a trigger")

    call_script_page.locator("#js_module_backend").click()
    expect(text).to_have_text("from the backend")

    call_script_page.locator("#js_module_report").click()
    expect(call_script_page.locator("#reflex_result")).to_have_value("from a module")

    call_script_page.locator("#js_module_then_script").click()
    expect(call_script_page.locator("#reflex_result")).to_have_value(
        "written by the module"
    )


def test_js_module_stub(call_script: AppHarness):
    """A typed stub is written next to the module from its JSDoc.

    Args:
        call_script: harness for CallScript app.
    """
    package = sys.modules[call_script.app_name]
    module = Path(package.__path__[0]) / "page_script.js"
    handler = "_str | _Var[_str] | _EventCallback[*_tuple[_Any, ...]]"
    assert module.with_suffix(".pyi").read_text() == (
        "# Generated by Reflex from page_script.js; do not edit.\n"
        "# fmt: off\n"
        "# isort: skip_file\n"
        "# ruff: noqa\n"
        "from builtins import str as _str, tuple as _tuple\n"
        "from typing import Any as _Any\n"
        "\n"
        "from reflex_base.event import EventCallback as _EventCallback, "
        "EventHandler as _EventHandler, EventSpec as _EventSpec\n"
        "from reflex_base.vars.base import Var as _Var\n"
        "\n"
        "class __setText(_EventHandler):\n"
        f"    def __call__(self, id: {handler}, text: {handler}, /) -> _EventSpec: ...\n"
        "setText: __setText\n"
        "class __report(_EventHandler):\n"
        f"    def __call__(self, handler: {handler}, value: {handler}, /) -> _EventSpec: ...\n"
        "report: __report\n"
        "class __detectBot(_EventHandler):\n"
        "    def __call__(self, id: _Any, agent: _Any, /) -> _EventSpec: ...\n"
        "detectBot: __detectBot\n"
        "class __shoutText(_EventHandler):\n"
        "    def __call__(self, id: _Any, text: _Any, /) -> _EventSpec: ...\n"
        "shoutText: __shoutText\n"
        "class __echo(_EventHandler):\n"
        "    def __call__(self, value: _Any, /) -> _EventSpec: ...\n"
        "echo: __echo\n"
    )


def test_js_module_bundles_its_imports(call_script_page: Page):
    """A module bundled through the link to the app's package reaches its imports.

    Its npm package, a frontend package installed from a local directory, and
    the stylesheet it imports, with that stylesheet's own `@import`, are all
    bundled; a function bound to a trigger uncalled gets the trigger's value.

    Args:
        call_script_page: Playwright page.
    """
    expect(call_script_page.locator("#js_module_styled")).to_have_css(
        "color", "rgb(1, 2, 3)"
    )

    call_script_page.locator("#js_module_bot_button").click()
    expect(call_script_page.locator("#js_module_bot")).to_have_text("true")

    call_script_page.locator("#js_module_local_button").click()
    expect(call_script_page.locator("#js_module_local")).to_have_text("HI! (bot: true)")

    call_script_page.locator("#js_module_input").fill("typed")
    expect(call_script_page.locator("#js_module_echo")).to_have_text("echo: typed")


def test_await_call_script(call_script: AppHarness, call_script_page: Page):
    """A background handler awaits the value, error or timeout of a browser script.

    Args:
        call_script: harness for CallScript app.
        call_script_page: Playwright page.
    """
    expected_lines = (
        "{'inline3': 42, 'a': [1, 2, 3], 's': 'js', 'o': {'a': 1, 'b': 2}}",
        "'async inline4'",
        "[1, 'two', None]",
        "None",
        "BrowserScriptError: ReferenceError: missing_function is not defined",
        (
            "BrowserResultSerializationError: TypeError: The script returned a DOM "
            "node or window, which JSON cannot carry; return the data you need from "
            "it instead."
        ),
        (
            "TimeoutError: The browser did not return a result for `_call_script` "
            "within 0.5 s. If the script needs longer, pass a longer `timeout=` "
            "to the call (or `timeout=None` to wait without a limit) or raise "
            "`browser_call_timeout` in rxconfig.py; if it returns a promise, make "
            "sure the promise settles."
        ),
    )
    call_script_page.locator("#await_results").click()
    expect(call_script_page.locator("#awaited")).to_have_value(
        "\n".join(expected_lines), timeout=15_000
    )


def _await_user(page: Page) -> None:
    """Start the awaited script that waits for the test to answer.

    Args:
        page: Playwright page.
    """
    page.locator("#await_user").click()
    page.wait_for_function("() => typeof window.answerAwaited === 'function'")


def test_awaited_script_does_not_hold_up_other_events(
    call_script: AppHarness, call_script_page: Page
):
    """While an awaited script waits on the user, the tab's other events still run.

    Args:
        call_script: harness for CallScript app.
        call_script_page: Playwright page.
    """
    _await_user(call_script_page)
    call_script_page.locator("#set_value_busy").click()
    expect(call_script_page.locator("#value")).to_have_text("busy")
    call_script_page.evaluate("window.answerAwaited({answer: 'yes'})")
    expect(call_script_page.locator("#awaited")).to_have_value("{'answer': 'yes'}")


def _drop_connection(page: Page, reconnect_after_ms: int) -> str:
    """Drop the tab's socket and connect it again after a delay.

    Args:
        page: Playwright page.
        reconnect_after_ms: Milliseconds until the socket connects again.

    Returns:
        The client token the tab had before the drop.
    """
    token = page.evaluate(CLIENT_TOKEN_JS)
    page.evaluate(
        f"window.reconnectAfterMs = {reconnect_after_ms}; window.reconnected = false"
    )
    page.locator("#drop_connection").click()
    return token


def _assert_reconnected_with(page: Page, token: str) -> None:
    """Wait for the dropped socket to connect again and check it kept the tab's token.

    The calls a tab awaits are filed under its client token, so a reconnect
    that comes back with another token can never settle them.

    Args:
        page: Playwright page.
        token: The client token the tab had before the drop.
    """
    page.wait_for_function("() => window.reconnected === true")
    assert page.evaluate(CLIENT_TOKEN_JS) == token


def test_awaited_result_arrives_after_a_reconnect_within_the_grace_period(
    call_script: AppHarness, call_script_page: Page
):
    """A result sent while the socket is down reaches the backend once it reconnects in time.

    Args:
        call_script: harness for CallScript app.
        call_script_page: Playwright page.
    """
    _await_user(call_script_page)
    token = _drop_connection(call_script_page, 300)
    call_script_page.evaluate("window.answerAwaited('after the drop')")
    _assert_reconnected_with(call_script_page, token)
    expect(call_script_page.locator("#awaited")).to_have_value("'after the drop'")


def test_awaited_call_fails_when_the_tab_stays_away_past_the_grace_period(
    call_script: AppHarness, call_script_page: Page
):
    """A tab that reconnects only after the grace period has its call failed.

    Args:
        call_script: harness for CallScript app.
        call_script_page: Playwright page.
    """
    _await_user(call_script_page)
    token = _drop_connection(call_script_page, int(GRACE_PERIOD * 1000) + 1500)
    _assert_reconnected_with(call_script_page, token)
    expect(call_script_page.locator("#awaited")).to_have_value(
        "BrowserDisconnectedError: The browser tab did not reconnect to this "
        "backend worker within browser_call_grace_period "
        f"({GRACE_PERIOD} s), so the script's result is lost: the tab was "
        "closed, lost its connection for longer, or reconnected to another "
        "backend worker, which cannot pass the result on. Catch "
        "BrowserDisconnectedError where the user may close the tab, raise "
        "`browser_call_grace_period` in rxconfig.py if connections drop for "
        "longer, and with several backend workers route each tab to one worker "
        "(sticky sessions).",
        timeout=10_000,
    )


def test_awaited_call_fails_at_once_when_the_page_reloads(
    call_script: AppHarness, call_script_page: Page
):
    """Reloading the page stops the script, so the call fails without waiting out the grace period.

    Args:
        call_script: harness for CallScript app.
        call_script_page: Playwright page.
    """
    _await_user(call_script_page)
    call_script_page.reload()
    expect(call_script_page.locator("#awaited")).to_have_value(
        "BrowserDisconnectedError: The browser tab reloaded or left the page "
        "before the script returned a result, so the script stopped. Catch "
        "BrowserDisconnectedError where the user may reload or leave the page "
        "while the script runs."
    )
