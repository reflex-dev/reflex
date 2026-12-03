"""Tests for reflex_components_ui.agent."""

from collections.abc import Callable
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
from reflex_base.utils.imports import ImportVar
from reflex_components_ui.agent import Agent, AgentError, module, options
from reflex_components_ui.components._agent import AgentBridge
from reflex_components_ui.components.checkbox import Checkbox
from reflex_components_ui.layout.theme import AppTheme
from reflex_components_ui.plugin import UIPlugin

import reflex as rx

DEFAULT_MODULE = """// Written by rx.plugins.UIPlugin from its agent option.
import { createAgent, registerTools } from "@ui-sdk/react/agent";

// What the bridge sees of the native controls of rx.ui.
import "./agent-controls.js";

const allow = undefined;

// The bridge finds the components a page renders from here on, so it
// is created when the root of the app imports this module, before the
// page hydrates. A server render has no page to watch.
export const agent =
  typeof document === "undefined"
    ? null
    : createAgent({ allow });

if (agent !== null) {
  window.reflexUIAgent = agent;
}
"""


def test_module_creates_the_bridge_when_it_is_imported():
    """With no options, the bridge asks a person for a marked step and registers no tools."""
    assert module(Agent()) == DEFAULT_MODULE


def test_module_passes_allow_and_timeout_and_registers_the_tools():
    """``allow`` decides the steps of the bridge and those WebMCP asks for."""
    agent = Agent(webmcp=True, allow="(step) => step.ref !== 'Delete'", timeout=2000)
    assert module(agent) == (
        DEFAULT_MODULE
        .replace(
            "const allow = undefined;", "const allow = (step) => step.ref !== 'Delete';"
        )
        .replace("createAgent({ allow });", "createAgent({ allow, timeout: 2000 });")
        .replace(
            "  window.reflexUIAgent = agent;\n",
            "  window.reflexUIAgent = agent;\n"
            "  registerTools(agent, { allow: allow ?? (() => false) });\n",
        )
    )


def test_allow_given_as_a_var():
    """A function Var is written as its javascript."""
    allow = rx.vars.FunctionStringVar.create("(step) => true")
    assert module(Agent(allow=allow)) == DEFAULT_MODULE.replace(
        "const allow = undefined;", "const allow = (step) => true;"
    )


def test_allow_that_needs_the_page_is_refused():
    """``allow`` runs before the page renders: a Var with state cannot be it."""

    class AllowState(rx.State):
        allowed: bool = True

    with pytest.raises(AgentError) as error:
        Agent(allow=AllowState.allowed)  # pyright: ignore[reportArgumentType]
    assert str(error.value) == (
        "rx.ui.Agent: allow runs before the page renders, so it can use no "
        "state, hook or import. Give it a javascript function that stands alone."
    )


@pytest.mark.parametrize("timeout", [0, -5, 1.5, True])
def test_timeout_is_a_positive_number_of_milliseconds(timeout: object):
    """A timeout that is not a positive int is refused."""
    with pytest.raises(AgentError) as error:
        Agent(timeout=timeout)  # pyright: ignore[reportArgumentType]
    assert str(error.value) == (
        f"rx.ui.Agent: timeout is a positive number of milliseconds, not {timeout!r}."
    )


def test_options_of_the_plugin():
    """True is the bridge with its defaults, False none, and anything else an error."""
    agent = Agent(webmcp=True)
    assert (options(True), options(False), options(agent)) == (Agent(), None, agent)
    with pytest.raises(AgentError) as error:
        options("yes")  # pyright: ignore[reportArgumentType]
    assert str(error.value) == (
        "rx.plugins.UIPlugin: agent must be True, False or an rx.ui.Agent(...), "
        "not str."
    )


def test_bridge_imports_the_module_for_what_it_does():
    """The element renders nothing, and makes the root import the module and install UI SDK."""
    bridge = AgentBridge.create()
    assert bridge.render() == {"name": "Fragment", "props": [], "children": []}
    imports = bridge._get_all_imports()
    assert imports[""] == [ImportVar(tag="$/reflex-ui/agent.js")]
    assert imports["@ui-sdk/react@0.1.0-beta.17"] == [ImportVar(tag=None, render=False)]


def test_plugin_writes_the_module_only_when_the_bridge_is_on():
    """An app without the bridge has no module that creates it."""
    off = [path for path, _ in UIPlugin().get_static_assets()]
    on = UIPlugin(agent=True).get_static_assets()
    assert Path("reflex-ui/agent.js") not in off
    assert on == [
        *UIPlugin().get_static_assets(),
        (Path("reflex-ui/agent.js"), DEFAULT_MODULE),
    ]


