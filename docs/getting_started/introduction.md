```python exec
import reflex as rx
from reflex_components_code.shiki_code_block import code_block as shiki_code_block
from reflex_site_shared.components.blocks.code import DOCS_CODE_THEME
```

# Introduction

**~5 min** · **Reflex** lets you build and deploy full-stack web apps — frontend, backend, and database — in **pure Python**. No JavaScript, no separate API, no context switching.

## Goals

```md section
### Pure Python

Write your entire app — frontend, backend, database — in Python. No need to learn another language.

### Easy to Learn

Ship your first app in minutes. No web development experience required.

### Full Flexibility

Build anything from small data apps to large multi-page websites. **This entire site was built and deployed with Reflex.**

### Batteries Included

One tool covers it all: UI, server-side logic, and deployment.
```

## Build a counter

We'll build a counter app that lets the user count up or down. In ~20 lines of Python you'll touch the three core pieces of every Reflex app: **state**, **event handlers**, and **components**.

```python exec
class CounterExampleState(rx.State):
    count: int = 0

    @rx.event
    def increment(self):
        self.count += 1

    @rx.event
    def decrement(self):
        self.count -= 1


class IntroTabsState(rx.State):
    """The app state."""

    value: str = "tab1"
    tab_selected: str = ""

    @rx.event
    def change_value(self, val: str):
        self.tab_selected = f"{val} clicked!"
        self.value = val


def counter_code_section(code: str, tab: str) -> rx.Component:
    active = IntroTabsState.value == tab
    return rx.box(
        shiki_code_block(
            code,
            language="python",
            class_name="code-block counter-code-block",
            theme=DOCS_CODE_THEME,
            can_copy=False,
        ),
        background=rx.cond(active, "var(--c-slate-4)", "transparent"),
        border_left=rx.cond(
            active,
            "3px solid var(--border-strong)",
            "3px solid transparent",
        ),
        padding="0.875rem 1.5rem",
        class_name="w-full transition-colors",
    )


def counter_code_gap() -> rx.Component:
    return rx.box(height="0.875rem", flex_shrink="0")


def tabs():
    return rx.tabs.root(
        rx.tabs.list(
            rx.tabs.trigger("Frontend", value="tab1", class_name="pill-tab"),
            rx.tabs.trigger("Backend", value="tab2", class_name="pill-tab"),
            rx.tabs.trigger("Page", value="tab3", class_name="pill-tab"),
            class_name="pill-tab-list",
        ),
        rx.tabs.content(
            rx.el.p(
                "The frontend is built declaratively with Reflex components, which compile to JS and run in the browser. Use ",
                rx.code("rx.cond"),
                " and ",
                rx.code("rx.foreach"),
                " instead of ",
                rx.code("if"),
                " and ",
                rx.code("for"),
                " for dynamic UIs. Any non-UI logic belongs in ",
                rx.code("State"),
                ".",
            ),
            value="tab1",
            class_name="pt-4",
        ),
        rx.tabs.content(
            rx.el.p(
                "Write your backend in the ",
                rx.code("State"),
                " class. Here you can define functions and variables that can be referenced in the frontend. This code runs directly on the server and is not compiled, so there are no special caveats. Here you can use any Python external library and call any method/function.",
            ),
            value="tab2",
            class_name="pt-4",
        ),
        rx.tabs.content(
            rx.el.p(
                "Each page is a Python function returning a Reflex component. Add as many as you want and link between them — see ",
                rx.link("Routing", href="/pages/overview"),
                " for details.",
            ),
            value="tab3",
            class_name="pt-4",
        ),
        class_name="text-foreground font-normal [&_p]:my-4 [&_.rt-Code]:!text-muted-foreground [&_.rt-Code]:!bg-accent [&_.rt-Code]:!shadow-none",
        default_value="tab1",
        value=IntroTabsState.value,
        on_change=lambda x: IntroTabsState.change_value(x),
    )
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
    spacing="4",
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

Here is the full code for this example:

```python eval
tabs()
```

```python test
def test_tabs_switch_content(demo):
    expect(demo.get_by_text("The frontend is built declaratively")).to_be_visible()
    demo.get_by_role("tab", name="Backend").click()
    expect(demo.get_by_role("tab", name="Backend")).to_have_attribute(
        "aria-selected", "true"
    )
    expect(demo.get_by_text("Write your backend in the")).to_be_visible()
    expect(demo.get_by_text("The frontend is built declaratively")).to_be_hidden()
