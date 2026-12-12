---
title: "rx.ui Agents"
meta_description: "Let an agent in the browser read and drive the rx.ui components of a page through UI SDK's agent bridge, and tell its changes apart in your event handlers."
---

# Agents

The `rx.ui` components built on [UI SDK](https://ui-sdk.dev) can be read and
driven by an agent running in the page: a browser assistant, a test, or a
model given the page's tools over WebMCP. UI SDK's agent bridge lists those
components with their labels, values and the actions they take, and runs an
agent's steps through the same code a person's clicks and keys go through, so
your event handlers and the state they update see the change as they would
any other.

## Turn the Bridge On

The bridge is opt-in. Give `UIPlugin` `agent=True`:

```python
# rxconfig.py
import reflex as rx

config = rx.Config(
    app_name="shop",
    plugins=[rx.plugins.UIPlugin(agent=True)],
)
```

The app then creates the bridge when it loads, before the page hydrates, so
it knows every component the page renders. An app without `agent` loads none
of it.

The bridge is on `window.reflexUIAgent`:

```javascript
const agent = window.reflexUIAgent;

agent.snapshot();
// [{ ref: "c1", component: "select", label: "Plan", value: "free",
//    open: false, actions: ["setOpen", "setValue", "clear", "setQuery"] }, ...]

await agent.act({ steps: [
  { ref: "Plan", action: "setValue", args: ["pro"] },
  { ref: "Volume", action: "setValue", args: [[60]] },
] });
// { ok: true, values: { "c1 Plan": "pro", "c2 Volume": [60] }, ... }
```

A step names a component by its `ref` from the snapshot, or by its label: the
text of its label, its `aria_label`, or its trigger. `act` runs the steps in
order and stops at the first that fails.

## Options

`rx.ui.Agent` takes the options of the bridge:

```python
rx.plugins.UIPlugin(
    agent=rx.ui.Agent(
        webmcp=True,
        allow='(step) => !step.confirm?.startsWith("Delete")',
        timeout=10_000,
    ),
)
```

- `webmcp` registers the bridge's `act`, `query` and `snapshot` tools with the
  browser's WebMCP (`document.modelContext`), where the browser has it.
- `allow` is a javascript function, `(step, { signal }) => boolean | Promise<boolean>`,
  that decides whether a step may run. It runs in the browser before the page
  renders, so it is plain javascript that uses no state. Without it, a step
  on an element that asks for a person (below) fails, and WebMCP's steps are
  all refused.
- `timeout` is how long, in milliseconds, a step may wait for the page.

## Mark What Needs a Person

Data attributes on a part the page renders tell the bridge what an agent may
do with it:

```python
rx.ui.select.root(
    rx.ui.select.trigger(
        aria_label="Region",
        data_agent_confirm="Move the account's data to another region",
    ),
    rx.ui.select.content(...),
    value=State.region,
    on_change=State.set_region,
)
```

- `data_agent_confirm="..."`: a step on it needs a person. `allow` is given
  the sentence as `step.confirm`; without `allow` the step fails.
- `data_agent_hidden=True`: the bridge leaves it, and what is in it, out of
  its snapshot.
- `data_agent_secret=True`: its value reads `"[redacted]"`. Password fields are
  redacted without it.

Put them on an element the page renders: the root of a select, a menu or a
dialog renders none, so mark its trigger or its content.

## Tell an Agent's Changes Apart

A handler of a change of these components can take a second argument, the
details of the change. `source` says what it came from: `"agent"` for a step
of the bridge, or `"keyboard"`, `"mouse"`, `"touch"`, `"pen"`, `"virtual"` or
`"programmatic"`. `reason` says what asked for it, such as `"item-press"` or
`"escape-key"`.

```python
class State(rx.State):
    plan: str = "free"

    @rx.event
    def set_plan(self, value: str, details: rx.ui.ChangeDetails):
        self.plan = value
        if details["source"] == "agent":
            ...
```

A handler that takes the value alone works as before, and so does one
whose parameter after the value is its own, with a default, such as
`def set_name(self, value: str, strip: bool = True)`: it keeps its default.
The details go to a parameter after the value that has no default, or that
is annotated `rx.ui.ChangeDetails`. This applies to
`on_change` of a select, a slider and tabs, `on_value_change` of an accordion,
`on_change` of a menu's checkbox item, `on_open_change` of the popups, and the
handlers of the native controls below.

## Components Bound to State

A component bound to state is told of its new value a round trip after it
reports a change. Until the state sends the value back, the component shows
the one it reported, so that a second key pressed, or a second step of an
agent, starts from the first. If the state sends nothing back, because the
handler kept the value it had, the component shows the state's value again
five seconds after the last report or the last value the state sent. A round
trip slower than that shows the state's value until the answer arrives.

## What the Bridge Sees

The bridge sees the components UI SDK gives their behaviour: select, slider,
tabs, accordion, the menus, dialog, alert dialog, drawer, popover, hover card
and tooltip. It also sees the native controls of `rx.ui`, which work before
the page's javascript loads: a text field and a text area (`setValue`,
`clear`), a checkbox and a switch (`setChecked`), a checkbox group and checkbox
cards (`setValue` with a list), and a radio group, radio cards and a segmented
control (`setValue`). The choices of a group are its `items`. The bridge
changes these as a person does, clicking or typing, so their `on_change` (or
`on_value_change`) handler runs as for a person's change and is told
`"agent"` as the source. A step on a group of checkboxes changes them one at a
time, and its handler is called once for each.

```python
class State(rx.State):
    view: str = "list"

    @rx.event
    def set_view(self, value: str, details: rx.ui.ChangeDetails):
        self.view = value
```

Their handlers take the details as the handlers above do. For a person's
change, `source` is `"keyboard"` for a key, and otherwise the pointer of the
click: `"mouse"`, `"touch"` or `"pen"`.

What the bridge needs of these controls is loaded only with the bridge: an
app without `agent` renders them as plain inputs, as before.

