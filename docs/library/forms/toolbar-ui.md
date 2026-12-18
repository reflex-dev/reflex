---
components:
  - rx.ui.toolbar.root
  - rx.ui.toolbar.button
  - rx.ui.toolbar.link
  - rx.ui.toolbar.input
  - rx.ui.toolbar.group
  - rx.ui.toolbar.separator
---
```python exec
import reflex as rx
```

# Toolbar

`rx.ui.toolbar` groups buttons, links and fields into one row with a single tab stop. It renders the parts of a UI SDK toolbar, whose styles are compiled at build time: UI SDK gives the row the `toolbar` role and its orientation, moves the focus between the items with the arrow keys, Home and End, remembers the item focused last, and leaves a field's caret its own keys. [rx.ui](/rx-ui/overview/) covers installing the package.

## Parts

| Part | Renders | Does |
| --- | --- | --- |
| `rx.ui.toolbar.root` | a `div` | The row, with one tab stop. Name it with `aria_label`. It gives its `size` to the buttons and links not given one. |
| `rx.ui.toolbar.button` | a `button` | A button, drawn as `rx.ui.button` with the `"ghost"` variant by default. |
| `rx.ui.toolbar.link` | an `a` | A link, drawn as a button. With `as_child`, it renders as its child, such as an `rx.link`. |
| `rx.ui.toolbar.input` | an `input` | A text field. The arrow keys move its caret, and leave it only from the end they point at. |
| `rx.ui.toolbar.group` | a `div` | A named set of related items. Name it with `aria_label`. |
| `rx.ui.toolbar.separator` | a `div` | A line between sets, across the toolbar. |

## Basic Example

```python demo
rx.ui.toolbar.root(
    rx.ui.toolbar.group(
        rx.ui.toolbar.button("Bold"),
        rx.ui.toolbar.button("Italic"),
        rx.ui.toolbar.button("Underline"),
        aria_label="Format",
    ),
    rx.ui.toolbar.separator(),
    rx.ui.toolbar.button("Undo", color_scheme="gray"),
    rx.ui.toolbar.button("Redo", color_scheme="gray"),
    rx.ui.toolbar.separator(),
    rx.ui.toolbar.link("Help", href="#"),
    aria_label="Editor",
)
```

```python test
def test_ui_toolbar_arrow_keys_move_between_items(demo):
    toolbar = demo.get_by_role("toolbar", name="Editor")
    expect(toolbar).to_have_attribute("aria-orientation", "horizontal")
    expect(toolbar.get_by_role("group", name="Format").get_by_role("button")).to_have_text([
        "Bold",
        "Italic",
        "Underline",
    ])
    expect(toolbar.get_by_role("button")).to_have_text([
        "Bold",
        "Italic",
        "Underline",
        "Undo",
        "Redo",
    ])
    expect(toolbar.get_by_role("separator")).to_have_count(2)
    help_link = toolbar.get_by_role("link", name="Help")
    expect(help_link).to_have_attribute("href", "#")
    bold = toolbar.get_by_role("button", name="Bold")
    expect(bold).to_have_attribute("tabindex", "0")
    bold.focus()
    bold.press("ArrowRight")
    expect(toolbar.get_by_role("button", name="Italic")).to_be_focused()
    toolbar.get_by_role("button", name="Italic").press("End")
    expect(help_link).to_be_focused()
    help_link.press("ArrowLeft")
    expect(toolbar.get_by_role("button", name="Redo")).to_be_focused()
    toolbar.get_by_role("button", name="Redo").press("Home")
    expect(bold).to_be_focused()
```

Press Tab to reach the toolbar, then the arrow keys to move between its items.

## Sizes and Variants

`size` is `"1"` to `"3"`, and `variant` is the panel under the items: `"surface"` (the default), `"soft"` or `"ghost"`. A button takes the `variant`, `size`, `color_scheme`, `high_contrast` and `radius` of `rx.ui.button`.

```python demo
rx.ui.flex(
    *[
        rx.ui.toolbar.root(
            rx.ui.toolbar.button("Cut"),
            rx.ui.toolbar.button("Copy"),
            rx.ui.toolbar.button("Paste", variant="soft"),
            size=size,
            variant=variant,
            aria_label=f"Clipboard {size}",
        )
        for size, variant in [("1", "surface"), ("2", "soft"), ("3", "ghost")]
    ],
    direction="column",
    align="start",
    spacing="3",
)
```

