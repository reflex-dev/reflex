"""Tests for the agent docs of rx.ui."""

from pathlib import Path

import pytest
from reflex_components_ui import _agent_docs as agent_docs
from reflex_components_ui._agent_docs import LibraryPage
from reflex_components_ui._reference import (
    ComponentReference,
    EventReference,
    Landing,
    PartReference,
    PropReference,
    StateAttribute,
)
from reflex_components_ui._ui_sdk_primitives import SDK_PRIMITIVES
from reflex_components_ui.constants import UI_SDK_VERSION


def _part(**changes) -> PartReference:
    """Make a part of the made-up component the page tests render.

    Args:
        **changes: The fields that differ from a plain trigger.

    Returns:
        The part.
    """
    fields = {
        "name": "rx.ui.widget.trigger",
        "aliases": (),
        "class_name": "WidgetTrigger",
        "description": "The button that opens the widget.",
        "element": 'UI SDK\'s `WidgetTrigger` `[data-slot="widget-trigger"]`',
        "renders_element": True,
        "sdk_part": "WidgetTrigger",
        "slot": "widget-trigger",
        "state_attributes": (
            StateAttribute(
                name="data-open", values=(), description="Present while it is open."
            ),
            StateAttribute(
                name="data-side", values=("top", "bottom"), description="Its side."
            ),
        ),
        "styled_states": (":hover", "[data-open]"),
        "props": (
            PropReference(
                name="size",
                type='Responsive["1" | "2"]',
                description="Its size. See [Sizes](/docs/library/sizes).",
            ),
        ),
        "html_attributes": True,
        "as_child": True,
        "events": (),
        "dom_events": True,
        "parents": ("rx.ui.widget.root",),
        "landings": (
            Landing(
                attributes=("aria_label", "on_click"),
                elements=("`<button>`",),
                outcome="reaches",
            ),
        ),
    }
    return PartReference(**{**fields, **changes})


WIDGET = ComponentReference(
    name="widget",
    aliases=("gadget",),
    description="A widget.",
    parts=(
        _part(
            name="rx.ui.widget.root",
            class_name="WidgetRoot",
            description="Holds the widget's state.",
            element="no element: UI SDK's `Widget` holds the state of its parts",
            renders_element=False,
            sdk_part="Widget",
            slot=None,
            state_attributes=(),
            styled_states=(),
            props=(),
            html_attributes=False,
            as_child=False,
            events=(
                EventReference(
                    name="on_value_change",
                    payload=("str | list[str]",),
                    description="Fired when the value changes.",
                ),
                EventReference(
                    name="on_open", payload=(), description="Fired when it opens."
                ),
            ),
            dom_events=False,
            parents=(),
            landings=(
                Landing(
                    attributes=("aria_label", "style"), elements=(), outcome="dropped"
                ),
            ),
        ),
        _part(aliases=("rx.ui.widget_trigger",)),
    ),
)

WIDGET_PAGE = """\
# rx.ui.widget

Holds the widget's state.

Same component: `rx.ui.gadget`.

Human docs, with live demos: https://reflex.dev/docs/library/other/widget/ui/

## Example

```python
rx.ui.gadget.root(rx.ui.gadget.trigger("Open"))
```

## Parts

| Call | Renders | Goes inside |
| --- | --- | --- |
| `rx.ui.widget.root` | no element: UI SDK's `Widget` holds the state of its parts |   |
| `rx.ui.widget.trigger` | UI SDK's `WidgetTrigger` `[data-slot="widget-trigger"]` | `rx.ui.widget.root` |

## Events

A handler takes the arguments listed, or fewer: `def set_value(self, value: str)`.

| Event | On | Handler receives | Fires |
| --- | --- | --- | --- |
| `on_value_change` | `rx.ui.widget.root` | `str \\| list[str]` | Fired when the value changes. |
| `on_open` | `rx.ui.widget.root` | nothing | Fired when it opens. |

## API Reference

### rx.ui.widget.root

Holds the widget's state.

- Renders: no element: UI SDK's `Widget` holds the state of its parts.
- Attributes: `aria_label`, `style` → dropped: no element of the page gets them.

| Event | Handler receives | Fires |
| --- | --- | --- |
| `on_value_change` | `str \\| list[str]` | Fired when the value changes. |
| `on_open` | nothing | Fired when it opens. |

### rx.ui.widget.trigger

The button that opens the widget.

- Renders: UI SDK's `WidgetTrigger` `[data-slot="widget-trigger"]`.
- Also created by `rx.ui.widget_trigger`.
- Goes inside: `rx.ui.widget.root`.
- Attributes: `aria_label`, `on_click` → `<button>`.
- Also takes `as_child`, the global HTML attributes (`title`, `tab_index`, `role`, ...), the DOM events (`on_click`, `on_focus`, `on_blur`, ...).

| Prop | Type | Description |
| --- | --- | --- |
| `size` | `Responsive["1" \\| "2"]` | Its size. See [Sizes](https://reflex.dev/docs/library/sizes). |

Styling hooks:

- Selector: `[data-slot="widget-trigger"]`
- `data-open`: Present while it is open.
- `data-side` (`top`, `bottom`): Its side.
- rx.ui's own styles select it by `:hover`, `[data-open]`.
"""


