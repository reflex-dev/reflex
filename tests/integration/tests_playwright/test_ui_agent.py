"""An agent drives the rx.ui components of a page through UI SDK's bridge."""

from __future__ import annotations

import json
from collections.abc import Generator

import pytest
from playwright.sync_api import Page, expect

from reflex.testing import AppHarness


def AgentApp():
    """An app whose page an agent fills in: its components are bound to state."""
    from reflex_base.event import passthrough_event_spec
    from reflex_components_ui.event import with_details

    import reflex as rx

    class Toggle(rx.ui.SDKComponent):
        """A part of UI SDK that rx.ui does not wrap, wrapped by the app."""

        library = rx.ui.SDKComponent.entry("toggle")
        tag = "Toggle"

        pressed: rx.Var[bool]
        on_pressed_change: rx.EventHandler[with_details(passthrough_event_spec(bool))]

    class AgentState(rx.State):
        plan: rx.Field[str] = rx.field("free")
        volume: rx.Field[list[float]] = rx.field(default_factory=lambda: [30.0])
        section: rx.Field[str] = rx.field("account")
        region: rx.Field[str] = rx.field("eu")
        alerts: rx.Field[bool] = rx.field(False)
        view: rx.Field[str] = rx.field("list")
        email: rx.Field[str] = rx.field("")
        toppings: rx.Field[list[str]] = rx.field(default_factory=list)
        bold: rx.Field[bool] = rx.field(False)
        sources: rx.Field[list[str]] = rx.field(default_factory=list)

        @rx.event
        def set_plan(self, value: str, details: rx.ui.ChangeDetails):
            self.plan = value
            self.sources.append(f"plan:{details['source']}")

        @rx.event
        def set_volume(self, value: list[float], details: rx.ui.ChangeDetails):
            self.volume = value
            self.sources.append(f"volume:{details['source']}")

        @rx.event
        def set_section(self, value: str, details: rx.ui.ChangeDetails):
            self.section = value
            self.sources.append(f"section:{details['source']}")

        @rx.event
        def set_alerts(self, checked: bool, details: rx.ui.ChangeDetails):
            self.alerts = checked
            self.sources.append(f"alerts:{details['source']}")

        @rx.event
        def set_view(self, value: str, details: rx.ui.ChangeDetails):
            self.view = value
            self.sources.append(f"view:{details['source']}")

        @rx.event
        def set_email(self, value: str, details: rx.ui.ChangeDetails):
            self.email = value
            self.sources.append(f"email:{details['source']}")

        @rx.event
        def set_toppings(self, value: list[str], details: rx.ui.ChangeDetails):
            self.toppings = value
            self.sources.append(f"toppings:{details['source']}")

        @rx.event
        def set_bold(self, pressed: bool, details: rx.ui.ChangeDetails):
            self.bold = pressed
            self.sources.append(f"bold:{details['source']}")

        @rx.event
        def set_region(self, value: str):
            self.region = value

    def index():
        return rx.el.main(
            rx.ui.select.root(
                rx.ui.select.trigger(aria_label="Plan"),
                rx.ui.select.content(
                    rx.ui.select.item("Free", value="free"),
                    rx.ui.select.item("Pro", value="pro"),
                    rx.ui.select.item("Team", value="team"),
                ),
                value=AgentState.plan,
                on_change=AgentState.set_plan,
            ),
            rx.ui.slider(
                value=AgentState.volume,
                on_change=AgentState.set_volume,
                aria_label="Volume",
                min=0,
                max=100,
            ),
            rx.ui.tabs.root(
                rx.ui.tabs.list(
                    rx.ui.tabs.trigger("Account", value="account"),
                    rx.ui.tabs.trigger("Billing", value="billing"),
                ),
                rx.ui.tabs.content("Account settings", value="account"),
                rx.ui.tabs.content("Billing settings", value="billing"),
                value=AgentState.section,
                on_change=AgentState.set_section,
            ),
            # A step on it asks the app's `allow`, which refuses it.
            rx.ui.select.root(
                # On a part the page renders: the root of a select is none.
                rx.ui.select.trigger(
                    aria_label="Region", data_agent_confirm="Never move the data"
                ),
                rx.ui.select.content(
                    rx.ui.select.item("Europe", value="eu"),
                    rx.ui.select.item("America", value="us"),
                ),
                value=AgentState.region,
                on_change=AgentState.set_region,
            ),
            # Native controls, which work before the page's javascript loads.
            rx.el.label(
                rx.ui.checkbox(
                    checked=AgentState.alerts,
                    on_change=AgentState.set_alerts,
                    id="alerts",
                ),
                "Alerts",
            ),
            rx.ui.segmented_control.root(
                rx.ui.segmented_control.item("List", value="list"),
                rx.ui.segmented_control.item("Grid", value="grid"),
                value=AgentState.view,
                on_change=AgentState.set_view,
                aria_label="View",
            ),
            rx.el.label("Email", html_for="email"),
            rx.ui.input(
                id="email", value=AgentState.email, on_change=AgentState.set_email
            ),
            rx.ui.text_area(aria_label="Notes"),
            rx.ui.checkbox_group.root(
                rx.ui.checkbox_group.item("Cheese", value="cheese"),
                rx.ui.checkbox_group.item("Olives", value="olives"),
                value=AgentState.toppings,
                on_value_change=AgentState.set_toppings,
                aria_label="Toppings",
            ),
            # Read as its value, though no step may change it.
            rx.ui.radio_group.root(
                rx.ui.radio_group.item("Small", value="s"),
                rx.ui.radio_group.item("Large", value="l"),
                default_value="l",
                disabled=True,
                aria_label="Size",
            ),
            Toggle.create(
                "Bold",
                pressed=AgentState.bold,
                on_pressed_change=AgentState.set_bold,
                id="bold",
            ),
            rx.el.span(AgentState.bold.to_string(), id="bold-value"),
            rx.el.span(AgentState.alerts.to_string(), id="alerts-value"),
            rx.el.span(AgentState.email, id="email-value"),
            rx.el.span(AgentState.toppings.to_string(), id="toppings-value"),
            rx.el.span(AgentState.view, id="view"),
            rx.el.span(AgentState.plan, id="plan"),
            rx.el.span(AgentState.volume.to_string(), id="volume"),
            rx.el.span(AgentState.section, id="section"),
            rx.el.span(AgentState.region, id="region"),
            rx.el.span(AgentState.sources.to_string(), id="sources"),
            rx.el.span(rx.cond(AgentState.is_hydrated, "ready", "waiting"), id="ready"),
        )

    app = rx.App()
    app.add_page(index)

    config = rx.config.get_config()
    config.plugins = [
        rx.plugins.UIPlugin(  # pyright: ignore[reportPrivateImportUsage]
            agent=rx.ui.Agent(
                webmcp=True,
                allow='(step) => !step.confirm?.startsWith("Never")',
            )
        )
    ]


