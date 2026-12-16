---
components:
  - rx.ui.tree
  - rx.ui.tree.root
  - rx.ui.tree.item
  - rx.ui.tree.item_label
  - rx.ui.tree.item_indicator
  - rx.ui.tree.item_checkbox
  - rx.ui.tree.group
---
```python exec
import reflex as rx
```

# Tree

`rx.ui.tree` shows a hierarchy, such as files in folders or the pages of a docs sidebar, with branches that expand and collapse. UI SDK gives the tree one tab stop. The arrow keys move between the rows and open or close branches. A tree selects one item or several, can check items with their branches, and can load a branch's children the first time it opens. Its parts are the ones of UI SDK's tree, in the look of Radix Themes. Radix Themes has none, so there is no **rx** tab.

## Basic Example

```python demo exec
class UITreeState(rx.State):
    file: str = "app/page.py"

    @rx.event
    def set_file(self, value: str | None):
        self.file = value or ""


FILES = [
    {
        "value": "app",
        "label": "app",
        "children": [
            {"value": "app/page.py", "label": "page.py"},
            {"value": "app/state.py", "label": "state.py"},
        ],
    },
    {
        "value": "assets",
        "label": "assets",
        "children": [{"value": "assets/logo.svg", "label": "logo.svg"}],
    },
    {"value": "rxconfig.py", "label": "rxconfig.py"},
]


def ui_tree_example():
    return rx.ui.flex(
        rx.ui.tree(
            FILES,
            aria_label="Files",
            default_expanded=["app"],
            value=UITreeState.file,
            on_value_change=UITreeState.set_file,
        ),
        rx.ui.text("Selected: ", UITreeState.file),
        direction="column",
        spacing="3",
        max_width="260px",
    )
```

Right Arrow opens a branch or enters it, Left Arrow closes it or goes to its parent, and typing finds a row. An item is a dict with a `value`, a `label` and, for a branch, its `children`. The items can also be a list in state.

## Checkboxes and Children That Load

`checkable=True` gives each row a checkbox, separate from the selection. Pass `mode="none"` with it when the checkboxes are the only choice: the development build warns of a tree whose items are both checked and selected. Checking a branch checks everything in it. `check_strategy` says which values `on_checked_change` reports. A branch with `"children": []` has its children loaded when it first opens: `on_load_children` gets its value, and the handler adds the children to the items in state.

```python demo exec
class UITreeLoadState(rx.State):
    checked: list[str] = []
    items: list[dict] = [
        {
            "value": "docs",
            "label": "docs",
            "children": [{"value": "docs/intro.md", "label": "intro.md"}],
        },
        {"value": "remote", "label": "remote (loads)", "children": []},
    ]

    @rx.event
    def set_checked(self, value: list[str]):
        self.checked = value

    @rx.event
    def load(self, value: str):
        self.items = [
            {
                **item,
                "children": [
                    {"value": f"{value}/a.md", "label": "a.md"},
                    {"value": f"{value}/b.md", "label": "b.md"},
                ],
            }
            if item["value"] == value
            else item
            for item in self.items
        ]


def ui_tree_load_example():
    return rx.ui.flex(
        rx.ui.tree(
            UITreeLoadState.items,
            aria_label="Files",
            checkable=True,
            mode="none",
            on_checked_change=UITreeLoadState.set_checked,
            on_load_children=UITreeLoadState.load,
        ),
        rx.ui.text("Checked: ", UITreeLoadState.checked.join(", ")),
        direction="column",
        spacing="3",
        max_width="260px",
    )
```

The tree of a list in state is rendered `depth` levels deep, 6 by default.

## Composing the Parts

```python demo
rx.ui.tree.root(
    rx.ui.tree.item(
        rx.ui.tree.item_label("Guides"),
        rx.ui.tree.group(
            rx.ui.tree.item(rx.ui.tree.item_label("Getting started"), value="start"),
            rx.ui.tree.item(
                rx.ui.tree.item_label(
                    rx.el.a("Reflex", href="https://reflex.dev"), as_child=True
                ),
                value="reflex",
            ),
        ),
        value="guides",
    ),
    aria_label="Docs",
    default_expanded=["guides"],
    current="start",
    max_width="260px",
)
```

```text
rx.ui.tree.root           name it with aria_label
└── item
    ├── item_label        the row: item_indicator first, then item_checkbox and the text
    └── group             the children of a branch
        └── item ...
```

A row holds the chevron of a branch first, unless you give it its own `item_indicator`. A leaf keeps the room the chevron takes, so its text lines up with its siblings' text. `item_label(..., as_child=True)` renders the row as its child, such as a link. `current` marks the item of the current page and expands its ancestors.

## Events

| Event | Passes |
| --- | --- |
| `on_value_change` | the selected value (`str`, `list[str]` with `mode="multiple"`, or `None`), then the details |
| `on_expanded_change` | the expanded branches, then the details |
| `on_checked_change` | the checked items, then the details |
| `on_action` | the item pressed or entered, apart from selecting it, such as to open a file |
| `on_load_children` | the branch whose children to load |
| `on_highlight` | the focused item, then its row |

## Styling

`size`, `variant` (`"soft"` or `"solid"`), `color_scheme` and `high_contrast` style the rows. Each row indents by its depth, which UI SDK sets as `--tree-level`. Every part keeps UI SDK's `data-slot`, such as `tree-label`, and its state attributes: `data-selected`, `data-expanded`, `data-branch`, `data-current`, `data-loading` and `data-checked`.
