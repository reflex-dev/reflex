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

```python test
def test_ui_tree_select_and_expand(demo, page):
    tree = demo.get_by_role("tree", name="Files")
    labels = tree.locator('[data-slot="tree-label"]')
    expect(labels).to_have_text(["app", "page.py", "state.py", "assets", "rxconfig.py"])
    selected = demo.locator("p")
    expect(selected).to_have_text("Selected: app/page.py")
    expect(tree.locator('[aria-selected="true"]')).to_have_count(1)
    tree.get_by_text("state.py", exact=True).click()
    expect(selected).to_have_text("Selected: app/state.py")
    # Up moves to the row above.
    page.keyboard.press("ArrowUp")
    expect(tree.get_by_role("treeitem").nth(1)).to_be_focused()
    tree.get_by_text("assets", exact=True).click()
    expect(selected).to_have_text("Selected: assets")
    expect(labels).to_have_text([
        "app",
        "page.py",
        "state.py",
        "assets",
        "logo.svg",
        "rxconfig.py",
    ])
    expect(tree.get_by_role("treeitem").nth(3)).to_have_attribute(
        "aria-expanded", "true"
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

```python test
def test_ui_tree_check_and_load_children(demo):
    tree = demo.get_by_role("tree", name="Files")
    labels = tree.locator('[data-slot="tree-label"]')
    expect(labels).to_have_text(["docs", "remote (loads)"])
    checked = demo.locator("p")
    expect(checked).to_have_text("Checked: ")
    items = tree.get_by_role("treeitem")
    items.first.locator('[data-slot="tree-checkbox"]').click()
    expect(items.first).to_have_attribute("aria-checked", "true")
    # Checking a branch checks what is in it, and reports its leaves.
    expect(checked).to_have_text("Checked: docs/intro.md")
    tree.get_by_text("remote (loads)", exact=True).click()
    expect(labels).to_have_text(["docs", "remote (loads)", "a.md", "b.md"])
    expect(items.nth(1)).to_have_attribute("aria-expanded", "true")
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

```python test
def test_ui_tree_composed_parts(demo):
    tree = demo.get_by_role("tree", name="Docs")
    expect(tree.locator('[data-slot="tree-label"]')).to_have_text([
        "Guides",
        "Getting started",
        "Reflex",
    ])
    items = tree.get_by_role("treeitem")
    expect(items.first).to_have_attribute("aria-expanded", "true")
    expect(tree.locator('[aria-current="page"]')).to_have_count(1)
    expect(items.nth(1)).to_have_attribute("aria-current", "page")
    expect(tree.get_by_role("link", name="Reflex")).to_have_attribute(
        "href", "https://reflex.dev"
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
