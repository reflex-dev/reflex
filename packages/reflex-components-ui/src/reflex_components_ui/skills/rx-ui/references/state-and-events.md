# State and events

## The shape

State lives in a subclass of `rx.State`. An event prop takes one of its
handlers, and a prop bound to a var follows it:

```python
class Settings(rx.State):
    notifications: bool = True
    plan: str = "pro"

    @rx.event
    def set_notifications(self, value: bool):
        self.notifications = value

    @rx.event
    def set_plan(self, value: str):
        self.plan = value


def settings():
    return rx.ui.vstack(
        rx.ui.text(
            rx.ui.switch(
                checked=Settings.notifications,
                on_change=Settings.set_notifications,
            ),
            " Notifications",
            as_="label",
        ),
        rx.ui.select(
            ["free", "pro", "team"],
            value=Settings.plan,
            on_change=Settings.set_plan,
        ),
    )
```

## Default or controlled

| You need                              | Pass                                                  |
| ------------------------------------- | ----------------------------------------------------- |
| A starting value the app never reads  | `default_value`, `default_checked` or `default_open`  |
| The value in state                    | `value`, `checked` or `open` bound to a var, and the change event that sets it |
| The value only when a form submits    | `name` on each control, `on_submit` on `rx.ui.form`   |

A controlled prop without its change event never changes: the component
shows the var, and nothing writes it.

## Event names and payloads

Each component's page has an Events table: the event, the part it goes on,
and what the handler receives. A handler takes those arguments in order, or
fewer. The names follow the `rx` component each mirrors, so they differ
between components. The common ones:

| Component                                   | Event             | Handler receives                  |
| ------------------------------------------- | ----------------- | --------------------------------- |
| `rx.ui.switch`, `rx.ui.checkbox`            | `on_change`       | `bool`, `ChangeDetails`           |
| `rx.ui.input`, `rx.ui.text_area`            | `on_change`       | `str`, on every keystroke          |
| `rx.ui.input`, `rx.ui.text_area`            | `on_blur`         | `str`, when focus leaves          |
| `rx.ui.input`, `rx.ui.text_area`            | `on_key_down`     | `str` (the key), `KeyInputInfo`   |
| `rx.ui.select`, `rx.ui.select.root`         | `on_change`       | `str`, `ChangeDetails`            |
| `rx.ui.radio_group`, `.root`                | `on_change`       | `str`, `ChangeDetails`            |
| `rx.ui.segmented_control.root`              | `on_change`       | `str`, `ChangeDetails`            |
| `rx.ui.tabs`, `rx.ui.tabs.root`             | `on_change`       | `str`, `ChangeDetails`            |
| `rx.ui.slider`                              | `on_change`, `on_value_commit` | `list[float]`, `ChangeDetails` |
| `rx.ui.checkbox_group.root`                 | `on_value_change` | `list[str]`                       |
| `rx.ui.checkbox_cards.root`                 | `on_value_change` | `list[str]`                       |
| `rx.ui.radio_cards.root`                    | `on_value_change` | `str`, `ChangeDetails`            |
| `rx.ui.accordion.root`                      | `on_value_change` | `str \| list[str]`, `ChangeDetails` |
| `rx.ui.dialog`, `.popover`, `.dropdown_menu`, `.select`, `.tooltip`, `.hover_card` roots | `on_open_change` | `bool`, `ChangeDetails` |
| `rx.ui.dropdown_menu.item`, `rx.ui.context_menu.item` | `on_select` | nothing                       |
| `rx.ui.form`                                | `on_submit`       | `dict[str, Any]`: each named control's value |
| `rx.ui.button` and every element            | `on_click`        | nothing                           |

The page is the source of truth for the installed version: read it when the
component isn't here.

## The details of a change

Where a page's "Handler receives" ends in `ChangeDetails` (most controls:
the switch, checkbox, radio group, segmented control, select, slider, tabs,
accordion, radio cards, and the popups' `on_open_change`), the handler may take the details of the change as a second argument, or leave
them out:

```python
class Billing(rx.State):
    plan: str = "free"
    changed_by_agent: bool = False

    @rx.event
    def set_plan(self, value: str, details: rx.ui.ChangeDetails):
        self.plan = value
        self.changed_by_agent = details["source"] == "agent"


rx.ui.select(
    ["free", "pro", "team"],
    value=Billing.plan,
    on_change=Billing.set_plan,
    aria_label="Plan",
)
```

`details["reason"]` says what asked for the change, such as `"item-press"` or
`"escape-key"`. `details["source"]` says what it came from: `"keyboard"`,
`"mouse"`, `"touch"`, `"pen"`, `"virtual"`, `"programmatic"`, or `"agent"`.

## Agents in the page

`rx.plugins.UIPlugin(agent=True)` in `rxconfig.py` turns on UI SDK's agent
bridge: an agent running in the browser can then read the UI SDK components
of the page and act on them through `window.reflexUIAgent`, or over WebMCP
with `rx.ui.Agent(webmcp=True)`. Its steps go through the same handlers as a
person's, with `details["source"] == "agent"`. Mark a part that needs a person
with `data_agent_confirm="..."`, hide one with `data_agent_hidden=True`, and
redact a value with `data_agent_secret=True`, on a part that renders an
element. The Agents page of the rx.ui docs (`/docs/rx-ui/agents/`) has the
rest. Only build it in when the person asks for it.

## Handlers

- Decorate handlers with `@rx.event` and type their arguments as the table
  says. A wrong type is a compile error, which is what you want.
- A handler that only needs the event, not its value, can take no
  arguments: `on_change=State.mark_dirty`.
- Pass arguments of your own by calling the handler:
  `on_click=State.remove(item["id"])`. Inside `rx.foreach` that is how a row
  says which row it is.
- Several handlers: `on_click=[State.save, State.close]`.
- `on_change` on a text input fires on every keystroke. For a search box,
  debounce it (`rx.ui.input(..., debounce_timeout=300)`) or use `on_blur`.

## Forms

```python
class Signup(rx.State):
    submitted: dict = {}

    @rx.event
    def submit(self, form_data: dict):
        self.submitted = form_data


rx.ui.form(
    rx.ui.vstack(
        rx.ui.input(name="email", type="email", placeholder="Email", required=True),
        rx.ui.checkbox("Send me updates", name="updates"),
        rx.ui.button("Sign up", type="submit"),
    ),
    on_submit=Signup.submit,
    reset_on_submit=True,
)
```

Every control with a `name` submits under it. Controls in a form don't need
`value` and `on_change` unless something else on the page reads them while
the person types.
