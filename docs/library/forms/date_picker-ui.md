---
components:
  - rx.ui.date_picker.root
  - rx.ui.date_picker.field
  - rx.ui.date_picker.input
  - rx.ui.date_picker.trigger
  - rx.ui.date_picker.clear
  - rx.ui.date_picker.hint
  - rx.ui.date_picker.content
  - rx.ui.date_picker.presets
  - rx.ui.date_picker.preset
---
```python exec
import datetime

import reflex as rx
```

# Date Picker

`rx.ui.date_picker` is a text field to type a date in, in the reader's format, and a calendar in a popup to choose one from. Its behaviour comes from UI SDK's date picker: the input parses what is typed on Enter or blur, Alt+Down Arrow or the trigger opens the calendar, the focus moves into it and back to the trigger, and a form submits the ISO date. Its look follows Radix Themes: the field is a text field's box and the popup a popover. It has no counterpart in `rx`; [rx.ui](/rx-ui/overview/) covers installing the package.

## Basic Example

A date picker given no children renders a field with an input and the trigger, and a calendar in its popup.

```python demo
rx.ui.date_picker(default_value="2026-10-16")
```

```python test
def test_ui_date_picker_types_and_picks(demo, page):
    field = demo.get_by_role("textbox")
    trigger = demo.get_by_role("button")
    expect(field).to_have_value("10/16/2026")
    expect(trigger).to_have_accessible_name("Choose date, Friday, October 16, 2026")
    trigger.click()
    popup = page.get_by_role("dialog")
    grid = popup.get_by_role("grid")
    expect(grid).to_have_accessible_name("October 2026")
    expect(grid.locator('[aria-selected="true"]')).to_have_accessible_name(
        "Friday, October 16, 2026"
    )
    grid.get_by_role("gridcell", name="Tuesday, October 20, 2026").click()
    expect(popup).to_have_count(0)
    expect(field).to_have_value("10/20/2026")
    expect(trigger).to_have_accessible_name("Choose date, Tuesday, October 20, 2026")
    # A typed date is read on Enter.
    field.fill("11/05/2026")
    field.press("Enter")
    expect(trigger).to_have_accessible_name("Choose date, Thursday, November 5, 2026")
    field.press("Alt+ArrowDown")
    expect(popup.get_by_role("grid")).to_have_accessible_name("November 2026")
    page.keyboard.press("Escape")
    expect(popup).to_have_count(0)
```

## Dates in State

A value is an ISO string such as `"2026-10-16"`. A state field typed `datetime.date` is sent as one, and a handler whose argument is typed `datetime.date` receives one. `on_value_change` passes the new value and the details of the change, a `ChangeDetails` with its `reason` and `source`; a handler may take the value alone.

```python demo exec
class UIDatePickerState(rx.State):
    due: datetime.date | None = None

    @rx.event
    def set_due(self, due: datetime.date | None):
        self.due = due

    @rx.var
    def days_left(self) -> str:
        if self.due is None:
            return "No date"
        return f"{(self.due - datetime.date(2026, 10, 1)).days} days after October 1"


def ui_date_picker_state_example():
    return rx.ui.flex(
        rx.ui.date_picker(
            value=UIDatePickerState.due,
            on_value_change=UIDatePickerState.set_due,
            default_month="2026-10",
        ),
        rx.ui.text(UIDatePickerState.days_left),
        direction="column",
        spacing="3",
    )
```

```python test
def test_ui_date_picker_sets_state(demo, page):
    field = demo.get_by_role("textbox")
    days_left = demo.locator("p")
    expect(days_left).to_have_text("No date")
    field.fill("10/21/2026")
    field.press("Enter")
    expect(days_left).to_have_text("20 days after October 1")
    demo.get_by_role("button", name=re.compile("^Choose date")).click()
    page.get_by_role("dialog").get_by_role(
        "gridcell", name="Sunday, October 11, 2026"
    ).click()
    expect(days_left).to_have_text("10 days after October 1")
    expect(field).to_have_value("10/11/2026")
```