```python test
def test_ui_toolbar_sizes_and_variants(demo):
    # Cut and Copy are ghost buttons, which hug their text; Paste is soft.
    for index, (ghost, soft) in enumerate([(24, 24), (28, 32), (36, 40)]):
        toolbar = demo.get_by_role("toolbar", name=f"Clipboard {index + 1}")
        expect(toolbar.get_by_role("button")).to_have_text(["Cut", "Copy", "Paste"])
        expect(toolbar.get_by_role("button", name="Cut")).to_have_js_property(
            "offsetHeight", ghost
        )
        expect(toolbar.get_by_role("button", name="Paste")).to_have_js_property(
            "offsetHeight", soft
        )
```

## Fields and State

`rx.ui.toolbar.input` takes the props of an input: bind it to state with `value` and `on_change`. A button runs its `on_click`.

```python demo exec
class UIToolbarState(rx.State):
    query: str = ""
    zoom: int = 100

    @rx.event
    def set_query(self, query: str):
        self.query = query

    @rx.event
    def change_zoom(self, by: int):
        self.zoom = max(10, self.zoom + by)


def ui_toolbar_state():
    return rx.ui.flex(
        rx.ui.toolbar.root(
            rx.ui.toolbar.button(
                "−", on_click=UIToolbarState.change_zoom(-10), aria_label="Zoom out"
            ),
            rx.ui.toolbar.button(
                "+", on_click=UIToolbarState.change_zoom(10), aria_label="Zoom in"
            ),
            rx.ui.toolbar.separator(),
            rx.ui.toolbar.input(
                placeholder="Find",
                value=UIToolbarState.query,
                on_change=UIToolbarState.set_query,
                aria_label="Find",
            ),
            aria_label="View",
        ),
        rx.ui.text("Zoom: ", UIToolbarState.zoom, "%. Finding: ", UIToolbarState.query),
        direction="column",
        align="start",
        spacing="3",
    )
```

```python test
def test_ui_toolbar_buttons_and_field_bound_to_state(demo):
    toolbar = demo.get_by_role("toolbar", name="View")
    status = demo.get_by_role("paragraph")
    expect(status).to_have_text("Zoom: 100%. Finding:")
    toolbar.get_by_role("button", name="Zoom in").click()
    expect(status).to_have_text("Zoom: 110%. Finding:")
    toolbar.get_by_role("button", name="Zoom out").click()
    toolbar.get_by_role("button", name="Zoom out").click()
    expect(status).to_have_text("Zoom: 90%. Finding:")
    find = toolbar.get_by_role("textbox", name="Find")
    find.fill("needle")
    expect(status).to_have_text("Zoom: 90%. Finding: needle")
    find.press("End")
    find.press("ArrowLeft")
    expect(find).to_be_focused()
    expect(find).to_have_js_property("selectionStart", 5)
    find.press("Home")
    find.press("ArrowLeft")
    expect(toolbar.get_by_role("button", name="Zoom in")).to_be_focused()
```

```python test
@pytest.mark.xfail(
    strict=True,
    raises=KnownDemoError,
    reason="rx.ui.toolbar.input bound to state with value and on_change is a plain"
    " controlled input, not debounced as rx.ui.text_field is: until the state"
    " update for a key arrives, the field returns to the state's value, so the"
    " keys typed meanwhile are lost",
)
def test_ui_toolbar_field_keeps_keys_typed_while_state_catches_up(demo, page):
    # Hold the backend's updates of the demo's state until every key is typed.
    hold = {"on": False}
    held = []
    sockets = []

    def route(ws):
        server = ws.connect_to_server()
        sockets.append(ws)

        def from_server(message):
            if hold["on"] and "ui_toolbar_state" in str(message):
                held.append(message)
            else:
                ws.send(message)

        server.on_message(from_server)

    page.route_web_socket(re.compile("/_event"), route)
    page.reload()
    page.wait_for_function("() => window.__docsDemoHydrated === true")
    find = demo.get_by_role("textbox", name="Find")
    status = demo.get_by_role("paragraph")
    expect(status).to_have_text("Zoom: 100%. Finding:")
    hold["on"] = True
    find.press_sequentially("new")
    while not held:
        page.wait_for_timeout(50)
    page.wait_for_timeout(500)
    hold["on"] = False
    while held:
        sockets[-1].send(held.pop(0))
    try:
        expect(status).to_have_text("Zoom: 100%. Finding: new")
    except AssertionError:
        typed = iter("new")
        value = find.input_value()
        if len(value) < len("new") and all(char in typed for char in value):
            raise KnownDemoError(f"Typed 'new', the field kept {value!r}") from None
        raise
    expect(find).to_have_value("new")
```

