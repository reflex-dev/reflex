"""An agent drives the rx.ui components of a page through UI SDK's bridge."""

from __future__ import annotations

from collections.abc import Generator

import pytest
from playwright.sync_api import Page, expect

from reflex.testing import AppHarness


def AgentApp():
    """An app whose page an agent fills in: its components are bound to state."""
    import reflex as rx

    class AgentState(rx.State):
        plan: rx.Field[str] = rx.field("free")
        volume: rx.Field[list[float]] = rx.field(default_factory=lambda: [30.0])
        section: rx.Field[str] = rx.field("account")
        region: rx.Field[str] = rx.field("eu")
        alerts: rx.Field[bool] = rx.field(False)
        view: rx.Field[str] = rx.field("list")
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
            rx.el.span(AgentState.alerts.to_string(), id="alerts-value"),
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
        rx.plugins.UIPlugin(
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
        "['checkbox', 'segmented-control'].includes(entry.component))"
    )
    assert native == NATIVE
    result = page.evaluate(
        """window.reflexUIAgent.act({ steps: [
            { ref: "Alerts", action: "setChecked", args: [true] },
            { ref: "View", action: "setValue", args: ["grid"] },
        ] })"""
    )
    assert result["ok"] is True
    expect(page.locator("#alerts-value")).to_have_text("true")
    expect(page.locator("#view")).to_have_text("grid")
    expect(page.locator("#sources")).to_have_text('["alerts:agent","view:agent"]')
    expect(page.locator("#alerts")).to_be_checked()
    expect(page.get_by_role("radio", name="Grid")).to_be_checked()
