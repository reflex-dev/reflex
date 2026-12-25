```python exec
import reflex as rx
```

# Introduction

Reflex lets you build and deploy full-stack web apps, including the frontend, backend, and database, in **pure Python**. No JavaScript, no separate API, no context switching.

```md guide-meta
About 5 minutes
```

## Goals

```md section
### Pure Python

Write your entire app in Python. No need to learn another language.

### Easy to Learn

Ship your first app in minutes. No web development experience required.

### Full Flexibility

Build anything from small data apps to large multi-page websites. This entire site was built with Reflex.

### Batteries Included

One tool covers it all: UI, server-side logic, and deployment.
```

## Build a counter

We'll build a counter app that lets the user count up or down. In about 20 lines of Python you'll touch the three core pieces of every Reflex app: **state**, **event handlers**, and **components**.

```python exec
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
        variant="outline",
        size="3",
        on_click=CounterExampleState.decrement,
    ),
    rx.heading(CounterExampleState.count, as_="h2", size="8", weight="regular"),
    rx.button(
        "Increment",
        size="3",
        on_click=CounterExampleState.increment,
    ),
    spacing="5",
    align="center",
    justify="center",
    wrap="wrap",
)
```

```python test
def test_counter_counts_up_and_down(demo):
    count = demo.get_by_role("heading")
    expect(count).to_have_text("0")
    demo.get_by_role("button", name="Increment").click()
    demo.get_by_role("button", name="Increment").click()
    expect(count).to_have_text("2")
    demo.get_by_role("button", name="Decrement").click()
    expect(count).to_have_text("1")
```

````md guide-code counter.py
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


def index():
    return rx.hstack(
        rx.button(
            "Decrement",
            variant="outline",
            size="3",
            on_click=State.decrement,
        ),
        rx.heading(State.count, as_="h2", size="8", weight="regular"),
        rx.button(
            "Increment",
            size="3",
            on_click=State.increment,
        ),
        spacing="5",
        align="center",
        justify="center",
        wrap="wrap",
    )


app = rx.App()
app.add_page(index)
```
````

## The Structure of a Reflex App

### Import

```python
import reflex as rx
```

Import Reflex as `rx`. All Reflex objects are accessed as `rx.*`.

### State

```python
class State(rx.State):
    count: int = 0
```

State holds the app's mutable data. Variables declared here are called [vars](/docs/vars/base-vars/). Our counter has one: `count`, starting at `0`.

### Event Handlers

```python
@rx.event
def increment(self):
    self.count += 1
```

Event handlers are the only way to modify state. They're triggered by user actions such as clicks and typing. Our counter has two: `increment` and `decrement`.

### User Interface (UI)

The UI is built from [components](/docs/library/) that can be nested and styled with CSS or [Tailwind](/docs/styling/tailwind/). You can also [wrap any React component](/docs/wrapping-react/overview/). Components reference state vars and re-render when state changes.

```md guide-timeline
1. The user clicks "Increment".
2. `on_click` fires.
3. `State.increment` runs on the server.
4. `State.count` is updated.
5. The UI re-renders with the new value.
```

### Add pages

```python
app = rx.App()
app.add_page(index)
```

Create the app and register the page at the base route.

## Next Steps

You've built a fully interactive web app in pure Python.

```md guide-links
[Installation](/docs/getting-started/installation/)

Set up Reflex and create a project on your computer.

[What You Can Build](/docs/getting-started/what-you-can-build/)

Explore dashboards, linked charts, AI chat, and model interfaces.

[Dashboard Tutorial](/docs/getting-started/dashboard-tutorial/)

Build a real data app.

[How Reflex Works](/docs/advanced-onboarding/how-reflex-works/)

See what happens under the hood.
```
