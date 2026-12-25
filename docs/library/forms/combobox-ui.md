---
components:
  - rx.ui.combobox
  - rx.ui.combobox.root
  - rx.ui.combobox.label
  - rx.ui.combobox.control
  - rx.ui.combobox.input
  - rx.ui.combobox.trigger
  - rx.ui.combobox.clear
  - rx.ui.combobox.chips
  - rx.ui.combobox.value
  - rx.ui.combobox.chip
  - rx.ui.combobox.chip_remove
  - rx.ui.combobox.chips_overflow
  - rx.ui.combobox.value_icon
  - rx.ui.combobox.content
  - rx.ui.combobox.arrow
  - rx.ui.combobox.status
  - rx.ui.combobox.empty
  - rx.ui.combobox.list
  - rx.ui.combobox.select_all
  - rx.ui.combobox.group
  - rx.ui.combobox.group_label
  - rx.ui.combobox.item
  - rx.ui.combobox.item_icon
  - rx.ui.combobox.item_text
  - rx.ui.combobox.item_indicator
  - rx.ui.combobox.separator
  - rx.ui.combobox.create_option
---
```python exec
import reflex as rx
```

# Combobox

`rx.ui.combobox` lets the user search a list of options and choose one, or several with `multiple`. Typing only filters the list: the value is always an option. Its parts are the ones of UI SDK's combobox. UI SDK handles the keys, the focus, the ARIA attributes and the form value, and the look is Radix Themes', compiled at build time. Radix Themes has no combobox, so there is no **rx** tab. [rx.ui](/rx-ui/overview/) covers installing the package.

Use [Autocomplete](/library/forms/autocomplete/) when any text is a valid value, and [Select](/library/forms/select/ui/) when there are few options and no need to search.

## Basic Example

```python demo exec
class UIComboboxState(rx.State):
    fruit: str = ""

    @rx.event
    def set_fruit(self, value: str | None):
        self.fruit = value or ""


def ui_combobox_example():
    return rx.ui.flex(
        rx.ui.combobox(
            ["Apple", "Apricot", "Banana", "Cherry", "Grape", "Mango"],
            label="Fruit",
            placeholder="Pick a fruit",
            value=UIComboboxState.fruit,
            on_value_change=UIComboboxState.set_fruit,
        ),
        rx.ui.badge(rx.cond(UIComboboxState.fruit, UIComboboxState.fruit, "None")),
        direction="column",
        spacing="3",
        max_width="300px",
    )
```

```python test
def test_ui_combobox_chooses_option(demo, page):
    field = demo.get_by_role("combobox", name="Fruit")
    badge = demo.locator("span").last
    expect(badge).to_have_text("None")
    field.fill("ap")
    expect(page.get_by_role("option")).to_have_text(["Apple", "Apricot", "Grape"])
    field.press("ArrowDown")
    field.press("ArrowDown")
    field.press("Enter")
    expect(badge).to_have_text("Apricot")
    expect(field).to_have_value("Apricot")
    expect(field).to_be_focused()
    # Typing only filters; Escape brings back the chosen label.
    field.fill("man")
    expect(page.get_by_role("option")).to_have_text(["Mango"])
    field.press("Escape")
    expect(field).to_have_value("Apricot")
    expect(badge).to_have_text("Apricot")
```

Type "ap", press Down Arrow to move the highlight, then Enter to choose. The focus stays in the input. Each option marks the part the text matched. Escape closes the list and brings back the label of the chosen option.

An option is a string, or a dict with a `value`, a `label` and maybe `keywords` (more words the search matches) and `disabled`. The options can also be a list in state.

## Several Values

With `multiple=True` the value is a list. The field shows a chip for each value, the list stays open while options toggle, and Backspace in an empty input removes the last chip.

