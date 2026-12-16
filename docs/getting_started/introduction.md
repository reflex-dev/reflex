---
title: Introduction to the Reflex Python Framework
meta_description: Try a live Python counter, follow a click from the browser to the server, and copy the complete Reflex app to run locally.
---

# Introduction

Build interactive web apps in Python with Reflex. Define the page with **components**, keep changing values in **state**, and write **event handlers** that respond to clicks and other user actions.

## Build a counter

Try the live app below. Select **Increment** twice, then **Decrement** once. Starting at zero, you should end up at **1**.

```python exec
import reflex as rx


class CounterExampleState(rx.State):
    count: int = 0

    @rx.event
    def increment(self):
        self.count += 1

    @rx.event
    def decrement(self):
        self.count -= 1
```

```python demo box id=counter
rx.hstack(
    rx.button(
        "Decrement",
        color_scheme="ruby",
        on_click=CounterExampleState.decrement,
    ),
    rx.heading(CounterExampleState.count, as_="h2", font_size="2em"),
    rx.button(
        "Increment",
        color_scheme="grass",
        on_click=CounterExampleState.increment,
    ),
    align="center",
    spacing="3",
)
```

## Goals

Follow one click through the app to see where each part of your Python code runs.

1. **The browser sends an event.** Clicking **Increment** triggers the button’s `on_click`.
2. **The server updates state.** The `increment` handler adds one to `self.count` for your session.
3. **The browser shows the new count.** Reflex sends the change back, and the heading updates without a page reload.

## The structure of a Reflex app

Here’s the complete counter. To run it locally, [create a blank project](/docs/getting-started/installation/) named `counter`, then replace the contents of `counter/counter.py` with this code.

```python
import reflex as rx


class State(rx.State):
    count: int = 0

    @rx.event
    def increment(self):
        self.count += 1

    @rx.event
    def decrement(self):
        self.count -= 1


def index() -> rx.Component:
    return rx.hstack(
        rx.button(
            "Decrement",
            color_scheme="ruby",
            on_click=State.decrement,
        ),
        rx.heading(State.count, as_="h2", font_size="2em"),
        rx.button(
            "Increment",
            color_scheme="grass",
            on_click=State.increment,
        ),
        align="center",
        spacing="3",
    )


app = rx.App()
app.add_page(index)
```

From the folder containing `rxconfig.py`, run `uv run reflex run` and open the local URL printed in the terminal.

````md guide-callout tip
### Try a change

Change `self.count += 1` to `self.count += 5` and save the file. Select **Increment** again. The count now goes up by five, while **Decrement** still subtracts one.
````

### Import

`import reflex as rx` gives you a short name for the framework. You’ll see this convention throughout the docs.

### State

State holds the app's mutable data. The counter has one [state variable](/docs/vars/base-vars/), `count`. Each new session starts at `0`.

### Event handlers

The `@rx.event` decorator marks a method as an [event handler](/docs/events/events-overview/). Pass the handler to the button as `on_click=State.increment`. Leave off the parentheses so the handler runs when someone clicks.

### User interface (UI)

The `index` function describes the page. An `rx.hstack` arranges the two buttons and the heading in a row. Reflex compiles this component tree into a frontend that runs in the browser.

During compilation, `State.count` represents a value that will change at runtime. Inside the Python handler, `self.count` is the current integer for that session.

### Add pages

`app = rx.App()` creates the application. `app.add_page(index)` registers the counter at `/`. You can [add more pages](/docs/pages/overview/) as your app grows.

## Next steps

````md guide-cards terminal blocks
[Installation](/docs/getting-started/installation/)

Set up Python and run your first Reflex app locally.

[Basics](/docs/getting-started/basics/)

Build on the counter with components, state, and events.
````

### Choose an application example

Explore [working Python apps](/docs/getting-started/what-you-can-build/), follow the [dashboard tutorial](/docs/getting-started/dashboard-tutorial/), or look under the hood at [how Reflex works](/docs/advanced-onboarding/how-reflex-works/).