## Range

`mode="range"` renders an input for each end, and keeps the popup open until both ends are picked. The value is `[start, end]`, or None until both are set; a handler takes a `list[str]`. `months=2` shows two grids.

```python demo
rx.ui.date_picker(mode="range", months=2, default_value=["2026-10-12", "2026-10-16"])
```

```python test
def test_ui_date_picker_range(demo, page):
    start, end = demo.get_by_role("textbox").all()
    expect(start).to_have_value("10/12/2026")
    expect(end).to_have_value("10/16/2026")
    demo.get_by_role("button").click()
    popup = page.get_by_role("dialog")
    grids = popup.get_by_role("grid")
    expect(grids).to_have_count(2)
    expect(grids.first).to_have_accessible_name("October 2026")
    expect(grids.nth(1)).to_have_accessible_name("November 2026")
    grids.first.get_by_role("gridcell", name="Tuesday, October 20, 2026").click()
    # The popup stays open until both ends are picked.
    expect(popup).to_be_visible()
    grids.nth(1).get_by_role("gridcell", name="Tuesday, November 3, 2026").click()
    expect(popup).to_have_count(0)
    expect(start).to_have_value("10/20/2026")
    expect(end).to_have_value("11/03/2026")
```

## Composing the Parts

Write the parts out to label the input, add Clear and the format hint, or lay the popup out yourself. `rx.ui.date_picker.field` is the text field's box around the inputs and buttons; it and `rx.ui.date_picker.presets` take their look from the date picker, so keep them inside its parts. The popup takes every part of [Calendar](/docs/library/forms/calendar), named here too, such as `rx.ui.date_picker.grid`; given none, it renders a calendar.

```python demo
rx.ui.date_picker.root(
    rx.ui.date_picker.field(
        rx.ui.date_picker.input(aria_label="Check in", placeholder="Check in"),
        rx.ui.text("–", color=rx.ui.tokens.gray.a[10]),
        rx.ui.date_picker.input(
            end=True, aria_label="Check out", placeholder="Check out"
        ),
        rx.ui.date_picker.clear(aria_label="Clear dates"),
        rx.ui.date_picker.trigger(),
    ),
    rx.ui.date_picker.hint(lambda state: rx.el.span("Like ", state.example)),
    rx.ui.date_picker.content(
        rx.ui.flex(
            rx.ui.date_picker.previous(),
            rx.ui.date_picker.heading(),
            rx.ui.date_picker.next(),
            justify="between",
            align="center",
        ),
        rx.ui.date_picker.grid(),
        rx.ui.date_picker.presets(
            rx.ui.date_picker.preset("This week", value=["2026-10-12", "2026-10-18"]),
            rx.ui.date_picker.preset("This month", value=["2026-10-01", "2026-10-31"]),
        ),
    ),
    mode="range",
    default_month="2026-10",
)
```

```python test
def test_ui_date_picker_composed_parts(demo, page):
    check_in = demo.get_by_role("textbox", name="Check in")
    check_out = demo.get_by_role("textbox", name="Check out")
    clear = demo.locator('[data-slot="date-picker-clear"]')
    year = page.evaluate("new Date().getFullYear()")
    expect(demo.locator('[data-slot="date-picker-hint"]')).to_have_text(
        f"Like 12/31/{year}"
    )
    expect(check_in).to_have_accessible_description(f"Like 12/31/{year}")
    expect(clear).to_have_attribute("data-empty", "")
    expect(clear).to_be_hidden()
    demo.get_by_role("button", name="Choose dates").click()
    popup = page.get_by_role("dialog")
    expect(popup.get_by_role("heading")).to_have_text("October 2026")
    popup.get_by_text("This week", exact=True).click()
    expect(popup).to_have_count(0)
    expect(check_in).to_have_value("10/12/2026")
    expect(check_out).to_have_value("10/18/2026")
    demo.get_by_role("button", name="Clear dates").click()
    expect(check_in).to_have_value("")
    expect(check_out).to_have_value("")
    expect(check_in).to_be_focused()
    expect(clear).to_be_hidden()
```