def test_component_page():
    """A component page lists the parts, the events and the reference of each part."""
    page = LibraryPage(
        url="https://reflex.dev/docs/library/other/widget/ui/",
        components=("rx.ui.gadget.root",),
        demos=("rx.ui.box()", 'rx.ui.gadget.root(rx.ui.gadget.trigger("Open"))'),
    )
    assert agent_docs.component_page(WIDGET, page) == WIDGET_PAGE


def test_component_page_without_a_demo_that_uses_it():
    """A page of another component's demos gives no example rather than a wrong one."""
    page = LibraryPage(
        url="https://reflex.dev/docs/library/other/widget/ui/",
        components=("rx.ui.widget.root",),
        demos=("rx.ui.box()",),
    )
    assert agent_docs.component_page(WIDGET, page) == WIDGET_PAGE.replace(
        '## Example\n\n```python\nrx.ui.gadget.root(rx.ui.gadget.trigger("Open"))\n```\n\n',
        "",
    )


def test_component_page_without_a_library_page():
    """A component no library page documents gets a page without an example."""
    component = ComponentReference(
        name="gizmo",
        aliases=(),
        description="A gizmo.",
        parts=(
            _part(
                name="rx.ui.gizmo",
                description="",
                element="`<div>`",
                sdk_part=None,
                slot=None,
                state_attributes=(),
                styled_states=(),
                props=(),
                html_attributes=False,
                as_child=False,
                dom_events=False,
                parents=(),
                landings=(),
            ),
        ),
    )
    assert agent_docs.component_page(component, None) == (
        "# rx.ui.gizmo\n"
        "\n"
        "A gizmo.\n"
        "\n"
        "## Parts\n"
        "\n"
        "| Call | Renders | Goes inside |\n"
        "| --- | --- | --- |\n"
        "| `rx.ui.gizmo` | `<div>` |   |\n"
        "\n"
        "## API Reference\n"
        "\n"
        "### rx.ui.gizmo\n"
        "\n"
        "- Renders: `<div>`.\n"
    )


