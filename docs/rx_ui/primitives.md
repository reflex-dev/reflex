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
                        background_color="transparent",
                        border="none",
                        border_radius="0",
                    ),
                ),
                width="100%",
                height="100%",
                background_color="transparent",
            ),
            width="64px",
            height="64px",
            overflow="hidden",
            border_radius="50%",
            # The focus is on the range input in the thumb, which UI SDK
            # hides: the knob shows it.
            outline={
                "default": "none",
                ":has(:focus-visible)": f"2px solid {rx.ui.tokens.focus[8]}",
            },
            outline_offset="2px",
        ),
        width="64px",
        min_width="0",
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

### The Knob's Recipe

Five things make a slider a knob, and each matters:

- **The track is the knob**, as tall as it: the slider drags along its track,
  so a drag up the knob's height turns it from its minimum to its maximum,
  with `orientation="vertical"`.
- **The thumb is twice as tall as the track.** UI SDK places the thumb along
  the track with an inline style your styles can't move. Twice the track's
  height, the thumb covers the whole knob wherever the value puts it, so a
  press anywhere on the knob is a press on the thumb: UI SDK then drags from
  where the press lands rather than jumping to it. `overflow="hidden"` on the
  control keeps the thumb within the knob, and keeps the knob in its own box.
- **The dial is drawn from the slider's state**, by the render function of
  the track.
- **The thumb and the track are transparent, and the root is the knob's
  width.** The parts carry the slider's `data-slot`s, so they keep a
  slider's look, and the root a slider's width, until you set them.
- **The focus is shown on the control**, by `":has(:focus-visible)"`: it is
  on the range input inside the thumb, which UI SDK hides.

### The Wheel

A slider has no wheel input: UI SDK gives the wheel to its number input. A
knob that turns with the wheel steps the slider through its controller,
UI SDK's way to change a component from outside its parts, with the steps of
`@ui-sdk/core/number`:

```python
js = rx.ui.js
controller = js.once(rx.ui.core.entry("slider").create_slider_controller())
numbers = rx.ui.core.entry("number")


def wheel(el):
    def turn(event):
        js.do(event.prevent_default())
        js.do(
            controller.set_value(
                numbers.step_by(
                    controller.get_value(),
                    {
                        # Shift turns a wheel sideways: deltaY is 0.
                        "direction": js.cond(
                            js.cond(event.delta_y, event.delta_y, event.delta_x) < 0,
                            1,
                            -1,
                        ),
                        "size": js.cond(event.shift_key, "large", "step"),
                    },
                    {"min": 0, "max": 100, "step": 1},
                ),
                reason="wheel",
                event=event,
            )
        )

    listener = js.const("listener", turn)
    js.do(el.add_event_listener("wheel", listener, passive=False))
    return lambda: js.do(el.remove_event_listener("wheel", listener))


knob.root(
    ...,
    controller=controller,
    custom_attrs={"ref": js.once(wheel)},
    # A double click resets it, through the same controller: to the
    # minimum with Shift held, read from Reflex's event data by its key.
    on_double_click=js.function(
        lambda event: js.do(
            controller.set_value(js.cond(event["shift_key"], 0, 50), reason="reset")
        )
    ),
)
```

`js.once(value)` makes a value once for each element that reads it, as
`useState(() => value)` does: here the controller, and the function React
calls with the root's element, which listens to the wheel without letting the
page scroll. Give both to the same element, the root: a value made once
belongs to the element whose props read it. The change goes through the
slider's `setValue`, so a disabled or read-only knob ignores the wheel, and
`on_value_change` gets the reason `"wheel"`. A wheel turned with Shift comes
as a horizontal one, with `deltaY` 0 in Chromium: take the direction from
`deltaX` then, and `"large"` steps.

An event trigger of a part reaches the controller as well:
`js.function(...)` is a handler a trigger takes, here a double click that
resets the knob through `setValue`, which a disabled knob refuses. Reflex
passes the handler its own event data rather than the DOM event: an object
whose keys are in snake case, such as `shift_key` and `client_x`. Read them
with `event["shift_key"]`: `event.shift_key` is read in camel case, as for a
DOM event, and is undefined there. Leave `event` out of the call to
`set_value`, which takes a DOM event.

`setValue` commits nothing, and UI SDK's slider has no public commit: a
wheel step or a reset calls `on_value_change` with its reason, and never
`on_value_commit`. Save those on their change.

### Primitives Without a Root

Fourteen of UI SDK's primitives have no root slot, because their parts are
separate elements: `alert_dialog`, `autocomplete`, `checkbox_group`, `dialog`,
`drawer`, `field_group`, `field_set`, `hover_card`, `input_group`, `menu`,
`popover`, `toggle_group`, `tooltip` and `trigger_menu`. `create_parts` takes
no `root=` for them. As `createParts` gives it, `parts.root(...)` renders no
element: it shares the instance with the parts inside, and takes the
primitive's options.

