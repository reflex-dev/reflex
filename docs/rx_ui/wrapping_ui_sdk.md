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

The style table of a component you wrap is your design: it applies under every
[look](/docs/rx-ui/theming/#looks) of the app, `"ui-sdk"` and `"none"` too.

## A New Component

`SDKComponent` wraps a part of UI SDK as it is. To build a component UI SDK
doesn't have, such as a knob or a rating of your own, the first place to look
is Python: render one of UI SDK's primitives with parts of your own, or define
a primitive from UI SDK's behaviours, as
[Primitives](/docs/rx-ui/primitives/) shows.

## A Component of Your Own in JavaScript

When the component is clearer written in JavaScript, wrap it the same way. A
**primitive** describes a component's behaviour with `definePrimitive` from
`@ui-sdk/core`: its state, what changes it, and the attributes and events of
each part. [UI SDK's guide](https://ui-sdk.dev) covers it in full. Here is a
mute button, a button that reports whether it is muted, beside the Python file
that wraps it:

```text
my_app/
├── components.py
└── js/
    ├── mute.js
    └── mute_button.jsx
```

```javascript
// js/mute.js: the behaviour.
import { createChange, definePrimitive } from "@ui-sdk/core";

export const muteButton = definePrimitive({
  name: "mute-button",
  options: { muted: "boolean", defaultMuted: "boolean", onMutedChange: "callback" },
  controlled: ["muted"],
  state: (options) => ({ muted: options.muted ?? options.defaultMuted ?? false }),
  sync: (options) => (options.muted === undefined ? {} : { muted: options.muted }),
  api: (context) => {
    const change = createChange(context);
    return {
      toggle: (event) =>
        change("muted", !context.store.get().muted, { reason: "press", event }),
    };
  },
  slots: (slot) => ({
    root: slot({
      attrs: (state) => ({
        type: "button",
        "aria-pressed": String(state.muted),
        "data-muted": state.muted ? "" : undefined,
      }),
      press: ({ api }, event) => api.toggle(event),
    }),
  }),
});
```

```javascript
// js/mute_button.jsx: the React component that renders it.
import { usePart, usePrimitive } from "@ui-sdk/react/primitive";
import { muteButton } from "./mute.js";

export function MuteButton({ muted, defaultMuted, onMutedChange, ...props }) {
  const handle = usePrimitive(muteButton, { muted, defaultMuted, onMutedChange });
  return usePart(handle, "root", {}, props, "button");
}
```

`usePrimitive` creates the primitive's instance from its options, and
`usePart` renders its `root` slot as a `button`, with the slot's attributes and
events joined to the props it is given: the `className` of the styles of
`rx.ui`, its `id`, its children. `createChange` calls `onMutedChange` with the
new value and the details of the change, and waits for the value to come back
through `muted` when it is given.

In Python, `rx.ui.js.module` names the module, relative to the Python file,
and its `specifier` is the wrapper's `library`:

```python
# components.py
from typing import ClassVar

from reflex_base.event import passthrough_event_spec
from reflex_components_ui.event import with_details
from reflex_components_ui.style import ComponentStyles

import reflex as rx


class MuteButton(rx.ui.SDKComponent):
    """A button that says whether the sound is muted."""

    library = rx.ui.js.module("js/mute_button.jsx").specifier
    tag = "MuteButton"

    muted: rx.Var[bool]
    default_muted: rx.Var[bool]
    on_muted_change: rx.EventHandler[with_details(passthrough_event_spec(bool))]

    styles: ClassVar[ComponentStyles] = {
        "base": {
            "padding": "6px 10px",
            "color": {
                "default": rx.ui.tokens.gray[12],
                "[data-muted]": rx.ui.tokens.accent[11],
            },
        },
    }


mute_button = MuteButton.create
```

`rx.ui.js.module` links the module into the app, with every script, style and JSON file
in its directory and the directories under it (`.js`, `.jsx`, `.mjs`, `.cjs`,
`.ts`, `.tsx`, `.mts`, `.css`, `.json`; not `node_modules` or hidden
directories), at the same places relative to each other: the module's relative imports, such as `./mute.js`, resolve. Keep what
it imports in that directory. A wrapper of `rx.ui.SDKComponent` installs
`@ui-sdk/core` and `@ui-sdk/react` at the version `rx.ui` pins, which the
module imports from.

The wrapper is used, styled and bound to state as any part of UI SDK: its slot
is the primitive's name, `mute-button`, and a handler of `on_muted_change`
takes the details of the change. The [agent bridge](/docs/rx-ui/agents/) acts on
the methods the primitive lists in its own `agent: { actions: [...] }`.

The same `rx.ui.js.module` names the functions of a module, such as the `api`
of a primitive defined in Python (see
[Functions in JavaScript](/docs/rx-ui/primitives/#functions-in-javascript)):
one way to bring JavaScript of your own into the app, whether it exports a
component or functions.
