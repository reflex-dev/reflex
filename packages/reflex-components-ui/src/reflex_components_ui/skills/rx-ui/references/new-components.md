# Build a component rx.ui doesn't ship

rx.ui's components with behaviour are made of UI SDK's primitives. So is any
new one: a knob, a rating of your own, a stepper. Build it in Python, under
UI SDK's names, so what UI SDK's docs say about a primitive works:
`definePrimitive` is `rx.ui.define_primitive`, the `slot` that its `slots`
function receives is `rx.ui.slot`, `createParts` of `@ui-sdk/react` is
`primitive.create_parts`, and `@ui-sdk/core`'s exports are `rx.ui.core`
(`rx.ui.core.entry("slider")` for `@ui-sdk/core/slider`). Names are in snake case: `default_value`, `thumb_input`.

**Never write the behaviour UI SDK has**: no hand-made keyboard handling,
value stepping, drag, focus moves or ARIA. Try, in order: (1) a primitive UI
SDK already has, drawn with parts of your own; (2) a primitive of your own,
defined from UI SDK's behaviours; (3) for logic that reads better in
JavaScript, a module of your own that the primitive uses.

## 1. Reuse a primitive of UI SDK

`rx.ui.primitives` holds the primitive of each UI SDK component (`slider`,
`tabs`, `rating`, `checkbox_group`... `llms.txt` lists them all). Map the
slots you render to elements with `create_parts`, and draw them yourself.

A complete knob, on UI SDK's slider: the slider gives it its keys (arrows,
Page Up/Down, Home/End), its drag, its ARIA and its commit; the knob draws a
dial, shows the focus, and adds the wheel the slider lacks. Copy it whole,
then change the drawing:

```python
js = rx.ui.js
tokens = rx.ui.tokens

knob = rx.ui.primitives.slider.create_parts(
    root="div", control="div", track="div", thumb="div", thumb_input="input"
)

# The slider has no wheel: a controller of its own steps it, by UI SDK's
# number steps, so a disabled knob ignores the wheel too.
knob_controller = js.once(rx.ui.core.entry("slider").create_slider_controller())
numbers = rx.ui.core.entry("number")


def knob_wheel(el):
    """Step the knob with the wheel, without scrolling the page.

    Args:
        el: The knob's root element.

    Returns:
        What removes the listener.
    """

    def turn(event):
        js.do(event.prevent_default())
        js.do(
            knob_controller.set_value(
                numbers.step_by(
                    knob_controller.get_value(),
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


knob_wheel_ref = js.once(knob_wheel)


class Mixer(rx.State):
    gain: float = 40
    committed: float = 40

    @rx.event
    def set_gain(self, value: float, details: rx.ui.ChangeDetails):
        self.gain = value
        # A wheel step or a reset goes through the controller, which commits
        # nothing: save it on its change.
        if details["reason"] in ("wheel", "reset"):
            self.committed = value

    @rx.event
    def commit_gain(self, value: float):
        self.committed = value


def gain_knob():
    return knob.root(
        knob.control(
            knob.track(
                # A function child gets the slot's state: state.value is the
                # slider's value, in the browser.
                lambda state: rx.fragment(
                    # The dial: -135 to 135 degrees across 0 to 100.
                    rx.ui.box(
                        rx.ui.box(
                            width="4px",
                            height="40%",
                            margin="0 auto",
                            background_color=tokens.gray[12],
                        ),
                        width="100%",
                        height="100%",
                        border_radius="50%",
                        background_color=tokens.accent[9],
                        rotate=(state.value.to(float) * 2.7 - 135).to_string() + "deg",
                    ),
                    # Twice as tall as the knob, the thumb covers it wherever
                    # the value puts it: a press anywhere drags from there.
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
            # The focus is on the hidden range input: the knob shows it.
            outline={
                "default": "none",
                ":has(:focus-visible)": f"2px solid {tokens.focus[8]}",
            },
            outline_offset="2px",
        ),
        # The root reads both values made once, so the wheel steps the
        # controller the slider uses.
        custom_attrs={"ref": knob_wheel_ref},
        controller=knob_controller,
        # A double click resets it through the same controller, so a
        # disabled knob stays where it is.
        on_double_click=js.function(
            lambda event: js.do(knob_controller.set_value(50, reason="reset"))
        ),
        width="64px",
        min_width="0",
        orientation="vertical",
        min=0,
        max=100,
        value=Mixer.gain,
        on_value_change=Mixer.set_gain,
        on_value_commit=Mixer.commit_gain,
    )
```