# What the agent sees of the native controls of the page.
NATIVE = [
    {
        "ref": "c5",
        "component": "checkbox",
        "actions": ["setChecked"],
        "label": "Alerts",
        "checked": False,
    },
    {
        "ref": "c6",
        "component": "segmented-control",
        "actions": ["setValue"],
        "label": "View",
        "value": "list",
        "items": [
            {"value": "list", "label": "List"},
            {"value": "grid", "label": "Grid"},
        ],
    },
    {
        "ref": "c7",
        "component": "input",
        "actions": ["setValue", "clear"],
        "label": "Email",
        "value": "",
    },
    {
        "ref": "c8",
        "component": "textarea",
        "actions": ["setValue", "clear"],
        "label": "Notes",
        "value": "",
    },
    {
        "ref": "c9",
        "component": "checkbox-group",
        "actions": ["setValue"],
        "label": "Toppings",
        "value": [],
        "items": [
            {"value": "cheese", "label": "Cheese"},
            {"value": "olives", "label": "Olives"},
        ],
    },
    # Disabled, so no step may change it, but read as the value it shows.
    {
        "ref": "c10",
        "component": "radio-group",
        "actions": ["setValue"],
        "label": "Size",
        "value": "l",
    },
]


@pytest.fixture(scope="module")
def agent_app(
    app_harness_env: type[AppHarness], tmp_path_factory: pytest.TempPathFactory
) -> Generator[AppHarness, None, None]:
    """Run the app in dev or prod.

    Args:
        app_harness_env: AppHarness (dev) or AppHarnessProd (prod).
        tmp_path_factory: pytest fixture for creating temporary directories.

    Yields:
        The running harness.
    """
    name = f"ui_agent_{app_harness_env.__name__.lower()}"
    with app_harness_env.create(
        root=tmp_path_factory.mktemp(name), app_name=name, app_source=AgentApp
    ) as harness:
        assert harness.app_instance is not None, "app is not running"
        yield harness