def test_index():
    """The index lists the conventions, read from the components, then each component."""
    expected = f"""\
# rx.ui

> rx.ui is a set of Reflex components in Python. Each takes the props of the
> Radix-backed `rx` component of the same name, compiles its styles to static
> CSS at build time, and, where it has behaviour (menus, dialogs, selects,
> tabs...), renders the parts of UI SDK {UI_SDK_VERSION} for keyboard, focus
> and ARIA.

This file is the context an agent needs to build with rx.ui. It is generated
from the components of the installed reflex-components-ui. Read the pages of
the components you use: each lists its parts, which element each renders and
where `aria_label`, `id`, `class_name`, `style`, `custom_attrs` and `on_click`
end up, every prop, every event with the arguments its handler receives, and
the attributes to style each state by.

The rx-ui skill adds how to build an interface, style it, name its controls
and test it: `python -m reflex_components_ui.agents install-skill` copies it
into `.claude/skills/rx-ui`.

## Setup

- Install `reflex[ui]` and add `rx.plugins.UIPlugin()` to `plugins` in
  `rxconfig.py`. Without it a compile stops.
- Call components as `rx.ui.<name>(...)`. A component with parts is a
  namespace: `rx.ui.select.root(...)`, `rx.ui.select.item(...)`; calling the
  namespace, `rx.ui.select([...])`, builds the common composition.
- Children are positional, props are keyword arguments in snake_case.
- **Icons are `rx.icon`.** `rx.icon("plus")` (Lucide) is the icon set of
  rx.ui: put it in any rx.ui component, as in
  `rx.ui.button(rx.icon("plus"), "Add")` or
  `rx.ui.icon_button(rx.icon("trash-2"), aria_label="Delete")`. Building with
  rx.ui does not mean avoiding every `rx.*`: `rx.icon`, `rx.cond`,
  `rx.foreach`, `rx.el` and `rx.State` are meant to be used with it. Never
  draw icons as hand-written SVG.

## Responsive values

A value per breakpoint, `rx.breakpoints(initial=..., sm=..., md=...)`,
switches at different widths depending on where it goes:

| Given to | `xs` | `sm` | `md` | `lg` | `xl` |
| --- | --- | --- | --- | --- | --- |
| A prop: `size`, `spacing`, `columns`, `direction`... | 520px | 768px | 1024px | 1280px | 1640px |
| A style: a keyword style or a key of `style` | 30em (480px) | 48em (768px) | 62em (992px) | 80em (1280px) | 96em (1536px) |

So `md` is 1024px in a prop and 62em (992px) in a style. Use the prop
where the component has one, such as `columns` on `rx.ui.grid`, and don't
mix the two in one layout.

## Conventions

- **Events.** An event prop takes a handler of your `rx.State`. The handler
  gets the arguments the page lists under "Handler receives", or fewer. The
  event that reports a new value is named after the `rx` component each one
  mirrors, so the name differs between components:
  - `on_value_change`: `rx.ui.widget`.
- **Details of a change.** Where "Handler receives" ends in `ChangeDetails`,
  the handler may take it as a second argument,
  `def set_plan(self, value: str, details: rx.ui.ChangeDetails)`, or leave it
  out. It is a dict: `reason` says what asked for the change, such as
  `"item-press"`; `source` what it came from, `"agent"` for a step of the agent
  bridge that `rx.plugins.UIPlugin(agent=True)` turns on
  (https://reflex.dev/docs/rx-ui/agents/).
- **Controlled or not.** `default_value`/`default_checked`/`default_open` set
  the starting state; `value`/`checked`/`open` bound to a state var, with the
  matching event to update it, control it.
- **Attributes.** A part that renders no element drops the attributes and
  DOM events it is given, such as `aria_label`, `style` and `on_click`: pass
  them to the part that renders the control, such as the trigger. Each page
  says where each one lands. These render no element:
  `rx.ui.widget.root`.
- **Styling.** Use `size`, `variant`, `color_scheme`, `radius` and
  `high_contrast` first. Then keyword styles or `style={{...}}` with the tokens
  of `rx.ui.tokens`. Select a state with a condition key, such as
  `"[data-open]"` or `":hover"`, on the part that has it.
- **A custom brand.** Set a brand color, fonts and look once, on the theme
  of the app: `rx.ui.Theme(accent_color="#0f62fe", background=(light, dark),
  fonts={{"body": ..., "heading": ..., "code": ...}}, radius="none",
  shadows="none")` in `UIPlugin(theme=...)`. The accent takes any CSS color,
  and every component and `rx.ui.tokens` value follows it
  (https://reflex.dev/docs/rx-ui/theming/#a-design-of-your-own).
- **Colors.** `AccentColor` in a type is one of "tomato", "red", "ruby", "crimson", "pink", "plum", "purple", "violet", "iris", "indigo", "blue", "cyan", "teal", "jade", "green", "grass", "brown", "orange", "sky", "mint", "lime", "yellow", "amber", "gold", "bronze", "gray".
  `rx.ui.tokens.accent` and `rx.ui.tokens.gray` are defined everywhere. A
  scale by name, `rx.ui.tokens.scale("ruby")` or `rx.color("ruby", 9)`, is
  defined only on a page where an rx.ui style uses it: a color given only to a
  chart or another non-rx.ui component stays undefined.
- **Names.** Name every control: a visible label, or `aria_label` on the part
  that renders the control.

## New components

For a component rx.ui doesn't ship, build it from UI SDK's primitives, in
Python, under UI SDK's own names, so UI SDK's docs apply
(https://reflex.dev/docs/rx-ui/primitives/). Never write keyboard, focus,
drag or ARIA logic UI SDK already has. Try these in order: reuse a primitive,
else define one, and keep JavaScript of your own for logic that reads better
there. A complete knob on UI SDK's slider, with its focus ring, drag and
wheel, is in the rx-ui skill's `references/new-components.md`.

- **Reuse a primitive** of UI SDK's own components with parts of your own:
  `knob = rx.ui.primitives.slider.create_parts(root="div", control="div",
  track="div", thumb="div", thumb_input="input")`, then
  `knob.root(knob.control(...), value=..., on_value_change=...)`. The root
  takes the primitive's options; each part the props of its slot. A
  primitive with no root slot (dialog, menu, popover, tooltip...) takes no
  `root=`: its `parts.root(...)` renders no element and takes the options.
  An "action" option, such as a menu's `on_action`, gets the value alone. The
  primitives: PRIMITIVES.
- **Define a primitive** as `definePrimitive` does:
  `rx.ui.define_primitive("star-rating", options={{...}}, state=...,
  api=..., slots={{"root": rx.ui.slot(...), "star": rx.ui.slot(...)}})`.
  Each function is Python run once at compile time with `rx.ui.js`: attributes
  read in camel case, `js.const`, `js.do`, `js.if_`, `js.cond`; UI SDK's
  behaviours are `rx.ui.core.create_change`, `rx.ui.core.create_roving_focus`...
- **JavaScript of your own**: `rx.ui.js.module("js/knob.js")`, relative to
  the Python file, links the module and the scripts of its directory; a
  React component it exports is an `rx.ui.SDKComponent` whose `library` is
  its `.specifier`; its other exports go
  where a value does: `format=knob_js.gain_text`, `api=knob_js.knob_api`.
- **A part's child can be a function of its slot's state**, as in React:
  `knob.track(lambda state: rx.ui.box(rotate=...))`. Parts take styles,
  `slots` by their `data-slot` (`<name>-<slot>`), state binding and
  `rx.ui.ChangeDetails`, as every rx.ui component.

## Components

- [rx.ui.widget](./components/widget.md): Holds the widget's state. `rx.ui.widget.root` and 1 part.
"""
    primitives = ", ".join(f"`{name}`" for name in SDK_PRIMITIVES)
    assert agent_docs.index([WIDGET]) == expected.replace("PRIMITIVES", primitives)