Why each piece is there:

- **The track is the knob**, as tall as it, with `orientation="vertical"`: a
  drag up the knob's height turns it from its minimum to its maximum.
- **The thumb is twice the track's height** and covers the knob, because UI
  SDK places it along the track with an inline style yours can't move. A
  press anywhere is a press on the thumb, so it drags from where it lands
  instead of jumping. `overflow="hidden"` keeps it inside the knob.
- **The thumb and track are transparent**, and the root is the knob's width:
  the parts carry the slider's `data-slot`s, so otherwise they keep the look
  and the width of a slider.
- **The focus ring is on the control**, `":has(:focus-visible)"`: the range
  input that takes the focus is hidden.
- **The wheel goes through the slider's api**, never through code of your
  own that computes the value: `controller.set_value(...)` runs the
  slider's checks and calls `on_value_change` with the reason `"wheel"`.
  `js.once(value)` makes the value once per element, as
  `useState(() => value)`: give the controller and the `ref` to the same
  element, the root. Take the direction from `delta_y`, or `delta_x` when it
  is 0: a wheel turned with Shift is a horizontal one.
- **A trigger reaches the controller too**: `on_double_click=js.function(...)`
  on the root calls `knob_controller.set_value(...)`, so a reset is the
  slider's change, refused while the knob is disabled. A trigger's argument is
  Reflex's event data, with snake-case keys: read it as `event["shift_key"]`,
  never `event.shift_key`, which reads `shiftKey`. Don't pass it to
  `set_value`, which takes a DOM event.
- **The controller commits nothing**: UI SDK's slider has no public commit,
  so a wheel step or a reset calls `on_value_change` and not
  `on_value_commit`. Save those on their change, by their reason.
- The root takes the primitive's options (`min`, `max`, `orientation`,
  `controller`...) as props and its callbacks as events; each other part
  takes the props of its slot, such as a thumb's `index`. A part's
  `data-slot` is `<primitive>-<slot>`: style it from outside with
  `slots={"slider-thumb": {...}}`.

### Primitives without a root

A dialog, a menu, a popover, a tooltip, a drawer, a hover card, an alert
dialog, a checkbox group, a toggle group, an autocomplete and a few others have
no root slot: their trigger and content are separate elements. Give
`create_parts` no `root=`. `parts.root(...)` still exists, renders no element,
shares the instance with the parts inside, and takes the primitive's options:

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

- `on_action`, and the other options of the "action" kind (a command's, a
  tree's, a button's, a trigger menu's `on_select`), are events whose handler
  gets the value alone: no `rx.ui.ChangeDetails`. A change of a value, such as
  `on_open_change`, still takes the details.
- A part that has no look of its own gets none: style the content yourself,
  and the items by their state, such as `[data-highlighted]`.
- A part whose props include `name`, such as a field's control, is a form
  control: `rx.ui.form`'s `on_submit` gets its value under that name.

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

### Two kinds of expression

The functions you write get one of two kinds of value, which read names
differently:

| Function | Gets | `x.default_value` reads | Annotate with |
| --- | --- | --- | --- |
| A part's child, `knob.track(lambda state: ...)` | a Reflex var of the slot's state, read while the page renders | the key `default_value` as written: read a camel-case key as `state["defaultValue"]` | `rx.Var` |
| A primitive's `state`, `api`, `sync`, a slot's `attrs`, `press`, `on`, `bind`; `js.function`, `js.once`, a function given to them | `rx.ui.js.Expr`, compiled to JavaScript once | `defaultValue`: snake case is camel case | `rx.ui.js.Expr` |

One exception: a `js.function` given to a part's event trigger, such as
`on_double_click`, gets Reflex's event data, whose keys are in snake case.
Its argument is an `Expr`, but read it by index, `event["shift_key"]`:
`event.shift_key` reads `shiftKey`, which isn't there.

An `Expr` is a var too, so it goes wherever a var does. A var of the render
function is not an `Expr`: build styles and children from it, as from any
state var, not JavaScript calls.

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
