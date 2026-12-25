---
components:
  - rx.ui.toggle.root
  - rx.ui.toggle.icon
  - rx.ui.toggle_group.root
  - rx.ui.toggle_group.item
---
```python exec
import reflex as rx
```

# Toggle

`rx.ui.toggle` is a button that stays pressed until it is pressed again, and `rx.ui.toggle_group` a row of them that share one value. They render the parts of UI SDK's toggle: a native `button` that says whether it is pressed with `aria-pressed`, and a group that is one tab stop, whose arrow keys move between its toggles. Their styles are compiled at build time; [rx.ui](/rx-ui/overview/) covers installing the package.

A toggle at rest is gray, and pressed it takes the accent color. It never submits a form: use a checkbox or a radio group for a value a form sends.

## Basic Example

```python demo
rx.ui.toggle("Pin", default_pressed=True)
```

```python test
def test_ui_toggle_stays_pressed_until_pressed_again(demo):
    pin = demo.get_by_role("button", name="Pin")
    expect(pin).to_have_attribute("aria-pressed", "true")
    pin.click()
    expect(pin).to_have_attribute("aria-pressed", "false")
    expect(pin).not_to_have_attribute("data-pressed", "")
    pin.press("Enter")
    expect(pin).to_have_attribute("aria-pressed", "true")
```

## Bound to State

`on_pressed_change` fires with whether the toggle is now pressed. Give `pressed` to control it.

```python demo exec
class UIToggleState(rx.State):
    pinned: bool = False

    @rx.event
    def set_pinned(self, pinned: bool):
        self.pinned = pinned


def ui_toggle_state_example():
    return rx.ui.flex(
        rx.ui.toggle(
            "Pin",
            pressed=UIToggleState.pinned,
            on_pressed_change=UIToggleState.set_pinned,
        ),
        rx.ui.text("Pinned: ", rx.ui.code(UIToggleState.pinned.to_string())),
        spacing="3",
        align="center",
    )
```

```python test
def test_ui_toggle_pressed_bound_to_state(demo):
    pin = demo.get_by_role("button", name="Pin")
    pinned = demo.get_by_role("paragraph")
    expect(pin).to_have_attribute("aria-pressed", "false")
    expect(pinned).to_have_text("Pinned: false")
    pin.click()
    expect(pinned).to_have_text("Pinned: true")
    expect(pin).to_have_attribute("aria-pressed", "true")
    pin.click()
    expect(pinned).to_have_text("Pinned: false")
    expect(pin).to_have_attribute("aria-pressed", "false")
```

## Group

`rx.ui.toggle_group(items)` has a toggle for each value, which shows it. Its value is always a list of the pressed toggles' values, in their order. Without `multiple`, pressing a toggle unpresses the others; `deselectable=False` keeps one pressed once any is.

```python demo exec
class UIToggleGroupState(rx.State):
    formats: list[str] = ["bold"]

    @rx.event
    def set_formats(self, formats: list[str]):
        self.formats = formats


def ui_toggle_group_example():
    return rx.ui.flex(
        rx.ui.toggle_group(
            ["bold", "italic", "underline"],
            value=UIToggleGroupState.formats,
            on_value_change=UIToggleGroupState.set_formats,
            multiple=True,
            aria_label="Formatting",
        ),
        rx.ui.toggle_group(
            ["start", "center", "end"],
            default_value=["start"],
            deselectable=False,
            variant="surface",
            aria_label="Alignment",
        ),
        rx.ui.text("Formats: ", rx.ui.code(UIToggleGroupState.formats.to_string())),
        direction="column",
        spacing="3",
    )
```

```python test
def test_ui_toggle_group_multiple_and_single(demo):
    formatting = demo.get_by_role("group", name="Formatting")
    formats = demo.get_by_role("paragraph")
    expect(formatting.get_by_role("button")).to_have_text([
        "bold",
        "italic",
        "underline",
    ])
    expect(formats).to_have_text('Formats: ["bold"]')
    formatting.get_by_role("button", name="underline").click()
    expect(formats).to_have_text('Formats: ["bold","underline"]')
    formatting.get_by_role("button", name="italic").click()
    expect(formats).to_have_text('Formats: ["bold","italic","underline"]')
    formatting.get_by_role("button", name="bold").click()
    expect(formats).to_have_text('Formats: ["italic","underline"]')

    alignment = demo.get_by_role("group", name="Alignment")
    start = alignment.get_by_role("button", name="start")
    center = alignment.get_by_role("button", name="center")
    expect(start).to_have_attribute("aria-pressed", "true")
    center.click()
    expect(center).to_have_attribute("aria-pressed", "true")
    expect(start).to_have_attribute("aria-pressed", "false")
    center.click()
    expect(center).to_have_attribute("aria-pressed", "true")
```