def test_library_pages(tmp_path: Path):
    """Each rx.ui page is read with its URL, its components and its demos.

    Args:
        tmp_path: The library the page is written to.
    """
    (tmp_path / "forms").mkdir()
    (tmp_path / "forms" / "switch-ui.md").write_text(
        "---\n"
        "components:\n"
        "  - rx.ui.switch\n"
        "---\n"
        "```python exec\n"
        "import reflex as rx\n"
        "```\n"
        "\n"
        "```python demo exec\n"
        "def demo():\n"
        "    return rx.ui.switch()\n"
        "```\n"
        "\n"
        "```python demo\n"
        'rx.ui.switch(size="1")\n'
        "```\n",
        encoding="utf-8",
    )
    (tmp_path / "forms" / "switch.md").write_text("# The rx page\n", encoding="utf-8")
    assert agent_docs.library_pages(tmp_path) == [
        LibraryPage(
            url="https://reflex.dev/docs/library/forms/switch/ui/",
            components=("rx.ui.switch",),
            demos=("def demo():\n    return rx.ui.switch()", 'rx.ui.switch(size="1")'),
        )
    ]


def test_write_replaces_the_docs_and_stale_finds_drift(tmp_path: Path):
    """Writing removes the files no longer rendered, and stale finds every drift.

    Args:
        tmp_path: Where the docs are written.
    """
    (tmp_path / "components").mkdir()
    (tmp_path / "components" / "gone.md").write_text("old\n", encoding="utf-8")
    files = {"llms.txt": "index\n", "components/one.md": "one\n"}
    agent_docs.write(files, tmp_path)
    assert {
        path.relative_to(tmp_path).as_posix(): path.read_text(encoding="utf-8")
        for path in tmp_path.rglob("*")
        if path.is_file()
    } == files
    assert agent_docs.stale(files, tmp_path) == []
    (tmp_path / "components" / "one.md").write_text("edited\n", encoding="utf-8")
    (tmp_path / "components" / "extra.md").write_text("extra\n", encoding="utf-8")
    assert agent_docs.stale({**files, "components/two.md": "two\n"}, tmp_path) == [
        "components/extra.md",
        "components/one.md",
        "components/two.md",
    ]


def test_render_needs_the_library(tmp_path: Path):
    """A directory with no rx.ui page is refused rather than rendered as empty."""
    with pytest.raises(FileNotFoundError) as error:
        agent_docs.render(tmp_path)
    assert str(error.value) == (
        f"No rx.ui page (*-ui.md) under {tmp_path}: is it docs/library?"
    )
