# Build a component rx.ui doesn't ship

rx.ui's components with behaviour are made of UI SDK's primitives. So is any
new one: a knob, a rating of your own, a stepper. Build it in Python, under
UI SDK's names, so what UI SDK's docs say about a primitive works:
`definePrimitive` is `rx.ui.define_primitive`, `slot` is `rx.ui.slot`,
`createParts` is `primitive.create_parts`, `@ui-sdk/core`'s exports are
`rx.ui.core`. Names are in snake case: `default_value`, `thumb_input`.

**Never write the behaviour UI SDK has**: no hand-made keyboard handling,
value stepping, drag, focus moves or ARIA. Find the primitive or the
behaviour that does it.

## 1. Reuse a primitive of UI SDK

`rx.ui.primitives` holds the primitive of each UI SDK component (`slider`,
`tabs`, `rating`, `checkbox_group`... `llms.txt` lists them all). Map the
slots you render to elements, and draw them yourself:

```python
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
                # A function child gets the slot's state, as in React.
                lambda state: rx.fragment(
                    rx.ui.box(
                        rotate=(state.value.to(float) * 2.7 - 135).to_string() + "deg",
                        width="100%",
                        height="100%",
                    ),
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

- The root takes the primitive's options as props; callbacks are events whose
  handler takes the value, and optionally `rx.ui.ChangeDetails`.
- Each part takes the props of its slot (`index` of a thumb, `value` of an
  item), styles, `class_name`, and is styled from outside by
  `slots={"slider-thumb": {...}}`: its `data-slot` is `<name>-<slot>`.
- A slot that places its element by an inline style keeps it there, as a
  slider's thumb: draw with the render function. For the knob above, the
  thumb twice the track's height covers the knob, so a press anywhere drags
  from where it lands; `overflow="hidden"` keeps it inside.
- What a primitive lacks, add through its api, never by copying its logic: a
  slider has no wheel, so a knob steps it with a controller,
  `controller = rx.ui.js.once(rx.ui.core.entry("slider").create_slider_controller())`
  given to the root as `controller=controller`, and a wheel listener on the
  same root calling `controller.set_value(...)` (the Primitives guide has the
  recipe). `rx.ui.js.once(value)` is `useState(() => value)`: give it to
  props of one element.

## 2. Define a primitive

```python
js = rx.ui.js


def api(context):
    change = js.const("change", rx.ui.core.create_change(context))
    return {
        "rate": lambda value, event: change(
            "value", value, reason="item-press", event=event
        )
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
        "value": js.coalesce(options.value, options.default_value, 0)
    },
    api=api,
    slots={
        "root": rx.ui.slot(role="radiogroup"),
        "star": rx.ui.slot(
            props={"value": "string"},
            role="radio",
            focus="roving",
            attrs=lambda state, part: {
                "aria-checked": js.string(js.number(part.key) == state.value),
            },
            press=lambda part, event: part.api.rate(js.number(part.key), event),
        ),
    },
)
stars = rating.create_parts(root="div", star="button")
stars.root(
    *[stars.star("★", value=str(n), aria_label=f"{n} stars") for n in range(1, 6)],
    aria_label="Rating",
    default_value=3,
)
```

UI SDK's full star rating, with roving focus and arrow keys, is in the
Primitives guide (https://reflex.dev/docs/rx-ui/primitives/).

Each function runs once, at compile time, on placeholders, and is written as
JavaScript:

- `event.ctrl_key` reads `event.ctrlKey`; `change("value", 3, reason="press")`
  passes the keyword arguments as one object.
- `==` is `===`; `&`, `|`, `~` are `&&`, `||`, `!`; dicts, lists and lambdas
  are objects, arrays and arrow functions.
- Statements: `js.const("name", value)`, `js.do(call, ...)`,
  `js.if_(condition, lambda: ..., lambda: ...)`. A branch that returns a value
  returns it early. A Python `if` runs at compile time: it is never a branch
  in the browser.
- A state var can't be read in a function: pass it to the root as an option.

## 3. JavaScript of your own

When the logic reads better in JavaScript, put it in a module beside the
Python file and use its exports as values:

`knob_js = rx.ui.js.module("js/knob.js")` takes the path relative to the
Python file that calls it. Use its exports as values:
`knob.root(..., format=knob_js.gain_text)`, or
`rx.ui.define_primitive(..., api=knob_js.knob_api)`.

It is linked with every script, style and JSON file of its directory, so its
relative imports resolve. Import UI SDK from `@ui-sdk/core` in it. No
`rx.asset`, no `lib_dependencies`. A React component of your own, in such a
module, is wrapped by a subclass of `rx.ui.SDKComponent` whose `library` is
`rx.ui.js.module("js/knob.jsx").specifier`.

## Test it

Test it as any control (testing.md): by role and name, with the keys and the
pointer, and the state it is bound to.