```

```python eval
rx.box(
    counter_code_section("""import reflex as rx """, ""),
    counter_code_gap(),
    counter_code_section(
        """class State(rx.State):
    count: int = 0

    @rx.event
    def increment(self):
        self.count += 1

    @rx.event
    def decrement(self):
        self.count -= 1""",
        "tab2",
    ),
    counter_code_gap(),
    counter_code_section(
        """def index():
    return rx.hstack(
        rx.button(
            "Decrement",
            color_scheme="ruby",
            on_click=State.decrement,
        ),
        rx.heading(State.count, font_size="2em"),
        rx.button(
            "Increment",
            color_scheme="grass",
            on_click=State.increment,
        ),
        spacing="4",
    )""",
        "tab1",
    ),
    counter_code_gap(),
    counter_code_section(
        """app = rx.App()
app.add_page(index)""",
        "tab3",
    ),
    class_name=(
        "w-full flex flex-col overflow-hidden rounded-xl border "
        "border-border-subtle bg-muted py-1"
    ),
)
```

```python test
def test_code_sections_follow_selected_tab(page, demo):
    sections = demo.locator(".transition-colors")
    expect(sections).to_have_count(4)
    expect(sections.nth(3)).to_have_text("app = rx.App()\napp.add_page(index)")
    state_section = sections.nth(1)
    expect(state_section).to_have_css("border-left-color", "rgba(0, 0, 0, 0)")
    page.get_by_role("tab", name="Backend").click()
    expect(state_section).not_to_have_css("border-left-color", "rgba(0, 0, 0, 0)")
```

## The Structure of a Reflex App

Let's break this example down.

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

State holds the app's mutable data. Variables declared here are called **[vars](/docs/vars/base-vars/)**. Our counter has one: `count`, starting at `0`.

### Event Handlers

```python
@rx.event
def increment(self):
    self.count += 1


@rx.event
def decrement(self):
    self.count -= 1
```

**Event handlers** are the only way to modify state. They're triggered by user actions (clicks, typing, etc.) — those actions are called **events**. Our counter has two handlers: `increment` and `decrement`.

### User Interface (UI)

```python
def index():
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
        spacing="4",
    )
```

The UI is built from components (`rx.hstack`, `rx.button`, `rx.heading`) that can be nested and styled with CSS or [Tailwind](/docs/styling/tailwind/). Reflex ships with [50+ built-in components](/docs/library/), and you can [wrap any React component](/docs/wrapping-react/overview/).

Components reference state vars (`rx.heading(State.count, …)`) and reactively re-render when state changes. Event triggers (`on_click=State.decrement`) wire UI to handlers.

The sequence goes like this:

1. User clicks "Increment".
2. `on_click` fires.
3. `State.increment` runs on the server.
4. `State.count` is updated.
5. UI re-renders with the new value.

### Add pages

```python
app = rx.App()
app.add_page(index)
```

Create the app and register the page at the base route.

## Next Steps

🎉 You've built a fully interactive web app in pure Python.

```md alert info
# Keep learning

- [Dashboard tutorial](/docs/getting-started/dashboard-tutorial/) — build a real data app.
- [Chatapp tutorial](/docs/getting-started/chatapp-tutorial/) — wire up streaming AI responses.
- [How Reflex works](/docs/advanced-onboarding/how-reflex-works/) — what happens under the hood.
```

```md alert info
# Ship faster with AI

- [Reflex Build](https://build.reflex.dev/) — generate a full app from a prompt.
- [Reflex Cloud](/docs/hosting/deploy-quick-start/) — one-command deploy.
```

### Choose an application example

Explore [what you can build with Reflex](/docs/getting-started/what-you-can-build/) for working dashboard, linked-chart, AI chat, and model-interface examples.

Press `Cmd+K` / `Ctrl+K` to search the docs.