def test_plugin_wraps_the_app_in_the_bridge():
    """The bridge wraps the app beside its theme, only when it is on."""
    plugin = UIPlugin(agent=True)
    page = SimpleNamespace(app_wrap_components={})
    plugin.compile_page(page)  # pyright: ignore[reportArgumentType]
    assert {
        key: type(component) for key, component in page.app_wrap_components.items()
    } == {(10, "ReflexUIAgent"): AgentBridge, (15, "ReflexUITheme"): AppTheme}
    page = SimpleNamespace(app_wrap_components={})
    UIPlugin().compile_page(page)  # pyright: ignore[reportArgumentType]
    assert list(page.app_wrap_components) == [(15, "ReflexUITheme")]


@pytest.mark.parametrize(
    ("create", "kind"),
    [
        # The input itself: rx.ui.checkbox() puts it in a label.
        (lambda: Checkbox.create(), "checkbox"),
        (lambda: rx.ui.switch(), "switch"),
        (
            lambda: rx.ui.segmented_control.root(
                rx.ui.segmented_control.item("A", value="a"), name="view"
            ),
            "segmented-control",
        ),
        (
            lambda: rx.ui.radio_group.root(
                rx.ui.radio_group.item(value="a"), name="choice"
            ),
            "radio-group",
        ),
        (
            lambda: rx.ui.radio_cards.root(
                rx.ui.radio_cards.item("A", value="a"), name="choice"
            ),
            "radio-group",
        ),
        (
            lambda: rx.ui.checkbox_group.root(
                rx.ui.checkbox_group.item("A", value="a"), name="choice"
            ),
            "checkbox-group",
        ),
        (
            lambda: rx.ui.checkbox_cards.root(
                rx.ui.checkbox_cards.item("A", value="a"), name="choice"
            ),
            "checkbox-group",
        ),
        # The input itself, which the field's box holds.
        (lambda: rx.ui.input(placeholder="Name").children[0], "input"),
    ],
)
def test_native_controls_are_parts_of_the_bridge_only_when_it_is_on(
    monkeypatch: pytest.MonkeyPatch, create: Callable[[], Any], kind: str
):
    """With the bridge on, a native control renders through the element that hands it to its kind; without it, as it is."""
    from reflex_base.config import get_config

    monkeypatch.setattr(get_config(), "plugins", [UIPlugin()])
    off = create().render()
    monkeypatch.setattr(get_config(), "plugins", [UIPlugin(agent=True)])
    on = create().render()
    # The props of the element are the same, but for the kind it is.
    assert sorted(prop for prop in on["props"] if prop != f'rxAgent:"{kind}"') == (
        sorted(off["props"])
        if off["name"] == "ReflexUIScoped"
        else sorted([*off["props"], f"rxAs:{off['name']}"])
    )
    assert on["name"] == "ReflexUIScoped"


def test_ui_sdks_textarea_is_no_native_control_of_the_bridge(
    monkeypatch: pytest.MonkeyPatch,
):
    """The textarea of a text area is UI SDK's, which the bridge sees itself: it is rendered as it is."""
    from reflex_base.config import get_config

    monkeypatch.setattr(get_config(), "plugins", [UIPlugin(agent=True)])
    rendered = rx.ui.text_area(placeholder="Notes").children[0].render()
    assert (rendered["name"], rendered["props"]) == (
        "UISDKTextarea",
        [
            "className:sx_8eecb42f44_c",
            '"data-rx-text-area-input":""',
            'placeholder:"Notes"',
        ],
    )


class AgentFormState(rx.State):
    """What an input of a form an agent fills in is bound to."""

    email: str = ""

    @rx.event
    def set_email(self, value: str):
        """Take the text.

        Args:
            value: The text of the input.
        """
        self.email = value


def test_an_input_bound_to_state_is_a_part_of_the_bridge_inside_its_wrapper(
    monkeypatch: pytest.MonkeyPatch,
):
    """The wrapper that keeps what is typed renders the element that hands the input to the bridge, in place of the input."""
    from reflex_base.config import get_config

    monkeypatch.setattr(get_config(), "plugins", [UIPlugin(agent=True)])
    wrapper = rx.ui.input(
        value=AgentFormState.email, on_change=AgentFormState.set_email
    ).children[0]
    rendered = wrapper.render()
    name = AgentFormState.get_full_name()
    email = f"{AgentFormState.email!s}"
    assert (rendered["name"], rendered["props"]) == (
        "DebounceInput",
        [
            "className:sx_345c25de08_c",
            '"data-rx-text-field-input":""',
            "debounceTimeout:300",
            "element:ReflexUIScoped",
            (
                f'onChange:((_e) => (addEvents([(ReflexEvent("{name}.set_email", '
                '({ ["value"] : _e?.["target"]?.["value"] }), ({  })))], [_e], '
                "({  }))))"
            ),
            'rxAgent:"input"',
            'rxAs:"input"',
            "spellCheck:false",
            f'value:(isNotNullOrUndefined({email}) ? {email} : "")',
        ],
    )