## Disabled Items

A disabled button, group or toolbar stays reachable with the arrow keys and says `aria-disabled`, so a tooltip can say why. `focusable_when_disabled=False` skips a disabled item instead.

```python demo
rx.ui.toolbar.root(
    rx.ui.toolbar.button("Save"),
    rx.ui.toolbar.button("Publish", disabled=True),
    rx.ui.toolbar.button("Delete", disabled=True, focusable_when_disabled=False),
    aria_label="Document",
)
```

```python test
def test_ui_toolbar_disabled_items(demo):
    toolbar = demo.get_by_role("toolbar", name="Document")
    save = toolbar.get_by_role("button", name="Save")
    publish = toolbar.get_by_role("button", name="Publish")
    delete = toolbar.get_by_role("button", name="Delete")
    expect(save).to_be_enabled()
    expect(publish).to_have_attribute("aria-disabled", "true")
    expect(delete).to_have_attribute("disabled", "")
    save.focus()
    save.press("ArrowRight")
    expect(publish).to_be_focused()
    publish.press("End")
    expect(publish).to_be_focused()
```

## Vertical

```python demo
rx.ui.toolbar.root(
    rx.ui.toolbar.button("Select"),
    rx.ui.toolbar.button("Draw"),
    rx.ui.toolbar.separator(),
    rx.ui.toolbar.button("Erase"),
    orientation="vertical",
    aria_label="Tools",
)
```

```python test
def test_ui_toolbar_vertical(demo):
    toolbar = demo.get_by_role("toolbar", name="Tools")
    expect(toolbar).to_have_attribute("aria-orientation", "vertical")
    expect(toolbar.get_by_role("button")).to_have_text(["Select", "Draw", "Erase"])
    expect(toolbar.get_by_role("separator")).to_have_attribute("aria-orientation", "horizontal")
    select = toolbar.get_by_role("button", name="Select")
    select.focus()
    select.press("ArrowRight")
    expect(select).to_be_focused()
    select.press("ArrowDown")
    expect(toolbar.get_by_role("button", name="Draw")).to_be_focused()
    toolbar.get_by_role("button", name="Draw").press("ArrowDown")
    expect(toolbar.get_by_role("button", name="Erase")).to_be_focused()
```

## Props

| Prop | On | Type | Does |
| --- | --- | --- | --- |
| `orientation` | root | `"horizontal"`, `"vertical"` | Which arrow keys move between items. |
| `loop` | root | `bool` | Whether the arrow keys wrap from the last item to the first. |
| `disabled` | root, group, button, input | `bool` | Stops the items from being used; they stay focusable with `aria-disabled`. |
| `size` | root | `"1"` - `"3"` | The size of the toolbar, and of the items not given one. |
| `variant` | root | `"surface"`, `"soft"`, `"ghost"` | The panel under the items. |
| `focusable_when_disabled` | button, input | `bool` | Whether a disabled item stays reachable with the arrow keys. |
| `variant`, `size`, `color_scheme`, `high_contrast`, `radius` | button, link | as `rx.ui.button` | The look of the item. |
| `as_child` | button, link | `bool` | Render as the only child, such as an `rx.link`. |

The toolbar has no events of its own: its items take the events of their elements, such as `on_click` and `on_change`.

## Styling

Each part keeps UI SDK's `data-slot` (`toolbar`, `toolbar-button`, `toolbar-link`, `toolbar-input`, `toolbar-group`, `toolbar-separator`) and its state attributes: `data-orientation`, and `data-disabled` on a disabled item.

```python demo
rx.ui.toolbar.root(
    rx.ui.toolbar.button("Draft"),
    rx.ui.toolbar.button("Review"),
    aria_label="Status",
    style={"border_radius": "9999px", "padding": "4px 8px"},
)
```

```python test
def test_ui_toolbar_style_on_root(demo):
    toolbar = demo.get_by_role("toolbar", name="Status")
    expect(toolbar.get_by_role("button")).to_have_text(["Draft", "Review"])
    expect(toolbar).to_have_css("border-radius", "9999px")
    expect(toolbar).to_have_css("padding", "4px 8px")
```