```python
menu = rx.ui.primitives.menu.create_parts(trigger="button", content="div", item="div")


class Editor(rx.State):
    last_action: str = ""

    @rx.event
    def run(self, value: str):
        self.last_action = value


def actions_menu():
    return menu.root(
        menu.trigger("Actions"),
        menu.content(
            menu.item("Duplicate", value="duplicate"),
            menu.item("Delete", value="delete", destructive=True),
            padding="4px",
            border_radius=rx.ui.tokens.radius[3],
            background_color=rx.ui.tokens.color.panel_solid,
            box_shadow=rx.ui.tokens.shadow[5],
        ),
        on_action=Editor.run,
    )
```

The menu places its content beside the trigger, moves through the items with
the keys, and closes after an item is chosen; the parts give it no look, so
the content's background, shadow and padding are the app's.

**Actions.** An option of the "action" kind is an event whose handler gets
the value alone, with no `rx.ui.ChangeDetails`: `on_action` of a menu, a
command, a tree and a button, and `on_select` of a trigger menu. An option
that changes a value, such as `on_open_change`, takes the details as well.

**Form controls.** A part whose props include `name` is a form control: a
form with a typed submit handler sees the value under that name.

### What UI SDK Allows

- **A primitive can't be extended.** Its parts are its slots, and its options
  are its own. For something it doesn't do, add it through its api, as the
  wheel does, or define a primitive of your own from UI SDK's behaviours.
- **UI SDK's look styles a part by its `data-slot`.** Under the `ui-sdk` look,
  a knob's parts carry the slider's `data-slot`s, so its thumb and track have
  the look of a slider's until you style their background, border and radius,
  and its root the slider's width. Your styles win; what you leave unset is
  UI SDK's.
- **`createParts` renders what each slot is on its own.** Some of UI SDK's
  own components write a part by hand, and those can't be made with
  `create_parts`, in JavaScript or here:
  - Parts that repeat are told apart by their `id` or `value`, which
    `createParts` passes only where the slot takes one. A slider's thumbs
    take an `index`, so a slider of parts has one thumb, as the knob does:
    a range takes `rx.ui.slider`.
  - `createParts` makes its root the instance. A radio group's radios are its
    `root` slot, with the group a slot of its own, so it takes
    `rx.ui.radio_group`.
  - A popover's or a tooltip's content stays where it is in the page, not in
    the portal UI SDK's components move it to: an element around it that
    clips its overflow clips the content too.
- **A primitive without a root slot**, such as a dialog, a menu or a popover,
  has a root all the same: it renders no element, takes the options, and
  shares the instance with the parts inside.
- **An action runs, it doesn't report a change**: an option of that kind, such
  as a menu's `on_action`, sends its handler the value alone, as the item's
  value, without the details of a change.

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
        "root": rx.ui.slot(
            role="radiogroup",
            # A radio group moves with keys: say which part handles them.
            keys={"none": "Each star handles the arrow keys."},
        ),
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

### Two Kinds of Expression

The functions of a primitive and of its parts get one of two kinds of value:

| Function | Gets | Annotate with |
| --- | --- | --- |
| A part's child: `knob.track(lambda state: ...)` | a Reflex `Var` of the slot's state, as any state var | `rx.Var` |
| A definition's `state`, `api`, `sync`; a slot's `attrs`, `press`, `on`, `bind`; `js.function`, `js.once` and the functions given to them | an `rx.ui.js.Expr`, compiled to JavaScript once | `rx.ui.js.Expr` |

They read names differently. An `Expr` reads an attribute in camel case:
`options.default_value` is `options.defaultValue`. A `Var` reads a key as it
is written, so `state.default_value` is the key `default_value`: read a key in
camel case by index, `state["defaultValue"]`. One `Expr` holds keys in snake
case: the argument of a `js.function` given to a part's event trigger, such as
`on_double_click`, is Reflex's event data, not the DOM event, so read it by
index too, `event["shift_key"]`. An `Expr` is a `Var`, so it
goes wherever a var does; the `Var` of a render function is not an `Expr`,
and is used as a state var is, in props, styles and children.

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
`api=knob_js.knob_api`. Its default export is `knob_js.default`. Each
export is imported under a name of its own, so two modules may export the same
name. Keep Python for a few lines of glue, and put anything longer in the
module.

A React component of your own, in such a module, is wrapped the same way,
with the module's `specifier` as the `library` of an `rx.ui.SDKComponent`: see
[A Component of Your Own in JavaScript](/docs/rx-ui/wrapping-ui-sdk/#a-component-of-your-own-in-javascript).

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