```python test
def test_ui_toggle_group_arrow_keys_move_focus(demo):
    formatting = demo.get_by_role("group", name="Formatting")
    bold = formatting.get_by_role("button", name="bold")
    expect(bold).to_have_attribute("tabindex", "0")
    expect(formatting.get_by_role("button", name="italic")).to_have_attribute(
        "tabindex", "-1"
    )
    bold.focus()
    bold.press("ArrowRight")
    expect(formatting.get_by_role("button", name="italic")).to_be_focused()
    formatting.get_by_role("button", name="italic").press("End")
    expect(formatting.get_by_role("button", name="underline")).to_be_focused()
    formatting.get_by_role("button", name="underline").press("Space")
    expect(demo.get_by_role("paragraph")).to_have_text('Formats: ["bold","underline"]')
```

Tab enters the group on its first pressed toggle, the arrow keys move between the toggles, Home and End go to the first and the last, and Enter or Space presses one. `orientation="vertical"` lays the toggles out in a column and moves with Up and Down; `loop` lets the keys go round.

## Parts

`rx.ui.toggle_group.root` holds `rx.ui.toggle_group.item`s, each a toggle with a `value`. A toggle shows its children; `rx.ui.toggle.icon` holds an icon beside its text, hidden from screen readers, and `mirror=True` flips an icon that points a way in right-to-left text. A toggle that holds an icon alone is square, and needs an `aria_label`.

```python demo
rx.ui.toggle_group.root(
    rx.ui.toggle_group.item(
        rx.ui.toggle.icon(rx.icon("arrow-left", size=16), mirror=True),
        value="back",
        aria_label="Back",
    ),
    rx.ui.toggle_group.item(
        rx.ui.toggle.icon(rx.icon("arrow-right", size=16), mirror=True),
        value="forward",
        aria_label="Forward",
    ),
    rx.ui.toggle_group.item(
        rx.ui.toggle.icon(rx.icon("star", size=16)), "Starred", value="starred"
    ),
    aria_label="Navigation",
    variant="ghost",
)
```

```python test
def test_ui_toggle_group_composed_icon_items(demo):
    group = demo.get_by_role("group", name="Navigation")
    expect(group.get_by_role("button")).to_have_count(3)
    for name in ["Back", "Forward"]:
        icon = group.get_by_role("button", name=name).locator(
            '[data-slot="toggle-icon"]'
        )
        expect(icon).to_have_attribute("data-mirror", "")
        expect(icon).to_have_attribute("aria-hidden", "true")
    starred = group.get_by_role("button", name="Starred")
    expect(starred).to_have_text("Starred")
    expect(starred.locator('[data-slot="toggle-icon"]')).not_to_have_attribute(
        "data-mirror", ""
    )
    starred.click()
    expect(starred).to_have_attribute("aria-pressed", "true")
    group.get_by_role("button", name="Back").click()
    expect(group.get_by_role("button", name="Back")).to_have_attribute(
        "aria-pressed", "true"
    )
    expect(starred).to_have_attribute("aria-pressed", "false")
```

## Sizes, Variants and Colors

`size` is `"1"`, `"2"` or `"3"`, and `variant` is `"soft"` (the default), `"surface"`, `"outline"` or `"ghost"`. A group gives its toggles its size, variant and `high_contrast`, unless a toggle has its own. `color_scheme` is the color of a pressed toggle, and `radius` its corners.

```python demo
rx.ui.flex(
    rx.ui.toggle("Soft", default_pressed=True, size="1"),
    rx.ui.toggle("Surface", default_pressed=True, variant="surface"),
    rx.ui.toggle(
        "Outline", default_pressed=True, variant="outline", color_scheme="green"
    ),
    rx.ui.toggle(
        "Ghost", default_pressed=True, variant="ghost", size="3", radius="full"
    ),
    spacing="3",
    align="center",
)
```

