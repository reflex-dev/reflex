```python exec
import reflex as rx
```

# Foreach

The `rx.foreach` component takes an iterable (list, tuple, or dict) and a function that renders each item in the list.
This is useful for dynamically rendering a list of items defined in a state.

```md alert warning
# Use `rx.foreach` for state vars; use Python list or dict comprehensions for constants.
```

```python demo exec
class ForeachState(rx.State):
    colors: list[str] = [
        "#CE2C31",
        "#008573",
        "#3E63DD",
        "#AD5700",
        "#CC4E00",
        "#8E4EC6",
    ]


def color_swatch(label: rx.Var[str | int], color: rx.Var[str]):
    return rx.box(
        rx.text(label, color="white", weight="medium"),
        bg=color,
        padding_y="0.5em",
        padding_x="0.75em",
        min_width="5.5em",
        text_align="center",
        border_radius="0.375rem",
        border="1px solid rgba(0, 0, 0, 0.12)",
        box_shadow="0 1px 2px rgba(0, 0, 0, 0.10)",
    )


def colored_box(color: rx.Var[str]):
    return color_swatch(color, color)


def foreach_example():
    return rx.grid(
        rx.foreach(ForeachState.colors, colored_box),
        columns="2",
    )
```

```python test
def test_foreach_renders_each_color(demo):
    labels = demo.locator(".rt-Text")
    colors = ["#CE2C31", "#008573", "#3E63DD", "#AD5700", "#CC4E00", "#8E4EC6"]
    expect(labels).to_have_text(colors)
    expect(labels.first.locator("..")).to_have_css(
        "background-color", "rgb(206, 44, 49)"
    )
    expect(labels.last.locator("..")).to_have_css(
        "background-color", "rgb(142, 78, 198)"
    )
```

The function can also take an index as a second argument.

```python demo exec
def colored_box_index(color: rx.Var[str], index: rx.Var[int]):
    return color_swatch(index, color)


def foreach_example_index():
    return rx.grid(
        rx.foreach(
            ForeachState.colors, lambda color, index: colored_box_index(color, index)
        ),
        columns="2",
    )
```

```python test
def test_foreach_with_index(demo):
    labels = demo.locator(".rt-Text")
    expect(labels).to_have_text(["0", "1", "2", "3", "4", "5"])
    expect(labels.first.locator("..")).to_have_css(
        "background-color", "rgb(206, 44, 49)"
    )
```

Nested foreach components can be used to render nested lists.

When indexing into a nested list, it's important to declare the list's type as Reflex requires it for type checking.
This ensures that any potential frontend JS errors are caught before the user can encounter them.

```python demo exec
class NestedForeachState(rx.State):
    numbers: list[list[str]] = [["1", "2", "3"], ["4", "5", "6"], ["7", "8", "9"]]


def display_row(row: rx.Var[list[str]]):
    return rx.hstack(
        rx.foreach(
            row,
            lambda item: rx.box(
                item,
                border=f"1px solid {rx.color('gray', 7)}",
                padding="0.5em",
            ),
        ),
    )


def nested_foreach_example():
    return rx.vstack(rx.foreach(NestedForeachState.numbers, display_row))
```

```python test
def test_foreach_nested_lists(demo):
    rows = demo.locator(".rt-Flex.rt-r-fd-row")
    expect(rows).to_have_count(3)
    for i, row in enumerate([["1", "2", "3"], ["4", "5", "6"], ["7", "8", "9"]]):
        expect(rows.nth(i).locator("> div")).to_have_text(row)
```

Below is a more complex example of foreach within a todo list.

```python demo exec
from dataclasses import dataclass, field
from uuid import UUID, uuid4


@dataclass
class TodoItem:
    text: str
    id: UUID = field(default_factory=uuid4)


class ListState(rx.State):
    items: list[TodoItem] = [
        TodoItem(text="Write Code"),
        TodoItem(text="Sleep"),
        TodoItem(text="Have Fun"),
    ]
    new_item: str = ""

    @rx.event
    def set_new_item(self, new_item: str):
        self.new_item = new_item

    @rx.event
    def add_item(self):
        self.items += [TodoItem(text=self.new_item)]

    @rx.event
    def finish_item(self, item_id: UUID):
        self.items = [item for item in self.items if item.id != item_id]


def get_item(item: rx.Var[TodoItem]):
    return rx.list.item(
        rx.hstack(
            rx.button(
                "Done",
                on_click=lambda: ListState.finish_item(item.id),
                size="1",
                variant="soft",
            ),
            rx.text(item.text, font_size="1.25em"),
        ),
        key=item.id,
    )


def todo_example():
    return rx.vstack(
        rx.heading("Todos", as_="h2"),
        rx.input(
            on_blur=ListState.set_new_item,
            placeholder="Add a todo...",
            bg=rx.color("gray", 2),
        ),
        rx.button("Add", on_click=ListState.add_item),
        rx.divider(),
        rx.list.ordered(
            rx.foreach(
                ListState.items,
                get_item,
            ),
        ),
        bg=rx.color("gray", 3),
        color=rx.color("gray", 12),
        padding="1em",
        border_radius="0.5em",
        shadow="lg",
    )
```

