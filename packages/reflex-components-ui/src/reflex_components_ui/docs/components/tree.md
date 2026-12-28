# rx.ui.tree

A hierarchy of items whose branches expand and collapse. Name it with ``aria_label``.

Human docs, with live demos: https://reflex.dev/docs/library/data-display/tree/ui/

## Example

```python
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

## Parts

| Call | Renders | Goes inside |
| --- | --- | --- |
| `rx.ui.tree` | UI SDK's `Tree` |   |
| `rx.ui.tree.root` | UI SDK's `Tree` |   |
| `rx.ui.tree.item` | UI SDK's `TreeItem` `[data-slot="tree-item"]` |   |
| `rx.ui.tree.item_label` | UI SDK's `TreeItemLabel` `[data-slot="tree-label"]` |   |
| `rx.ui.tree.item_indicator` | UI SDK's `TreeItemIndicator` `[data-slot="tree-indicator"]` |   |
| `rx.ui.tree.item_checkbox` | UI SDK's `TreeItemCheckbox` `[data-slot="tree-checkbox"]` |   |
| `rx.ui.tree.group` | UI SDK's `TreeGroup` `[data-slot="tree-group"]` |   |

## Events

A handler takes the arguments listed, or fewer: `def set_value(self, value: str)`.

| Event | On | Handler receives | Fires |
| --- | --- | --- | --- |
| `on_value_change` | `rx.ui.tree`, `rx.ui.tree.root` | `Sequence[str] \| str`, `ChangeDetails` | Fired when the selection changes: the new value (a string, a list with `mode="multiple"`, or `None`), then why, such as `"item-press"` or `"list-navigation"`. |
| `on_expanded_change` | `rx.ui.tree`, `rx.ui.tree.root` | `list[str]`, `ChangeDetails` | Fired when branches expand or collapse: the values of the expanded branches, then why. |
| `on_checked_change` | `rx.ui.tree`, `rx.ui.tree.root` | `list[str]`, `ChangeDetails` | Fired when checkboxes change: the values of the checked items, then why. |
| `on_action` | `rx.ui.tree`, `rx.ui.tree.root` | `str` | Fired with the value of an item when it is pressed, or Enter is pressed on it, apart from selecting it, such as to open a file. |
| `on_load_children` | `rx.ui.tree`, `rx.ui.tree.root` | `str` | Fired with the value of a branch the first time it expands while it has no children: add them to the items in state. Give such a branch `branch=True`, or `children: []` in its data. |
| `on_highlight` | `rx.ui.tree`, `rx.ui.tree.root` | `str`, `int` | Fired when the keys move the focus to an item: its value, then its row among the rows that show. |

## API Reference

### rx.ui.tree

A tree of the items given, in one call.

- Renders: UI SDK's `Tree`.
- Also takes the DOM events (`on_click`, `on_focus`, `on_blur`, ...).

| Prop | Type | Description |
| --- | --- | --- |
| `size` | `Responsive["1" \| "2" \| "3"]` | The size of the rows: `"1"`, `"2"` (the default) or `"3"`. |
| `variant` | `"soft" \| "solid"` | How the selected row is marked: `"soft"` (the default) or `"solid"`, in the accent color. |
| `color_scheme` | `AccentColor` | The accent color of the selected row and of the checkboxes. |
| `radius` | `"full" \| "large" \| "medium" \| "none" \| "small"` | The radius of the corners of the rows. |
| `high_contrast` | `bool` | Whether the selected row is marked in the highest contrast. |
| `items` | `Sequence[Mapping[str, Any]]` | The items as data: dicts of a `value`, a `label` and, for a branch, its `children`. It gives the tree its whole shape, also where rows are not rendered; without children, the tree renders them unstyled. |
| `paths` | `Sequence[str]` | Items from file paths, such as `["src/index.ts", "README.md"]`: each folder becomes a branch, folders first. A path ending in `/` is an empty folder. |
| `mode` | `"multiple" \| "none" \| "single"` | How many items can be selected: one (`"single"`, the default), several (`"multiple"`), or none (`"none"`), for a tree of actions or checkboxes alone. |
| `value` | `Sequence[str] \| str` | The selected value, or the list of values with `mode="multiple"`. Pass it with `on_value_change` to control the selection. |
| `default_value` | `Sequence[str] \| str` | The value selected at first, when the selection is not controlled. |
| `activation` | `"automatic" \| "manual"` | Whether moving the focus with the keys selects, with one item selectable: `"automatic"` selects the focused item, `"manual"` waits for Enter, Space or a press. |
| `expanded` | `Sequence[str]` | The values of the expanded branches. Pass it with `on_expanded_change` to control which are open. |
| `default_expanded` | `Sequence[str]` | The branches expanded at first. The ancestors of `current` are added. |
| `expand_on_press` | `bool` | Whether pressing the row of a branch expands or collapses it. Its chevron always does. |
| `checkable` | `bool` | Whether every item has a three-state checkbox, apart from the selection. Checking a branch checks everything in it; Space checks the focused item. |
| `checked` | `Sequence[str]` | The values of the checked items, as `check_strategy` reports them. Pass it with `on_checked_change` to control the checkboxes. |
| `default_checked` | `Sequence[str]` | The items checked at first. A branch stands for everything in it. |
| `check_strategy` | `"branch" \| "independent" \| "leaf" \| "trunk"` | Which items the checked value lists: `"leaf"` (the default) the checked leaves, `"trunk"` the outermost fully checked items, `"branch"` every fully checked item, and `"independent"` each item on its own, with no cascading. |
| `current` | `str` | The value of the item of the current page. It is marked for assistive technology, takes the tab stop first, and its ancestors expand. |
| `disabled` | `bool` | Whether every item is disabled. |
| `focusable_when_disabled` | `bool` | Whether disabled items take the focus, so a screen reader still finds them. Defaults to `True`. |
| `keep_mounted` | `bool` | Whether collapsed branches keep their groups in the page, hidden. |
| `hidden_until_found` | `bool` | Whether collapsed groups stay in the page so that the browser's find in page matches their text and expands them. |
| `pending_announcement` | `str` | What screen readers hear once an item's action has been pending for a second. |
| `debug` | `bool` | Whether every change of the state is logged to the console, in development. |

| Event | Handler receives | Fires |
| --- | --- | --- |
| `on_value_change` | `Sequence[str] \| str`, `ChangeDetails` | Fired when the selection changes: the new value (a string, a list with `mode="multiple"`, or `None`), then why, such as `"item-press"` or `"list-navigation"`. |
| `on_expanded_change` | `list[str]`, `ChangeDetails` | Fired when branches expand or collapse: the values of the expanded branches, then why. |
| `on_checked_change` | `list[str]`, `ChangeDetails` | Fired when checkboxes change: the values of the checked items, then why. |
| `on_action` | `str` | Fired with the value of an item when it is pressed, or Enter is pressed on it, apart from selecting it, such as to open a file. |
| `on_load_children` | `str` | Fired with the value of a branch the first time it expands while it has no children: add them to the items in state. Give such a branch `branch=True`, or `children: []` in its data. |
| `on_highlight` | `str`, `int` | Fired when the keys move the focus to an item: its value, then its row among the rows that show. |

### rx.ui.tree.root

A hierarchy of items whose branches expand and collapse. Name it with ``aria_label``.

- Renders: UI SDK's `Tree`.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → UI SDK's `Tree`.
- Also takes the DOM events (`on_click`, `on_focus`, `on_blur`, ...).

| Prop | Type | Description |
| --- | --- | --- |
| `size` | `Responsive["1" \| "2" \| "3"]` | The size of the rows: `"1"`, `"2"` (the default) or `"3"`. |
| `variant` | `"soft" \| "solid"` | How the selected row is marked: `"soft"` (the default) or `"solid"`, in the accent color. |
| `color_scheme` | `AccentColor` | The accent color of the selected row and of the checkboxes. |
| `radius` | `"full" \| "large" \| "medium" \| "none" \| "small"` | The radius of the corners of the rows. |
| `high_contrast` | `bool` | Whether the selected row is marked in the highest contrast. |
| `items` | `Sequence[Mapping[str, Any]]` | The items as data: dicts of a `value`, a `label` and, for a branch, its `children`. It gives the tree its whole shape, also where rows are not rendered; without children, the tree renders them unstyled. |
| `paths` | `Sequence[str]` | Items from file paths, such as `["src/index.ts", "README.md"]`: each folder becomes a branch, folders first. A path ending in `/` is an empty folder. |
| `mode` | `"multiple" \| "none" \| "single"` | How many items can be selected: one (`"single"`, the default), several (`"multiple"`), or none (`"none"`), for a tree of actions or checkboxes alone. |
| `value` | `Sequence[str] \| str` | The selected value, or the list of values with `mode="multiple"`. Pass it with `on_value_change` to control the selection. |
| `default_value` | `Sequence[str] \| str` | The value selected at first, when the selection is not controlled. |
| `activation` | `"automatic" \| "manual"` | Whether moving the focus with the keys selects, with one item selectable: `"automatic"` selects the focused item, `"manual"` waits for Enter, Space or a press. |
| `expanded` | `Sequence[str]` | The values of the expanded branches. Pass it with `on_expanded_change` to control which are open. |
| `default_expanded` | `Sequence[str]` | The branches expanded at first. The ancestors of `current` are added. |
| `expand_on_press` | `bool` | Whether pressing the row of a branch expands or collapses it. Its chevron always does. |
| `checkable` | `bool` | Whether every item has a three-state checkbox, apart from the selection. Checking a branch checks everything in it; Space checks the focused item. |
| `checked` | `Sequence[str]` | The values of the checked items, as `check_strategy` reports them. Pass it with `on_checked_change` to control the checkboxes. |
| `default_checked` | `Sequence[str]` | The items checked at first. A branch stands for everything in it. |
| `check_strategy` | `"branch" \| "independent" \| "leaf" \| "trunk"` | Which items the checked value lists: `"leaf"` (the default) the checked leaves, `"trunk"` the outermost fully checked items, `"branch"` every fully checked item, and `"independent"` each item on its own, with no cascading. |
| `current` | `str` | The value of the item of the current page. It is marked for assistive technology, takes the tab stop first, and its ancestors expand. |
| `disabled` | `bool` | Whether every item is disabled. |
| `focusable_when_disabled` | `bool` | Whether disabled items take the focus, so a screen reader still finds them. Defaults to `True`. |
| `keep_mounted` | `bool` | Whether collapsed branches keep their groups in the page, hidden. |
| `hidden_until_found` | `bool` | Whether collapsed groups stay in the page so that the browser's find in page matches their text and expands them. |
| `pending_announcement` | `str` | What screen readers hear once an item's action has been pending for a second. |
| `debug` | `bool` | Whether every change of the state is logged to the console, in development. |

| Event | Handler receives | Fires |
| --- | --- | --- |
| `on_value_change` | `Sequence[str] \| str`, `ChangeDetails` | Fired when the selection changes: the new value (a string, a list with `mode="multiple"`, or `None`), then why, such as `"item-press"` or `"list-navigation"`. |
| `on_expanded_change` | `list[str]`, `ChangeDetails` | Fired when branches expand or collapse: the values of the expanded branches, then why. |
| `on_checked_change` | `list[str]`, `ChangeDetails` | Fired when checkboxes change: the values of the checked items, then why. |
| `on_action` | `str` | Fired with the value of an item when it is pressed, or Enter is pressed on it, apart from selecting it, such as to open a file. |
| `on_load_children` | `str` | Fired with the value of a branch the first time it expands while it has no children: add them to the items in state. Give such a branch `branch=True`, or `children: []` in its data. |
| `on_highlight` | `str`, `int` | Fired when the keys move the focus to an item: its value, then its row among the rows that show. |

### rx.ui.tree.item

An item: its row, a ``rx.ui.tree.item_label``, and for a branch its children, a ``rx.ui.tree.group``.

- Renders: UI SDK's `TreeItem` `[data-slot="tree-item"]`.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → UI SDK's `TreeItem` `[data-slot="tree-item"]`.
- Also takes the DOM events (`on_click`, `on_focus`, `on_blur`, ...).

| Prop | Type | Description |
| --- | --- | --- |
| `value` | `str` | The value of the item, unique in the tree. |
| `branch` | `bool` | Whether it is a branch: set it for one whose children load when it first expands. An item with a group is one already. |
| `disabled` | `bool` | Whether it cannot be selected, checked, expanded or run. It can still take the focus. |
| `label` | `str` | The text typing matches, when its label is not plain text. |

Styling hooks:

- Selector: `[data-slot="tree-item"]`
- `data-level` (`1`, `2`): The item's depth, from 1 at the top level. Also in the `--tree-level` variable.
- `data-branch`: Present on a branch: an item with children, or with `branch` set.
- `data-expanded`: Present while a branch is expanded.
- `data-indeterminate`: Present while only some of a branch is checked, with `checkable`.
- `data-selected`: Present while the item is selected.
- `data-current`: Present on the item for the current page, from `current`.
- `data-checked`: Present while the item's checkbox is checked, with `checkable`.
- `data-disabled`: Present when the item, or the whole tree, is disabled.
- `data-unchecked`: Present while the item's checkbox is unchecked, with `checkable`.
- `data-loading`: Present while `loadChildren` loads the branch's children.
- `data-failed`: Present after the branch's children failed to load, until it loads again.
- `data-pending`: Present while the item's `onAction` Promise hasn't settled.

### rx.ui.tree.item_label

The row of an item, which names it, indented by its depth.

- Renders: UI SDK's `TreeItemLabel` `[data-slot="tree-label"]`.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → UI SDK's `TreeItemLabel` `[data-slot="tree-label"]`.
- Also takes `as_child`, the DOM events (`on_click`, `on_focus`, `on_blur`, ...).

Styling hooks:

- Selector: `[data-slot="tree-label"]`
- `data-level` (`1`, `2`): The item's depth, from 1 at the top level. Also in the `--tree-level` variable.
- `data-branch`: Present on a branch: an item with children, or with `branch` set.
- `data-expanded`: Present while a branch is expanded.
- `data-selected`: Present while the item is selected.
- `data-current`: Present on the item for the current page, from `current`.
- `data-disabled`: Present when the item, or the whole tree, is disabled.
- `data-loading`: Present while `loadChildren` loads the branch's children.
- `data-failed`: Present after the branch's children failed to load, until it loads again.
- `data-pending`: Present while the item's `onAction` Promise hasn't settled.
- rx.ui's own styles select it by `[data-disabled]`, `[data-selected]`, `:hover`, `[data-current]`, `:focus-visible`, `[data-loading]`.

### rx.ui.tree.item_indicator

The chevron that expands and collapses a branch, turned while it is open. Alt or Option expands everything in it.

- Renders: UI SDK's `TreeItemIndicator` `[data-slot="tree-indicator"]`.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → UI SDK's `TreeItemIndicator` `[data-slot="tree-indicator"]`.
- Also takes the DOM events (`on_click`, `on_focus`, `on_blur`, ...).

Styling hooks:

- Selector: `[data-slot="tree-indicator"]`
- `data-level` (`1`): The item's depth, from 1 at the top level. Also in the `--tree-level` variable.
- `data-branch`: Present on a branch: an item with children, or with `branch` set.
- `data-expanded`: Present while a branch is expanded.
- `data-loading`: Present while `loadChildren` loads the branch's children.
- `data-failed`: Present after the branch's children failed to load, until it loads again.
- `data-pending`: Present while the item's `onAction` Promise hasn't settled.
- rx.ui's own styles select it by `[data-branch]`, `[data-expanded]`.

### rx.ui.tree.item_checkbox

The checkbox of an item, with ``checkable``: checked, unchecked or mixed.

- Renders: UI SDK's `TreeItemCheckbox` `[data-slot="tree-checkbox"]`.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → UI SDK's `TreeItemCheckbox` `[data-slot="tree-checkbox"]`.
- Also takes the DOM events (`on_click`, `on_focus`, `on_blur`, ...).

Styling hooks:

- Selector: `[data-slot="tree-checkbox"]`
- `data-indeterminate`: Present while only some of a branch is checked, with `checkable`.
- `data-checked`: Present while the item's checkbox is checked, with `checkable`.
- `data-unchecked`: Present while the item's checkbox is unchecked, with `checkable`.
- rx.ui's own styles select it by `[data-checked]`, `[data-indeterminate]`.

### rx.ui.tree.group

The children of a branch, rendered while it is expanded.

- Renders: UI SDK's `TreeGroup` `[data-slot="tree-group"]`.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → UI SDK's `TreeGroup` `[data-slot="tree-group"]`.
- Also takes the DOM events (`on_click`, `on_focus`, `on_blur`, ...).

| Prop | Type | Description |
| --- | --- | --- |
| `keep_mounted` | `bool` | Whether the group stays in the page, hidden, while its branch is collapsed. Overrides the tree's. |
| `hidden_until_found` | `bool` | Whether the group stays findable by the browser's find in page while collapsed. Overrides the tree's. |

Styling hooks:

- Selector: `[data-slot="tree-group"]`
- `data-open`: Present while the group's branch is expanded.
- `data-closed`: Present while the group's branch is collapsed, including while it animates out.