```python demo exec
class UIComboboxTagsState(rx.State):
    tags: list[str] = ["bug"]

    @rx.event
    def set_tags(self, value: list[str]):
        self.tags = value


def ui_combobox_tags_example():
    return rx.ui.combobox(
        [
            {"value": "bug", "label": "Bug"},
            {"value": "feature", "label": "Feature"},
            {"value": "docs", "label": "Documentation", "keywords": ["readme"]},
            {"value": "wontfix", "label": "Won't fix", "disabled": True},
        ],
        label="Labels",
        multiple=True,
        value=UIComboboxTagsState.tags,
        on_value_change=UIComboboxTagsState.set_tags,
        max_width="300px",
    )
```

```python test
def test_ui_combobox_multiple_values(demo, page):
    field = demo.get_by_role("combobox", name="Labels")
    chips = demo.get_by_role("button", name=re.compile("^Remove "))
    expect(chips).to_have_count(1)
    expect(demo.get_by_role("button", name="Remove Bug")).to_be_visible()
    field.click()
    field.fill("readme")
    expect(page.get_by_role("option")).to_have_text(["Documentation"])
    page.get_by_role("option", name="Documentation").click()
    expect(demo.get_by_role("button", name="Remove Documentation")).to_be_visible()
    expect(chips).to_have_count(2)
    field.fill("")
    expect(page.get_by_role("option", name="Won't fix")).to_have_attribute(
        "aria-disabled", "true"
    )
    page.get_by_role("option", name="Feature").click()
    expect(chips).to_have_count(3)
    # Backspace in the empty input removes the last chip.
    field.press("Backspace")
    expect(chips).to_have_count(2)
    expect(demo.get_by_role("button", name="Remove Feature")).to_have_count(0)
    demo.get_by_role("button", name="Remove Bug").click()
    expect(chips).to_have_count(1)
    expect(demo.get_by_role("button", name="Remove Documentation")).to_be_visible()
```

## Composing the Parts

`rx.ui.combobox(...)` builds the parts below. Compose them yourself for groups, icons, a status line or an option that creates an item:

```python demo
rx.ui.combobox.root(
    rx.ui.combobox.label("Framework"),
    rx.ui.combobox.control(
        rx.ui.combobox.input(placeholder="Search frameworks"),
        rx.ui.combobox.clear(),
        rx.ui.combobox.trigger(),
    ),
    rx.ui.combobox.content(
        rx.ui.combobox.empty("No frameworks found."),
        rx.ui.combobox.list(
            rx.ui.combobox.group(
                rx.ui.combobox.group_label("Python"),
                rx.ui.combobox.item(
                    rx.ui.combobox.item_icon(rx.icon("zap")),
                    rx.ui.combobox.item_text(),
                    value="reflex",
                    label="Reflex",
                ),
                rx.ui.combobox.item("Django", value="django"),
            ),
            rx.ui.combobox.separator(),
            rx.ui.combobox.group(
                rx.ui.combobox.group_label("JavaScript"),
                rx.ui.combobox.item("Next.js", value="next"),
                rx.ui.combobox.item("Remix", value="remix", disabled=True),
            ),
        ),
    ),
    default_value="reflex",
    max_width="300px",
)
```

```python test
def test_ui_combobox_composed_parts(demo, page):
    field = demo.get_by_role("combobox", name="Framework")
    expect(field).to_have_value("Reflex")
    demo.get_by_role("button", name="Show options").click()
    expect(
        page.get_by_role("group", name="Python").get_by_role("option")
    ).to_have_text(["Reflex", "Django"])
    expect(
        page.get_by_role("group", name="JavaScript").get_by_role("option")
    ).to_have_text(["Next.js", "Remix"])
    expect(page.get_by_role("option", name="Reflex")).to_have_attribute(
        "aria-selected", "true"
    )
    expect(page.get_by_role("option", name="Remix")).to_have_attribute(
        "aria-disabled", "true"
    )
    page.get_by_role("option", name="Django").click()
    expect(field).to_have_value("Django")
    field.fill("svelte")
    expect(page.get_by_text("No frameworks found.", exact=True)).to_be_visible()
    field.press("Escape")
    expect(field).to_have_value("Django")
    demo.get_by_role("button", name="Clear").click()
    expect(field).to_have_value("")
```

