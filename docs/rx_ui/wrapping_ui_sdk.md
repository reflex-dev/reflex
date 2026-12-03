---
title: "Wrapping UI SDK"
meta_description: "Wrap a part of UI SDK that rx.ui does not, with rx.ui.SDKComponent: its behaviour from UI SDK, and the styles, slots, change details and agent bridge of rx.ui."
---

# Wrapping UI SDK

The `rx.ui` components with behaviour, such as `rx.ui.select` and
`rx.ui.tabs`, are parts of [UI SDK](https://ui-sdk.dev) that `rx.ui` wraps.
UI SDK has more than `rx.ui` wraps: a toggle, a rating, a color picker.
`rx.ui.SDKComponent` is the base the components of `rx.ui` are built on: you
can use it to wrap any other part of UI SDK.

UI SDK gives the part its behaviour: focus, keys, ARIA, and the state it says
in `data-*` attributes. `rx.ui` gives it what its own components have:

- a style table, `style` and keyword styles, compiled to static CSS,
- `class_name`,
- [`slots`](/docs/rx-ui/styling/#slots), by the `data-slot` UI SDK renders on
  the part,
- the details of a change, with `rx.ui.ChangeDetails`,
- the [agent bridge](/docs/rx-ui/agents/), which sees every part of UI SDK.

## A Toggle

A toggle is a button that stays pressed. UI SDK exports it as `Toggle`, from
the `toggle` entry point of `@ui-sdk/react`:

```python
from typing import ClassVar

from reflex_base.event import passthrough_event_spec
from reflex_components_ui.event import with_details
from reflex_components_ui.style import ComponentStyles

import reflex as rx


class Toggle(rx.ui.SDKComponent):
    """A button that stays pressed."""

    # The entry point of @ui-sdk/react, at the version rx.ui pins, and the export.
    library = rx.ui.SDKComponent.entry("toggle")
    tag = "Toggle"

    pressed: rx.Var[bool]
    default_pressed: rx.Var[bool]
    disabled: rx.Var[bool]

    # UI SDK's callback takes the value and the details of the change.
    on_pressed_change: rx.EventHandler[with_details(passthrough_event_spec(bool))]

    styles: ClassVar[ComponentStyles] = {
        "base": {
            "padding": "6px 10px",
            "border_radius": "6px",
            "background_color": {
                "default": "transparent",
                "[data-pressed]": rx.ui.tokens.accent[4],
            },
            "opacity": {"[data-disabled]": "0.5"},
        },
    }


toggle = Toggle.create
```

`library` names the entry point with `rx.ui.SDKComponent.entry`, so that the
part comes from the version of UI SDK `rx.ui` installs, and `tag` names the
export. A prop is declared as on any component, in snake case: it is rendered
in camel case, `default_pressed` as `defaultPressed`. The styles select the
state UI SDK says on the part, here `data-pressed` and `data-disabled`, as
the conditions of any style do.

```python
class EditorState(rx.State):
    bold: bool = False

    @rx.event
    def set_bold(self, pressed: bool, details: rx.ui.ChangeDetails):
        self.bold = pressed


def toolbar():
    return rx.ui.flex(
        toggle(
            "Bold", pressed=EditorState.bold, on_pressed_change=EditorState.set_bold
        ),
        slots={"toggle": {"font_weight": 600}},
    )
```

A handler may take the value alone, or the details too: `details["reason"]`
is UI SDK's reason for the change, such as `"press"`, and
`details["source"]` says what made it: a person's `"mouse"`, `"keyboard"`,
`"touch"` or `"pen"`, `"programmatic"` code, or an `"agent"`.

The slot of the part is the `data-slot` UI SDK renders, `toggle` here. The
[documentation of each component of UI SDK](https://ui-sdk.dev) lists its
parts, their `data-slot`, the attributes of their state, and the props and
callbacks of each.

## A New Component

`SDKComponent` wraps a part of UI SDK as it is. To build a component UI SDK
doesn't have, such as a knob or a rating of your own, render one of UI SDK's
primitives with parts of your own, or define a primitive in Python from UI
SDK's behaviours: see [Primitives](/docs/rx-ui/primitives/).