A preset chooses its value and closes the popup; it is selected while its value is the one chosen. Clear empties the value and focuses the input, and hides while there is nothing to clear. The hint describes the format to the input; its state has `placeholder`, like `"MM/DD/YYYY"`, and `example`.

## Rules and Forms

`min`, `max` and `unavailable` apply to typing, the calendar and the presets: a date outside them is invalid when typed, and the field rings red. `name` submits the ISO date; in range mode `start_name` and `end_name` submit each end. `required` blocks an empty submit, and text that is not a date blocks one too.

```python demo
rx.ui.form(
    rx.ui.flex(
        rx.ui.date_picker(
            name="delivery",
            required=True,
            min="2026-10-05",
            max="2026-11-20",
            unavailable={"weekday": [0, 6]},
            default_month="2026-10",
        ),
        rx.ui.button("Book"),
        spacing="2",
    ),
)
```

```python test
def test_ui_date_picker_rules_in_form(demo):
    field = demo.get_by_role("textbox")
    root = demo.locator('[data-slot="date-picker"]')
    hidden = demo.locator('input[name="delivery"]')
    form = demo.locator("form")
    expect(field).to_have_attribute("required", "")
    assert not form.evaluate("form => form.checkValidity()")
    # October 10, 2026 is a Saturday, which unavailable rules out.
    field.fill("10/10/2026")
    field.press("Enter")
    expect(root).to_have_attribute("data-invalid", "")
    assert not form.evaluate("form => form.checkValidity()")
    field.fill("10/12/2026")
    field.press("Enter")
    expect(root).not_to_have_attribute("data-invalid", "")
    expect(hidden).to_have_value("2026-10-12")
    assert form.evaluate("form => form.checkValidity()")
    # After max is invalid too.
    field.fill("11/23/2026")
    field.press("Enter")
    expect(root).to_have_attribute("data-invalid", "")
```

`disabled` stops typing and opening; `read_only` lets the calendar open without changing the value. `close_on_select=False` keeps the popup open after a pick, and `dismissible=False` keeps it open against Escape and outside presses, which `on_dismiss_attempt` reports.

## The Popup

`rx.ui.date_picker.content` opens below the field. `side`, `align`, `side_offset`, `align_offset` and `collision_padding` place it, `anchor` names a CSS selector to place it against, and `keep_mounted` keeps it in the page while closed. `presentation="sheet"` slides it up from the bottom of the screen, and `"auto"` does so on small touch screens. `open`, `default_open` and `on_open_change` control it.

## Look

The root takes the props of a [Calendar](/docs/library/forms/calendar)'s look for its popup, `size`, `color_scheme`, `radius` and `high_contrast`, and the field takes `size` and `variant` (`"classic"`, `"surface"`, `"soft"`) as a text field does. Every part keeps UI SDK's `data-slot` and state attributes: the root and the inputs have `data-invalid` and `data-disabled`, the root and the trigger `data-open`, a preset `data-selected`, and Clear `data-empty`.

## Events

| Event | Receives |
| --- | --- |
| `on_value_change` | The new value, and the details, whose reason is: `"item-press"`, `"input-commit"`, `"preset-press"`, `"clear-press"`, `"reset"` or `"restore"`. |
| `on_month_change` | The first month the calendar shows, and the details, whose reason is. |
| `on_open_change` | Whether the popup opens, and the details, whose reason is, such as `"trigger-press"`, `"outside-press"` or `"escape-key"`. |
| `on_open_change_complete` | Whether the popup is open, once it has finished opening or closing. |
| `on_dismiss_attempt` | The reason of a dismissal `dismissible=False` refused. |

## Keyboard

| Key | Where | Action |
| --- | --- | --- |
| Enter | Input | Commit the typed date. |
| Alt+Down Arrow | Input | Open the calendar. |
| Enter / Space | Trigger | Open or close the calendar. |
| Escape | Popup | Cancel an unfinished range, else close the popup. |

The calendar's keys work in the popup.