def test_an_agent_reads_and_fills_in_the_page(agent_app: AppHarness, page: Page):
    """An agent sees the components bound to state, and its steps reach their handlers.

    Each step calls the handler a person's change calls, which is told the
    change came from the agent, and the components follow the state.
    """
    assert agent_app.frontend_url is not None
    page.goto(agent_app.frontend_url)
    expect(page.locator("#ready")).to_have_text("ready")
    assert page.evaluate("window.reflexUIAgent.snapshot()") == [
        {
            "ref": "c1",
            "component": "select",
            "actions": ["setOpen", "setValue", "clear", "setQuery"],
            "label": "Plan",
            "open": False,
            "value": "free",
            "query": "",
        },
        {
            "ref": "c2",
            "component": "slider",
            "actions": ["setValue"],
            "label": "Volume",
            "value": [30],
            "min": 0,
            "max": 100,
            "step": 1,
        },
        {
            "ref": "c3",
            "component": "tabs",
            "actions": ["setValue"],
            "value": "account",
            "items": [
                {"value": "account", "label": "Account"},
                {"value": "billing", "label": "Billing"},
            ],
        },
        {
            "ref": "c4",
            "component": "select",
            "actions": ["setOpen", "setValue", "clear", "setQuery"],
            "label": "Region",
            "open": False,
            "value": "eu",
            "query": "",
            "confirm": "Never move the data",
        },
        *NATIVE,
        TOGGLE,
    ]

    result = page.evaluate(
        """window.reflexUIAgent.act({ steps: [
            { ref: "Plan", action: "setValue", args: ["pro"] },
            { ref: "Volume", action: "setValue", args: [[60]] },
            { ref: "c3", action: "setValue", args: ["billing"] },
        ] })"""
    )
    assert (result["ok"], result["values"]) == (
        True,
        {
            "c1 Plan": "pro",
            "c2 Volume": [60],
            "c3 tabs": "billing",
            "c4 Region": "eu",
            "c5 Alerts": False,
            "c6 View": "list",
            "c7 Email": "",
            "c8 Notes": "",
            "c9 Toppings": [],
            "c10 Size": "l",
        },
    )
    expect(page.locator("#plan")).to_have_text("pro")
    expect(page.locator("#volume")).to_have_text("[60]")
    expect(page.locator("#section")).to_have_text("billing")
    expect(page.locator("#sources")).to_have_text(
        '["plan:agent","volume:agent","section:agent"]'
    )
    # The app's `allow` refuses a step on an element that asks for a person.
    refused = page.evaluate(
        """window.reflexUIAgent.act({ steps: [
            { ref: "Region", action: "setValue", args: ["us"] },
        ] })"""
    )
    assert (refused["ok"], refused["error"]) == (
        False,
        {"step": 0, "message": 'The person said no to "Never move the data".'},
    )
    expect(page.locator("#region")).to_have_text("eu")
    # The components follow the state they are bound to.
    expect(page.get_by_role("combobox", name="Plan")).to_have_text("Pro")
    expect(page.get_by_role("tab", name="Billing")).to_have_attribute(
        "aria-selected", "true"
    )
    expect(
        page.get_by_role("group", name="Volume").get_by_role("slider")
    ).to_have_value("60")