```python test
def test_foreach_todo_list(demo):
    expect(demo.get_by_role("heading")).to_have_text("Todos")
    items = demo.get_by_role("listitem")
    expect(items.locator("p")).to_have_text(["Write Code", "Sleep", "Have Fun"])
    demo.get_by_placeholder("Add a todo...").fill("Learn Reflex")
    demo.get_by_role("button", name="Add").click()
    expect(items.locator("p")).to_have_text([
        "Write Code",
        "Sleep",
        "Have Fun",
        "Learn Reflex",
    ])
    items.filter(has_text="Sleep").get_by_role("button", name="Done").click()
    expect(items.locator("p")).to_have_text(["Write Code", "Have Fun", "Learn Reflex"])
```

## Keys

By default, `rx.foreach` keys each rendered item by its index, so React matches the rendered components to items by position.
When the list changes, a component keeps its position, not its item: after the first of three items is removed, React unmounts the component at the last position.
This matters when an item has lifecycle events (`on_mount`, `on_unmount`), hooks of its own, or per-row state such as an uncontrolled input or `rx.client_state`.
An `on_unmount=State.removed(item)` in an unkeyed loop reports the last item, not the removed one.

Set `key` on the component that the render function returns to a value that is unique and stable for each item, such as `key=item` for a list of distinct strings or `key=item.id` as in the todo example above.
Reflex warns at compile time when an item keyed by its index has lifecycle events or hooks.

A stable key also makes insertions and removals cheaper in long lists.
Items that did not change are not rendered again, but an item keyed by its index is when its position changes.
Every item is still rendered again when another var the loop reads changes, and a loop inside another one renders all of its items when the outer item changes.

## Dictionaries

Items in a dictionary are passed to the render function as key-value pairs.
When iterating over a dict, keys are coerced to strings in the `foreach` callback, even when the Python dictionary uses another key type.

The browser lists keys that are JavaScript array indices first, in ascending order, followed by other keys in insertion order.
To preserve insertion order, build a list of pairs in Python with `list(color_chart.items())` and store it in state.

```python demo exec
class SimpleDictForeachState(rx.State):
    color_chart: dict[int, str] = {3: "#008573", 1: "#3E63DD", 2: "#CE2C31"}


def display_color(color: rx.Var[tuple[str, str]]):
    # color is presented as a key-value pair such as ("1", "#3E63DD").
    return color_swatch(color[0], color[1])


def foreach_dict_example():
    return rx.grid(
        rx.foreach(SimpleDictForeachState.color_chart, display_color), columns="2"
    )
```

```python test
def test_foreach_dict(demo):
    labels = demo.locator(".rt-Text")
    expect(labels).to_have_text(["1", "2", "3"])
    for i, rgb in enumerate([
        "rgb(62, 99, 221)",
        "rgb(206, 44, 49)",
        "rgb(0, 133, 115)",
    ]):
        expect(labels.nth(i).locator("..")).to_have_css("background-color", rgb)
```

Now let's show a more complex example with dicts using the color example.
This example groups related hex colors in a dictionary and renders both the keys and values as swatches:

```python demo exec
class ComplexDictForeachState(rx.State):
    color_chart: dict[str, list[str]] = {
        "#8E4EC6": ["#CE2C31", "#3E63DD"],
        "#CC4E00": ["#AD5700", "#CE2C31"],
        "#008573": ["#3E63DD", "#AD5700"],
    }


def display_colors(color: rx.Var[tuple[str, list[str]]]):
    return rx.vstack(
        color_swatch(color[0], color[0]),
        rx.hstack(
            rx.foreach(
                color[1],
                lambda x: color_swatch(x, x),
            )
        ),
        align="center",
        spacing="2",
    )


def foreach_complex_dict_example():
    return rx.grid(
        rx.foreach(ComplexDictForeachState.color_chart, display_colors),
        columns="3",
        spacing="4",
    )
```

```python test
def test_foreach_complex_dict(demo):
    expect(demo.locator(".rt-Text")).to_have_text([
        "#8E4EC6",
        "#CE2C31",
        "#3E63DD",
        "#CC4E00",
        "#AD5700",
        "#CE2C31",
        "#008573",
        "#3E63DD",
        "#AD5700",
    ])
```

## API Reference

### `rx.foreach`

```python
rx.foreach(iterable, render_fn)
```

- `iterable`: A state var or iterable to render. Lists, tuples, sets, strings, and dicts are supported; dicts are passed to `render_fn` as key-value tuples with string keys.
- `render_fn`: A function that returns a component for each item. It receives the item as the first `rx.Var[...]` argument and, optionally, the index as a second `rx.Var[int]` argument.