The anatomy, one part per export of UI SDK:

```text
rx.ui.combobox.root               no element: its parts take its size, variant, color and radius
├── label
├── control                       the box of the field (rx.ui's own): input, value_icon, clear, trigger
│   or chips                      the box of a field of several values
│      ├── value                  no element: renders a function of the selected value, a chip for each
│      │   └── chip ─ chip_remove
│      └── chips_overflow         collapses the chips to one line, and counts the hidden ones
└── content                       the popup, placed against the input
    ├── arrow, status, empty
    └── list
        ├── select_all, create_option
        ├── group ─ group_label
        ├── item ─ item_indicator, item_icon, item_text
        └── separator
```

An item holds the check of a selected option unless you give it its own `item_indicator`. `trigger`, `clear` and `chip_remove` show an icon, and have an accessible name, when they have no children.

## Parts Rendered from Their State

UI SDK renders some parts from their state. Give such a part a function as its only child. The function takes the state as an object Var and returns what to show: `status` (`loading`, `count`), `empty` (`query`), `value` (`value`, `labels`, `label`), `chip` (`label`), `create_option` (`query`, `pending`), `list` (`items`) and `item_text` (`segments`). Render a list inside one with `.map` and give each element a `key`:

```python
rx.ui.combobox.status(
    lambda state: rx.cond(
        state["loading"], "Searching…", state["count"].to_string() + " results"
    )
)
rx.ui.combobox.chips(
    rx.ui.combobox.value(
        lambda state: (
            state["value"]
            .to(list[str])
            .map(lambda value: rx.ui.combobox.chip(value=value, key=value))
        )
    ),
    rx.ui.combobox.input(),
)
rx.ui.combobox.create_option(
    lambda state: rx.text("Create “", state["query"], "”"),
    on_create=State.add_label,
)
```

## Loading Options as the User Types

Give the combobox the options of [`rx.ui.async_options`](/library/forms/async-options/), from an API route of your app or from state, in place of its list:

```python
rx.ui.combobox(rx.ui.async_options("/api/movies", debounce=300), label="Movie")
```

## Events

Every change event passes the new value first. A handler that takes a second argument also gets the details of the change, an `rx.ui.ChangeDetails` dict with its `reason` and its `source` (`"keyboard"`, `"mouse"`, `"touch"`, `"programmatic"`, or `"agent"` for a step of the agent bridge):

```python
class State(rx.State):
    fruit: str = ""

    @rx.event
    def set_fruit(self, value: str | None, details: rx.ui.ChangeDetails):
        if details["reason"] != "clear-press":
            self.fruit = value or ""
```

A value bound to state shows what the combobox last reported until the state sends it back, so a fast change is not lost. When the text (`query`) is bound to state, the combobox is controlled by the text, which changes at each key.

| Event | Passes |
| --- | --- |
| `on_value_change` | the value (`str`, `list[str]` with `multiple`, or `None`), then the details, whose `reason` is one of `"item-press"`, `"clear-press"`, `"remove-press"`, `"input-change"`, `"reset"` |
| `on_query_change` | the text of the input, then the details |
| `on_open_change` | whether the list is open, then the details, whose `reason` is one of `"trigger-press"`, `"input-change"`, `"escape-key"`, `"outside-press"`, `"focus-out"` |
| `on_open_change_complete` | whether the list is open, once it has finished animating |
| `on_highlight` | the highlighted value or `None`, then its row |
| `on_load_more` | nothing: the last option was reached |
| `on_dismiss_attempt` | the dismissal `dismissible=False` refused |
| `create_option`'s `on_create` | the text |

## Styling

`size`, `variant` and `color_scheme` on the root style the whole combobox, like a text field next to `rx.ui.button`. Each part keeps UI SDK's `data-slot`, such as `combobox-item`, and its state attributes, so a custom style or a stylesheet can target them: `data-open` on the input and the trigger, `data-highlighted`, `data-selected` and `data-disabled` on an item, `data-side` on the content, `data-matched` on an item's text and `data-empty` on the empty message.
