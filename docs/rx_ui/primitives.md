---
title: "Primitives"
meta_description: "Build new components in Python from UI SDK's primitives: define a primitive with rx.ui.define_primitive, or render one of UI SDK's own, such as its slider, with parts of your own."
---

# Primitives

The components of `rx.ui` with behaviour, such as `rx.ui.slider` and
`rx.ui.tabs`, are made of [UI SDK](https://ui-sdk.dev)'s primitives. Those
primitives are yours to build with too, in Python, with the same names and
the same control UI SDK gives in JavaScript. What UI SDK's docs say about a
primitive works here.

## UI SDK's Terms

- A **primitive** is what a component is made of: its options, its
  **state**, the api that changes the state, and its slots. `definePrimitive`
  of `@ui-sdk/core` defines one.
- A **slot** is an element the primitive gives a behaviour: its role, its
  attributes, the events it handles. The `star` slot of a rating is each star.
- A **part** is the component that renders a slot. `createParts` maps each
  slot to the element its part renders: `Root` creates the primitive's
  instance and shares it with the parts inside.
- A **behaviour** is what UI SDK has already written for a primitive to use:
  `createChange` for a value that can be controlled, `createRovingFocus` for
  arrow keys across items, `createSelection`, `createMove`, and the others of
  [UI SDK's reference](https://ui-sdk.dev).

In `rx.ui`:

| UI SDK                               | rx.ui                                           |
| ------------------------------------ | ----------------------------------------------- |
| `definePrimitive({...})`             | `rx.ui.define_primitive(name, ...)`             |
| `slot({...})`                        | `rx.ui.slot(...)`                               |
| `createParts(primitive, {...})`      | `primitive.create_parts(root="div", ...)`       |
| `import { slider } from "@ui-sdk/core/slider"` | `rx.ui.primitives.slider`             |
| `import { createChange } from "@ui-sdk/core"`  | `rx.ui.core.create_change`            |

Names are in snake case and written in camel case: `default_value` is
`defaultValue`, `thumb_input` is the `thumb-input` slot.

## A Component from UI SDK's Own Primitive

Each of UI SDK's components is a primitive you can render with parts of your
own. `rx.ui.primitives` holds them all, read from UI SDK at the version
`rx.ui` pins: `rx.ui.primitives.slider`, `rx.ui.primitives.tabs`,
`rx.ui.primitives.checkbox_group`...

A knob is a slider drawn as a dial. Its keys, drag, ARIA, value commit and
form value are the slider's own; the knob draws it:

```python
import reflex as rx

knob = rx.ui.primitives.slider.create_parts(
    root="div", control="div", track="div", thumb="div", thumb_input="input"
)


class Mixer(rx.State):
    gain: float = 40

    @rx.event
    def set_gain(self, value: float, details: rx.ui.ChangeDetails):
        self.gain = value


def gain_knob():
    return knob.root(
        knob.control(
            knob.track(
                lambda state: rx.fragment(
                    # The dial, turned by the slider's value.
                    rx.ui.box(
                        width="100%",
                        height="100%",
                        border_radius="50%",
                        background_color=rx.ui.tokens.accent[9],
                        rotate=(state.value.to(float) * 2.7 - 135).to_string() + "deg",
                    ),
                    # Twice as tall as the knob, it covers the knob wherever the
                    # value puts it: a press anywhere drags from where it lands.
                    knob.thumb(
                        knob.thumb_input(aria_label="Gain"),
                        width="100%",
                        height="200%",
                    ),
                ),
                width="100%",
                height="100%",
            ),
            width="64px",
            height="64px",
            overflow="hidden",
        ),
        orientation="vertical",
        min=0,
        max=100,
        value=Mixer.gain,
        on_value_change=Mixer.set_gain,
    )
```

The root takes the primitive's options as props, typed by their kind, and
each callback as an event: `on_value_change` and `on_value_commit` here. Each
other part takes the props of its slot, such as the `index` of a thumb.

A part's child can be a function. UI SDK calls it with the state the slot
shows, as `{(state) => ...}` children in React: `state.value` is a Var of the
browser, which renders and styles what the function returns. Read the state
of each slot, and its `data-*` attributes, on the component's page of UI
SDK's docs.

What a primitive allows is UI SDK's to say:

- **A slider drags along its track.** The knob turns by dragging up and down,
  as far as the track is tall. A slider has no wheel input: UI SDK gives the
  wheel to its number input.
- **A slot places its element itself.** A slider's thumb is placed along the
  track by an inline style, which your styles can't move. Draw with the
  render function, as the knob does.
- **A primitive can't be extended.** Its parts are its slots, and its options
  are its own. For something it doesn't do, define a primitive of your own
  from UI SDK's behaviours.
- **UI SDK's look styles a part by its `data-slot`.** Under the `ui-sdk` look,
  the knob's thumb has the look of a slider's thumb until you style its
  background, border and radius. Your styles win; what you leave unset is
  UI SDK's.

## A Primitive of Your Own

`rx.ui.define_primitive` takes what `definePrimitive` takes. Here is UI SDK's
star rating of "Compose Behaviors", line for line:

```python
import reflex as rx

js = rx.ui.js
core = rx.ui.core


def api(context):
    change = js.const("change", core.create_change(context))
    roving = js.const(
        "roving",
        core.create_roving_focus(
            context,
            slot="star",
            key="focused",
            remember=False,
            preferred=lambda star: js.number(star.key) == context.store.get().value,
            claims=lambda state, star: js.cond(
                state.value, js.number(star.key) == state.value, star.key == "1"
            ),
            orientation=lambda: "both",
            loop=lambda: True,
        ),
    )

    def keydown(event, el):
        moved = js.const("moved", roving.keydown(event, el))
        js.if_(
            moved,
            lambda: js.do(
                change(
                    "value", js.number(moved.key), reason="list-navigation", event=event
                )
            ),
        )

    return {
        "roving": roving,
        "rate": lambda value, event: change(
            "value", value, reason="item-press", event=event
        ),
        "keydown": keydown,
    }


rating = rx.ui.define_primitive(
    "star-rating",
    options={
        "value": "number",
        "default_value": "number",
        "on_value_change": "callback",
    },
    controlled=["value"],
    state=lambda options: {
        "value": js.coalesce(options.value, options.default_value, 0),
        "focused": None,
    },
    api=api,
    slots={
        "root": rx.ui.slot(role="radiogroup"),
        "star": rx.ui.slot(
            props={"value": "string"},
            role="radio",
            focus="roving",
            attrs=lambda state, part: {
                "type": "button",
                "aria-checked": js.string(js.number(part.key) == state.value),
                "tabindex": part.api.roving.tab_index(state, part),
                "data-filled": js.cond(js.number(part.key) <= state.value, ""),
            },
            press=lambda part, event: part.api.rate(js.number(part.key), event),
            on={
                "keydown": lambda event, part: js.if_(
                    part.el, lambda: js.do(part.api.keydown(event, part.el))
                )
            },
            bind=lambda el, part: part.api.roving.bind(el, part),
        ),
    },
)
stars = rating.create_parts(root="div", star="button")


class Review(rx.State):
    stars: int = 0

    @rx.event
    def set_stars(self, value: int):
        self.stars = value


def review():
    return stars.root(
        *[stars.star("★", value=str(n), aria_label=f"{n} stars") for n in range(1, 6)],
        aria_label="Rating",
        value=Review.stars,
        on_value_change=Review.set_stars,
        display="flex",
    )
```

The name prefixes the `data-slot` of each part: the root is `star-rating`,
each star `star-rating-star`. A controlled key without a `sync` is copied
from its option whenever the option is given. `agent` tells
[the agent bridge](/docs/rx-ui/agents/) what an agent may do, as in UI SDK.

### Functions in Python

Each function of a definition, such as `state`, `api`, or a slot's `attrs` and
`press`, is a Python function that runs once, while the app compiles, with a
value for each of its parameters. What it builds from them is JavaScript:

- Reading an attribute reads a property, in camel case: `event.ctrl_key` is
  `event.ctrlKey`. Calling it calls it, keyword arguments being one more
  argument, an object: `change("value", 3, reason="press")`.
- `==`, `!=`, `<`, `+`, `*`... are JavaScript's, `==` being `===`. `&`, `|`
  and `~` are `&&`, `||` and `!`. A dict is an object, a list an array, a
  function an arrow function.
- `js.cond`, `js.coalesce`, `js.number`, `js.string` and `js.undefined` are
  `?:`, `??`, `Number()`, `String()` and `undefined`. `js.raw` writes
  JavaScript as it is.
- A function longer than one expression makes statements: `js.const(name,
  value)` declares a constant, `js.do(...)` runs calls whose value nothing
  uses, and `js.if_(condition, then, otherwise)` runs a branch, a function
  without parameters, whose returned value is returned early.

A Python `if` or `for` runs while the app compiles, not in the browser: use
`js.if_`, or the methods of the values, such as `items().find(...)`. A
function can't read a state var: it runs outside React. Give the value to
the root as an option.

### Functions in JavaScript

What is clearer in JavaScript is written there, in a module of your app:

```javascript
// dj/js/knob.js
import { formatNumber } from "@ui-sdk/core/number";

export const gainText = (value) =>
  `${formatNumber((value - 100) * 0.6, "en-US", { maximumFractionDigits: 1 })} dB`;
```

```python
knob_js = rx.ui.js.module("js/knob.js")

knob.root(..., format=knob_js.gain_text)
```

`rx.ui.js.module` takes the path relative to the Python file that calls it.
It is linked into the app with every script, style and JSON file of its
directory and the directories under it (not `node_modules` or hidden ones),
at the same places relative to each other, so its relative imports resolve;
it imports UI SDK as any page does. Its exports work wherever a value does:
as an option of a root, or as a field of a definition, such as
`api=knob_js.knob_api`. Keep Python for a few lines of glue, and put anything
longer in the module.

It is the same linking as
[`rx.ui.SDKComponent.local`](/docs/rx-ui/wrapping-ui-sdk/#a-component-of-your-own-in-javascript),
which names a React component of the module instead of its functions.

## Everything rx.ui Gives a Part

A part is a component of `rx.ui`, so it takes:

- styles: keyword styles, `style` and `class_name`, compiled to static CSS,
  with UI SDK's attributes as conditions: `color={"[data-filled]": "gold"}`;
- [`slots`](/docs/rx-ui/styling/#slots) of an element around it, by its
  `data-slot`: `slots={"star-rating-star": {"font_size": "24px"}}`;
- a value bound to state, or left to the browser with `default_value`;
- events with their [details](/docs/rx-ui/wrapping-ui-sdk/): a handler
  takes the value alone, or the value and `rx.ui.ChangeDetails`;
- the [agent bridge](/docs/rx-ui/agents/), which sees every primitive.

A page ships the primitives and parts it renders, and nothing of the others.
