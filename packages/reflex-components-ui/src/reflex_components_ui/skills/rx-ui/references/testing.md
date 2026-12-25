# Test it

Test what you built, not what rx.ui already tests: that each control is
there with its name, that each handler you wired changes the state it
should, and that what the page shows follows. rx.ui's components are tested
for keyboard, focus and ARIA already.

## 1. Compile

```bash
uv run reflex compile
```

A compile creates every page, so every `StyleError` (a length without a
unit, a misspelled CSS property, a nested selector), every unknown event and
every handler whose argument types don't match the event's payload fails
here, with the component's name. Fix them all before anything else.

## 2. Test in a real browser, by role and name

Reflex runs an app for a test with `reflex.testing.AppHarness`; drive it with
Playwright (`pip install pytest-playwright`, then `playwright install
chromium`). Find each control the way a person using a screen reader does,
by its role and its name. A control you can't find that way has no name:
fix the page, not the test.

```python
from collections.abc import Generator
from pathlib import Path

import pytest
from playwright.sync_api import Page, expect

from reflex.testing import AppHarness


@pytest.fixture(scope="module")
def app() -> Generator[AppHarness, None, None]:
    with AppHarness.create(root=Path(__file__).parents[1]) as harness:
        yield harness


def test_settings(app: AppHarness, page: Page):
    assert app.frontend_url is not None
    page.goto(app.frontend_url)

    notifications = page.get_by_role("switch", name="Notifications")
    expect(notifications).to_be_checked()
    notifications.press("Space")
    expect(notifications).not_to_be_checked()

    page.get_by_role("combobox", name="Plan").click()
    page.get_by_role("option", name="team").click()
    expect(page.get_by_role("combobox", name="Plan")).to_have_text("team")

    page.get_by_role("button", name="Delete account").click()
    dialog = page.get_by_role("alertdialog", name="Delete account?")
    dialog.get_by_role("button", name="Cancel").click()
    expect(dialog).to_be_hidden()
    expect(page.get_by_role("button", name="Delete account")).to_be_focused()
```

`AppHarness.create(root=...)` takes the directory of `rxconfig.py`, and the
app's name from that directory's name: pass `app_name=` when they differ.

## Roles of the rx.ui controls

| Component                                     | Role                                         |
| --------------------------------------------- | -------------------------------------------- |
| `rx.ui.button`, `rx.ui.icon_button`, a trigger | `button`                                    |
| `rx.ui.link`                                  | `link`                                       |
| `rx.ui.switch`                                | `switch`                                     |
| `rx.ui.checkbox`, a checkbox group's item     | `checkbox`                                   |
| `rx.ui.radio_group`, `rx.ui.segmented_control` | `radiogroup`, named by its `aria_label`, with a `radio` per item named by its text |
| `rx.ui.input`                                 | `textbox` (`searchbox` with `type="search"`) |
| `rx.ui.text_area`                             | `textbox`                                    |
| `rx.ui.select` trigger, and its list          | `combobox`, then `listbox` with `option`s    |
| `rx.ui.slider` thumb                          | `slider`                                     |
| `rx.ui.tabs`                                  | `tablist`, `tab`, `tabpanel`                 |
| `rx.ui.dropdown_menu`, `rx.ui.context_menu`   | `menu`, `menuitem`, `menuitemcheckbox`, `menuitemradio` |
| `rx.ui.dialog`, `rx.ui.drawer`                | `dialog`, named by its title                 |
| `rx.ui.alert_dialog`                          | `alertdialog`, named by its title            |
| `rx.ui.progress`                              | `progressbar`                                |
| `rx.ui.table`                                 | `table`, `row`, `columnheader`, `cell`       |

## A group of radio buttons

A radio group or a segmented control is a `radiogroup` with a `radio` per
item. Give the group an `aria_label`, find it by that name, and press an item
by its role and its text: each item's radio covers the item, so a real click
on it lands, as a person's does. Then assert exactly what changed, on the page:

```python
from playwright.sync_api import Page, expect


def check_view_switches_to_grid(page: Page):
    view = page.get_by_role("radiogroup", name="View")
    view.get_by_role("radio", name="Grid").click()
    expect(view.get_by_role("radio", name="Grid")).to_be_checked()
    expect(view.get_by_role("radio", name="List")).not_to_be_checked()
    expect(page.get_by_test_id("layout")).to_have_text("Showing 12 items in a grid")
```

for a page built from

```python
rx.ui.segmented_control.root(
    rx.ui.segmented_control.item("List", value="list"),
    rx.ui.segmented_control.item("Grid", value="grid"),
    aria_label="View",
    default_value="list",
)
```

## What to cover

- **Every control you placed**, by role and name, and every button in every
  dialog: Cancel as well as the confirming one. Check what each changed.
- **The keyboard**: press Space on a switch or checkbox, the arrows in a
  radio group, tabs or menu, Escape in a dialog, and check where focus lands
  after a popup closes.
- **Each event you wired** changes the page the way the state says: assert
  the text or value that follows it, not the state object.
- **Forms**: submit each required field empty, then filled, and check what
  `on_submit` stored.
- **Empty and long data**: a table or list with no rows, and one with many.

Run the tests, and report each command with its exit code.