```python test
def test_ui_toggle_sizes_variants_and_colors(demo):
    toggles = demo.get_by_role("button")
    expect(toggles).to_have_text(["Soft", "Surface", "Outline", "Ghost"])
    for index in range(4):
        expect(toggles.nth(index)).to_have_attribute("aria-pressed", "true")
    for index, height in enumerate(["24px", "32px", "32px", "40px"]):
        expect(toggles.nth(index)).to_have_css("height", height)
    expect(toggles.last).to_have_css("border-radius", "9999px")
```

## Disabled

`disabled` stops presses. A toggle alone leaves the tab order, unless `focusable_when_disabled` keeps it there with `aria-disabled`; the toggles of a disabled group stay focusable, so the group keeps its tab stop.

```python demo
rx.ui.flex(
    rx.ui.toggle("Disabled", disabled=True),
    rx.ui.toggle("Focusable", disabled=True, focusable_when_disabled=True),
    rx.ui.toggle_group(["a", "b"], disabled=True, aria_label="Disabled group"),
    spacing="3",
)
```

```python test
def test_ui_toggle_disabled(demo):
    disabled = demo.get_by_role("button", name="Disabled")
    expect(disabled).to_be_disabled()
    expect(disabled).to_have_attribute("disabled", "")
    focusable = demo.get_by_role("button", name="Focusable")
    expect(focusable).to_have_attribute("aria-disabled", "true")
    focusable.focus()
    expect(focusable).to_be_focused()
    focusable.press("Space")
    expect(focusable).to_have_attribute("aria-pressed", "false")
    group = demo.get_by_role("group", name="Disabled group")
    expect(group.get_by_role("button")).to_have_text(["a", "b"])
    first = group.get_by_role("button", name="a")
    expect(first).to_have_attribute("aria-disabled", "true")
    expect(first).to_have_attribute("tabindex", "0")
    first.focus()
    expect(first).to_be_focused()
    first.press("Enter")
    expect(first).to_have_attribute("aria-pressed", "false")
```

## Styling

Every part has UI SDK's `data-slot`: `toggle`, `toggle-icon` and `toggle-group`. A toggle has `data-pressed` while pressed, `data-disabled` while disabled, `data-has-icon` when it holds an icon, and in a group the group's `data-orientation`; a group has `data-has-icons` while any toggle holds one. A `class_name` or a `style` lands on the button, or on the group's element.

## Props

`rx.ui.toggle.root`, which `rx.ui.toggle` and `rx.ui.toggle_group.item` create:

| Prop | Type | Description |
| --- | --- | --- |
| `pressed` | `bool` | Whether it is pressed, to control it. In a group, the group's value decides. |
| `default_pressed` | `bool` | Whether it is pressed at first, when it is not controlled. |
| `value` | `str` | What names it in a group. |
| `disabled` | `bool` | Stops presses. |
| `focusable_when_disabled` | `bool` | Keeps a disabled toggle in the tab order. |
| `size` | `"1" \| "2" \| "3"` | Its size. |
| `variant` | `"soft" \| "surface" \| "outline" \| "ghost"` | Its look. |
| `color_scheme` | accent color | Its color while pressed. |
| `high_contrast` | `bool` | Darker text while pressed. |
| `radius` | `"none" \| "small" \| "medium" \| "large" \| "full"` | Its corners. |
| `on_pressed_change` | `bool` | Fired when a press changes it, with whether it is pressed. In a group, before the group's `on_value_change`. |

`rx.ui.toggle_group.root`, which `rx.ui.toggle_group(items)` creates:

| Prop | Type | Description |
| --- | --- | --- |
| `value` | `list[str]` | The pressed toggles' values, to control it. |
| `default_value` | `list[str]` | The toggles pressed at first. |
| `multiple` | `bool` | Whether several toggles can be pressed at once. |
| `deselectable` | `bool` | Whether the pressed toggle can be unpressed when only one may be. |
| `disabled` | `bool` | Stops every toggle; they stay focusable. |
| `orientation` | `"horizontal" \| "vertical"` | Which arrow keys move, and how the toggles are laid out. |
| `loop` | `bool` | Whether the arrow keys go round. |
| `size`, `variant`, `high_contrast` | | Given to the toggles that have none of their own. |
| `color_scheme`, `radius` | | The accent color and the corners of the toggles. |
| `on_value_change` | `list[str]` | Fired when a toggle is pressed or unpressed, with the pressed values. |

`rx.ui.toggle.icon` takes `mirror` (`bool`).
