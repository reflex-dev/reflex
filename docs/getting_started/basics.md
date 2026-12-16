---
title: Reflex Basics | Components, State, and Events
meta_description: Build a Python counter with a reset button and a history of recent values. Learn how Reflex components, state, events, and conditional rendering fit together.
---

# Basics

Take the [counter from the introduction](/docs/getting-started/introduction/#build-a-counter) one step further. Add a reset button and show the last three counts. You'll use the same pieces to build a shopping cart, a scorekeeper, or a dashboard.

Try **+1** twice, then **−1**. The count should be **1** and the history should read **1, 2, 1**. Select **Reset** to clear both.

```python demo exec
import reflex as rx


class CounterHistoryState(rx.State):
    count: int = 0
    recent: list[int] = []

    @rx.event
    def change(self, amount: int):
        self.count += amount
        self.recent = [*self.recent, self.count][-3:]

    @rx.event
    def clear_counts(self):
        self.count = 0
        self.recent = []


def counter_history():
    return rx.vstack(
        rx.heading(CounterHistoryState.count, as_="h2", size="8"),
        rx.hstack(
            rx.button("−1", on_click=CounterHistoryState.change(-1)),
            rx.button("+1", on_click=CounterHistoryState.change(1)),
            rx.button(
                "Reset", variant="soft", on_click=CounterHistoryState.clear_counts
            ),
        ),
        rx.text("Last three counts", weight="medium"),
        rx.cond(
            CounterHistoryState.recent.length() > 0,
            rx.hstack(
                rx.foreach(CounterHistoryState.recent, lambda value: rx.badge(value)),
            ),
            rx.text("No changes yet"),
        ),
        align="center",
        spacing="4",
    )
```

To follow along locally, [create a blank app](/docs/getting-started/installation/) named `counter`. The snippets below explain each part. You can also [copy the complete file](#app-and-pages) and experiment as you read.

## Creating and nesting components

A [component](/docs/ui/overview/) describes part of the page. Call `rx.button()` to create a button. Pass buttons to `rx.hstack()` to put them in a row, then use `rx.vstack()` to place the count above the row.

```python
import reflex as rx


def counter_history():
    return rx.vstack(
        rx.heading("0", as_="h2", size="8"),
        rx.hstack(
            rx.button("−1"),
            rx.button("+1"),
            rx.button("Reset", variant="soft"),
        ),
        align="center",
        spacing="4",
    )
```

At this point, the buttons have labels but clicking them does nothing.

## Customizing and styling components

In `rx.button("Reset", variant="soft")`, **"Reset"** is a child. It supplies the text inside the button. The [prop](/docs/components/props/) **variant** controls how the button looks. Pass children as positional arguments and props as keyword arguments.

Try changing `variant="soft"` to `variant="outline"`. You can also pass [CSS properties](/docs/styling/overview/) in snake case, such as `border_radius="12px"`.

## Displaying data that changes over time

The heading needs a number that can change. Define a [state class](/docs/state/overview/) with two typed fields, called [vars](/docs/vars/base-vars/). Each new session starts with a count of zero and an empty list.

```python
class CounterHistoryState(rx.State):
    count: int = 0
    recent: list[int] = []
```

### Referencing state vars in components

Replace the literal `"0"` in the heading with `CounterHistoryState.count`. Reflex updates the heading whenever the count changes.

```python
rx.heading(CounterHistoryState.count, as_="h2", size="8")
```

## Responding to events and updating the screen

Add these [event handlers](/docs/events/events-overview/) inside `CounterHistoryState`. They run in Python on the server, where `self.count` is the current number and `self.recent` is a Python list.

```python
@rx.event
def change(self, amount: int):
    self.count += amount
    self.recent = [*self.recent, self.count][-3:]


@rx.event
def clear_counts(self):
    self.count = 0
    self.recent = []
```

The order matters. Update the count first, then add the new value to the list. The slice `[-3:]` keeps only the latest three entries.

### Event handlers with arguments

Connect the buttons to the handlers with the `on_click` trigger. Use the same handler for both directions by supplying a different amount. For **Reset**, pass the handler directly because it needs no arguments.

```python
rx.hstack(
    rx.button("−1", on_click=CounterHistoryState.change(-1)),
    rx.button("+1", on_click=CounterHistoryState.change(1)),
    rx.button("Reset", variant="soft", on_click=CounterHistoryState.clear_counts),
)
```

When you click **+1**, the browser sends an event with the amount `1`. The server runs `change` and sends back the updated values. The browser displays the new count.

## Compile-time vs. runtime

The same name can refer to two different things depending on where you use it.

| Where | Expression | What you have |
| --- | --- | --- |
| Building the page | `CounterHistoryState.recent` | A reference to the list that the browser will display |
| Handling a click | `self.recent` | The current session’s Python list |

### When can you not use pure Python?

When Reflex builds the page, Python can loop over a fixed list of button labels. It can't loop over a user's future clicks. Use Reflex expressions to describe how the page should respond to those values.

### Examples that work

Inside an event handler, use ordinary Python such as `len(self.recent)`. In a component, use `CounterHistoryState.recent.length()` so the displayed length can change.

### Examples that don't work

An expression like `if CounterHistoryState.recent:` asks Python to decide which UI to build before the user has clicked anything. The same problem applies to `for value in CounterHistoryState.recent`. Use the two components below instead.

## Conditional rendering

Add [rx.cond](/docs/components/conditional-rendering/) below the controls to display an empty state until the first click. Its arguments are the condition, the component to show when true, and the component to show when false.

```python
rx.cond(
    CounterHistoryState.recent.length() > 0,
    rx.text("History available"),
    rx.text("No changes yet"),
)
```

## Rendering lists

Replace `rx.text("History available")` with this row. [rx.foreach](/docs/components/rendering-iterables/) takes a list and a function that describes how to display one item. Here each count becomes a badge.

```python
rx.hstack(
    rx.foreach(CounterHistoryState.recent, lambda value: rx.badge(value)),
)
```

## Var Operations

The comparison `.length() > 0` is a [var operation](/docs/vars/var-operations/). Try another one by placing this expression below the heading. It shows whether the current count is even or odd.

```python
rx.cond(CounterHistoryState.count % 2 == 0, rx.text("Even"), rx.text("Odd"))
```

## App and Pages

Replace **`counter/counter.py`** with the complete example below. The final two lines create the app and register `counter_history` as the [page](/docs/pages/overview/) at `/`.

```python
import reflex as rx


class CounterHistoryState(rx.State):
    count: int = 0
    recent: list[int] = []

    @rx.event
    def change(self, amount: int):
        self.count += amount
        self.recent = [*self.recent, self.count][-3:]

    @rx.event
    def clear_counts(self):
        self.count = 0
        self.recent = []


def counter_history():
    return rx.vstack(
        rx.heading(CounterHistoryState.count, as_="h2", size="8"),
        rx.hstack(
            rx.button("−1", on_click=CounterHistoryState.change(-1)),
            rx.button("+1", on_click=CounterHistoryState.change(1)),
            rx.button(
                "Reset", variant="soft", on_click=CounterHistoryState.clear_counts
            ),
        ),
        rx.text("Last three counts", weight="medium"),
        rx.cond(
            CounterHistoryState.recent.length() > 0,
            rx.hstack(
                rx.foreach(CounterHistoryState.recent, lambda value: rx.badge(value)),
            ),
            rx.text("No changes yet"),
        ),
        align="center",
        spacing="4",
    )


app = rx.App()
app.add_page(counter_history, route="/")
```

From the directory containing `rxconfig.py`, run the following command if the app isn't already running. Open the local URL printed in your terminal.

```bash
uv run reflex run
```

````md guide-callout success
### Check your app

Select **Reset**, then click **+1** four times. The heading should show **4** and the badges should show **2, 3, 4**. Select **Reset** again. You should see **0** and **No changes yet**.
````

The history lives in the current session. The example doesn't write to a [database](/docs/database/overview/), so a new session starts empty.

## Next Steps

````md guide-cards panels-top-left messages-square
[Build a dashboard](/docs/getting-started/dashboard-tutorial/)

Apply the same event and state patterns to forms and tables.

[Build a chat app](/docs/getting-started/chatapp-tutorial/)

Render a list of messages and update it as responses arrive.
````

Explore [how Reflex works](/docs/advanced-onboarding/how-reflex-works/) or browse [built-in components](/docs/library/), [HTML elements](/docs/library/html/), and [React wrappers](/docs/wrapping-react/library-and-tags/).
