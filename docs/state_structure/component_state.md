```python exec
import reflex as rx
```

# Component State

_New in version 0.4.6_.

Defining a subclass of `rx.ComponentState` creates a special type of state that is tied to an
instance of a component, rather than existing globally in the app. A Component State combines
[UI code](/docs/ui/overview/) with state [Vars](/docs/vars/base-vars/) and
[Event Handlers](/docs/events/events-overview/),
and is useful for creating reusable components which operate independently of each other.

Use `ComponentState` when several explicitly created instances of one reusable widget need independent mutable State.
For page or workflow data, prefer a feature-owned class that directly inherits from `rx.State`. For reusable UI that
does not need independent mutable State, prefer a component function that accepts values and event handlers.

See [Scaling State](/docs/state-structure/scaling-state/#componentstate-owns-a-component-instance) for the complete
decision guide and the recommended pattern for dynamic collections.

```md alert warning
# ComponentState cannot be used inside `rx.foreach()` as it will only create one state instance for all elements in the loop. Each iteration of the foreach will share the same state, which may lead to unexpected behavior.

Keep the selected item, editing identifier, or draft values in the owning page or feature State when rendering a
dynamic collection. Render each item with a stateless component function.
```

## Using ComponentState

```python demo exec
class ReusableCounter(rx.ComponentState):
    count: int = 0

    @rx.event
    def set_count(self, value: int):
        self.count = value

    @rx.event
    def increment(self):
        self.count += 1

    @rx.event
    def decrement(self):
        self.count -= 1

    @classmethod
    def get_component(cls, **props):
        return rx.hstack(
            rx.button("Decrement", on_click=cls.decrement),
            rx.text(cls.count),
            rx.button("Increment", on_click=cls.increment),
            **props,
        )


reusable_counter = ReusableCounter.create


def multiple_counters():
    return rx.vstack(
        reusable_counter(),
        reusable_counter(),
        reusable_counter(),
    )
```

```python test
def test_counters_have_independent_state(demo):
    counts = demo.get_by_text(re.compile(r"^-?\d+$"))
    expect(counts).to_have_text(["0", "0", "0"])
    demo.get_by_role("button", name="Increment").nth(1).click()
    demo.get_by_role("button", name="Decrement").nth(2).click()
    expect(counts).to_have_text(["0", "1", "-1"])
```

The vars and event handlers defined on the `ReusableCounter`
class are treated similarly to a normal State class, but will be scoped to the component instance. Each time a
`reusable_counter` is created, a new state class for that instance of the component is also created.

The `get_component` classmethod is used to define the UI for the component and link it up to the State, which
is accessed via the `cls` argument. Other states may also be referenced by the returned component, but
`cls` is the newly created state class unique to the component being returned.

## Passing Props

Similar to a normal Component, the `ComponentState.create` classmethod accepts the arbitrary
`*children` and `**props` arguments, and by default passes them to your `get_component` classmethod.
These arguments may be used to customize the component, either by applying defaults or
passing props to certain subcomponents.

```python eval notest
rx.divider()
```

In the following example, we implement an editable text component that allows the user to click on
the text to turn it into an input field. If the user does not provide their own `value` or `on_change`
props, then the defaults defined in the `EditableText` class will be used.

```python demo exec
class EditableText(rx.ComponentState):
    text: str = "Click to edit"
    original_text: str
    editing: bool = False

    @rx.event
    def set_text(self, value: str):
        self.text = value

    @rx.event
    def start_editing(self, original_text: str):
        self.original_text = original_text
        self.editing = True

    @rx.event
    def stop_editing(self):
        self.editing = False
        self.original_text = ""

    @classmethod
    def get_component(cls, **props):
        # Pop component-specific props with defaults before passing **props
        value = props.pop("value", cls.text)
        on_change = props.pop("on_change", cls.set_text)
        cursor = props.pop("cursor", "pointer")

        # Set the initial value of the State var.
        initial_value = props.pop("initial_value", None)
        if initial_value is not None:
            cls.__fields__["text"].set_default(initial_value)

        # Form elements for editing, saving and reverting the text.
        edit_controls = rx.hstack(
            rx.input(
                value=value,
                on_change=on_change,
                **props,
            ),
            rx.icon_button(
                rx.icon("x"),
                on_click=[
                    on_change(cls.original_text),
                    cls.stop_editing,
                ],
                type="button",
                color_scheme="red",
            ),
            rx.icon_button(rx.icon("check")),
            align="center",
            width="100%",
        )

        # Return the text or the form based on the editing Var.
        return rx.cond(
            cls.editing,
            rx.form(
                edit_controls,
                on_submit=lambda _: cls.stop_editing(),
            ),
            rx.text(
                value,
                on_click=cls.start_editing(value),
                cursor=cursor,
                **props,
            ),
        )


editable_text = EditableText.create


def editable_text_example():
    return rx.vstack(
        editable_text(),
        editable_text(initial_value="Edit me!", color="var(--blue-11)"),
        editable_text(
            initial_value="Reflex is fun", font_family="monospace", width="100%"
        ),
    )
```

```python test
def test_editable_text_saves_and_reverts(demo):
    demo.get_by_text("Click to edit").click()
    demo.get_by_role("textbox").fill("Saved text")
    demo.get_by_role("button").nth(1).click()
    expect(demo.get_by_text("Saved text", exact=True)).to_be_visible()
    demo.get_by_text("Edit me!").click()
    demo.get_by_role("textbox").fill("Discarded")
    demo.get_by_role("button").nth(0).click()
    expect(demo.get_by_text("Edit me!", exact=True)).to_be_visible()
    expect(demo.get_by_text("Reflex is fun", exact=True)).to_be_visible()
```

Calling `cls.__fields__["text"].set_default` in `get_component` sets the default for
that component's new state class, which owns a copy of each field: other
components keep their own defaults. Resetting the component's state restores the
configured default. Assigning `cls.text` itself raises `TypeError`, because
`cls.text` is the var the UI references; see
[Changing Defaults](/docs/vars/base-vars/#changing-defaults).

A browser storage var declared with a `name`, such as
`rx.LocalStorage("light", name="theme")`, stores every component's value under
that one key, so the components overwrite each other's stored value. To persist a
value per component, give each component its own storage value in
`get_component`, here named by a `key` prop that identifies the component, or
leave `name` unset so each component state gets its own key:

```python
class ThemeToggle(rx.ComponentState):
    theme: str = rx.LocalStorage("light", name="theme")

    @classmethod
    def get_component(cls, key: str, initial: str = "light", **props):
        cls.__fields__["theme"].set_default(
            rx.LocalStorage(initial, name=f"theme_{key}")
        )
        return rx.text(cls.theme, **props)
```

```python eval notest
rx.divider()
```

Because this `EditableText` component is designed to be reusable, it can handle the case
where the `value` and `on_change` are linked to a normal global state.

```python exec
# Hack because flexdown re-inits modules
EditableText._per_component_state_instance_count = 4
```

```python demo exec
class EditableTextDemoState(rx.State):
    value: str = "Global state text"

    @rx.event
    def set_value(self, value: str):
        self.value = value


def editable_text_with_global_state():
    return rx.vstack(
        editable_text(
            value=EditableTextDemoState.value, on_change=EditableTextDemoState.set_value
        ),
        rx.text(EditableTextDemoState.value.upper()),
    )
```

```python test
def test_editable_text_uses_global_state(demo):
    expect(demo.get_by_text("GLOBAL STATE TEXT", exact=True)).to_be_visible()
    demo.get_by_text("Global state text", exact=True).click()
    demo.get_by_role("textbox").fill("shared value")
    demo.get_by_role("textbox").press("Enter")
    expect(demo.get_by_text("shared value", exact=True)).to_be_visible()
    expect(demo.get_by_text("SHARED VALUE", exact=True)).to_be_visible()
```

## Accessing the State

The underlying state class of a `ComponentState` is accessible via the `.State` attribute. To use it,
assign an instance of the component to a local variable, then include that instance in the page.

```python exec
# Hack because flexdown re-inits modules
ReusableCounter._per_component_state_instance_count = 4
```

```python demo exec
def counter_sum():
    counter1 = reusable_counter()
    counter2 = reusable_counter()
    return rx.vstack(
        rx.text(f"Total: {counter1.State.count + counter2.State.count}"),
        counter1,
        counter2,
    )
```

```python test
def test_total_sums_both_counters(demo):
    total = demo.get_by_text(re.compile(r"^Total:"))
    expect(total).to_have_text("Total: 0")
    demo.get_by_role("button", name="Increment").first.click()
    demo.get_by_role("button", name="Increment").last.click()
    demo.get_by_role("button", name="Increment").last.click()
    expect(total).to_have_text("Total: 3")
```

```python eval notest
rx.divider()
```

Other components can also affect a `ComponentState` by referencing its event handlers or vars
via the `.State` attribute.

```python exec
# Hack because flexdown re-inits modules
ReusableCounter._per_component_state_instance_count = 6
```

```python demo exec
def extended_counter():
    counter1 = reusable_counter()
    return rx.vstack(
        counter1,
        rx.hstack(
            rx.icon_button(rx.icon("step_back"), on_click=counter1.State.set_count(0)),
            rx.icon_button(rx.icon("plus"), on_click=counter1.State.increment),
            rx.button(
                "Double", on_click=counter1.State.set_count(counter1.State.count * 2)
            ),
            rx.button(
                "Triple", on_click=counter1.State.set_count(counter1.State.count * 3)
            ),
        ),
    )
```

```python test
def test_external_buttons_drive_counter_state(demo):
    count = demo.get_by_text(re.compile(r"^-?\d+$"))
    buttons = demo.get_by_role("button")
    demo.get_by_role("button", name="Increment").click()
    expect(count).to_have_text("1")
    demo.get_by_role("button", name="Double").click()
    expect(count).to_have_text("2")
    demo.get_by_role("button", name="Triple").click()
    expect(count).to_have_text("6")
    buttons.nth(3).click()
    expect(count).to_have_text("7")
    buttons.nth(2).click()
    expect(count).to_have_text("0")
```

## Naming the State

Every `create()` call builds its own state class. By default those classes are
numbered in the order they are created — `ReusableCounter_n1`,
`ReusableCounter_n2`, and so on — so inserting or reordering a `create()` call
renames every instance after it.

Pass `_state_key` to name an instance instead:

```python
cart_counter = ReusableCounter.create(_state_key="cart")
wishlist_counter = ReusableCounter.create(_state_key="wishlist")
```

The key must be a valid Python identifier without uppercase letters, since the
state's default name is snake-cased and `cartItem` would name the same state as
`cart_item`. It must also be unique among the keyed instances of components with
that class name. Keyed instances do not advance the counter, so adding one leaves
the names of the unkeyed instances alone.

Reusing a key raises: one key names one state. To render a keyed component on
several pages, create it once and embed that same instance in each page, rather
than calling `create()` again with the same key.

A stable name matters when something outside the app refers to it — most
directly [state and event name minification](/docs/api-reference/minification/),
where each instance gets its own `minify.json` entry keyed by that name, under
the module that defines the component:

```json
"my_app.counter.State.ReusableCounter__cart": {
  "id": "b",
  "parent": "reflex.state.State"
}
```

Without a key, that entry is keyed by creation order, and reordering the page
moves every instance to a different entry.