def test_a_slider_bound_to_state_keeps_every_fast_key_step(
    agent_app: AppHarness, page: Page
):
    """Two steps pressed before the state echoes the first are both taken.

    The second step starts from the value the slider reported, not from the
    one the state has not yet sent back.
    """
    assert agent_app.frontend_url is not None
    page.goto(agent_app.frontend_url)
    expect(page.locator("#ready")).to_have_text("ready")
    thumb = page.get_by_role("group", name="Volume").get_by_role("slider")
    thumb.focus()
    page.keyboard.press("ArrowRight")
    page.keyboard.press("ArrowRight")
    page.keyboard.press("ArrowRight")
    expect(page.locator("#volume")).to_have_text("[33]")
    expect(thumb).to_have_value("33")


def test_an_agent_changes_native_controls(agent_app: AppHarness, page: Page):
    """A native checkbox and a segmented control are in the agent's snapshot, and its steps reach their handlers.

    The controls stay native inputs; the bridge changes them as a person
    does, and the handler is told the change came from the agent.
    """
    assert agent_app.frontend_url is not None
    page.goto(agent_app.frontend_url)
    expect(page.locator("#ready")).to_have_text("ready")
    native = page.evaluate(
        "window.reflexUIAgent.snapshot().filter((entry) => "
        "Number(entry.ref.slice(1)) >= 5 && entry.component !== 'toggle')"
    )
    assert native == NATIVE
    result = page.evaluate(
        """window.reflexUIAgent.act({ steps: [
            { ref: "Alerts", action: "setChecked", args: [true] },
            { ref: "View", action: "setValue", args: ["grid"] },
            { ref: "Email", action: "setValue", args: ["ada@example.com"] },
            { ref: "Toppings", action: "setValue", args: [["olives", "Cheese"]] },
        ] })"""
    )
    assert result["ok"] is True
    expect(page.locator("#alerts-value")).to_have_text("true")
    expect(page.locator("#view")).to_have_text("grid")
    expect(page.locator("#email-value")).to_have_text("ada@example.com")
    expect(page.locator("#toppings-value")).to_have_text('["cheese","olives"]')
    # One change for each checkbox of the group, as a person makes; the
    # input's arrives when its debounce ends, in no set order with the others.
    assert sorted(json.loads(page.locator("#sources").inner_text())) == [
        "alerts:agent",
        "email:agent",
        "toppings:agent",
        "toppings:agent",
        "view:agent",
    ]
    expect(page.locator("#alerts")).to_be_checked()
    expect(page.get_by_role("radio", name="Grid")).to_be_checked()
    expect(page.locator("#email")).to_have_value("ada@example.com")


# What the agent sees of the part of UI SDK the app wraps itself.
TOGGLE = {
    "ref": "c11",
    "component": "toggle",
    "actions": ["setPressed"],
    "label": "Bold",
    "pressed": False,
}


def test_an_agent_changes_a_part_of_ui_sdk_the_app_wraps(
    agent_app: AppHarness, page: Page
):
    """A component the app builds on rx.ui.SDKComponent is seen and changed by the agent as rx.ui's own are."""
    assert agent_app.frontend_url is not None
    page.goto(agent_app.frontend_url)
    expect(page.locator("#ready")).to_have_text("ready")
    result = page.evaluate(
        """window.reflexUIAgent.act({ steps: [
            { ref: "Bold", action: "setPressed", args: [true] },
        ] })"""
    )
    assert result["ok"] is True
    expect(page.locator("#bold-value")).to_have_text("true")
    expect(page.locator("#bold")).to_have_attribute("data-pressed", "")
    assert json.loads(page.locator("#sources").inner_text()) == ["bold:agent"]
    page.locator("#bold").click()
    expect(page.locator("#bold-value")).to_have_text("false")
    assert json.loads(page.locator("#sources").inner_text()) == [
        "bold:agent",
        "bold:mouse",
    ]
