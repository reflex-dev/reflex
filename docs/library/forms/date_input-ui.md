---
components:
  - rx.ui.date_input.root
  - rx.ui.date_input.segment
---
```python exec
import datetime

import reflex as rx
```

# Date Input

`rx.ui.date_input` takes a date one part at a time, in the order the reader's language writes it: month, day and year in American English, day, month and year in German. Its behaviour comes from UI SDK's date input: each part is a small input that moves on as it fills, the arrow keys step it, a pasted date fills them all, and a form submits the ISO date. Its look is a text field's box. It has no counterpart in `rx`; [rx.ui](/rx-ui/overview/) covers installing the package. For a time alone, use [Time Input](/docs/library/forms/time-input).

## Basic Example

Name the input with a label, or with `aria_label`.

```python demo
rx.ui.date_input(default_value="2026-11-02", aria_label="Start date")
```

## Dates in State

The value is an ISO date such as `"2026-11-02"`, and None until every part holds something. A state field typed `datetime.date` is sent as one, and a handler whose argument is typed `datetime.date` receives one. `on_value_change` passes the value and the details of the change, whose `reason` is such as `"input-change"` or `"step-key"`; a handler may take the value alone.

```python demo exec
class UIDateInputState(rx.State):
    born: datetime.date | None = datetime.date(1990, 6, 15)

    @rx.event
    def set_born(self, born: datetime.date | None):
        self.born = born

    @rx.var
    def age(self) -> str:
        if self.born is None:
            return "Enter a whole date"
        return f"{(datetime.date(2026, 6, 15) - self.born).days // 365} years old"


def ui_date_input_state_example():
    return rx.ui.flex(
        rx.ui.date_input(
            value=UIDateInputState.born,
            on_value_change=UIDateInputState.set_born,
            aria_label="Birthday",
        ),
        rx.ui.text(UIDateInputState.age),
        spacing="3",
        align="center",
    )
```

## Date and Time

`granularity` adds the time down to `"hour"`, `"minute"` or `"second"`; the value becomes a local date and time like `"2026-11-02T14:30"`, and a `datetime.datetime` field of state works as one: it is cut to the granularity, and an aware one is the wall-clock time of its own zone. `hour_cycle` chooses a 12 or 24 hour clock.

```python demo
rx.ui.date_input(
    granularity="minute",
    default_value=datetime.datetime(2026, 11, 2, 14, 30),
    aria_label="Departure",
)
```

## Language

`locale` sets the order, the separators and the clock; without it, the page's language does.

```python demo
rx.ui.flex(
    rx.ui.date_input(locale="en-GB", default_value="2026-11-02", aria_label="Date"),
    rx.ui.date_input(locale="de-DE", default_value="2026-11-02", aria_label="Datum"),
    rx.ui.date_input(locale="ja-JP", default_value="2026-11-02", aria_label="日付"),
    spacing="3",
    wrap="wrap",
)
```

## Rules and Forms

A date before `min`, after `max`, or on one `unavailable` names is invalid: the box rings red and its form won't submit. `unavailable` takes the dates [Calendar](/docs/library/forms/calendar) does. `name` submits the ISO date, `required` needs one, and a part typed half way blocks the submit too. `disabled` keeps it from the focus and the form; `read_only` lets it be focused and read.

```python demo
rx.ui.form(
    rx.ui.flex(
        rx.ui.date_input(
            name="check_in",
            required=True,
            min="2026-01-01",
            max="2026-12-31",
            unavailable={"weekday": [0, 6]},
            default_value="2026-06-15",
            aria_label="Check in",
        ),
        rx.ui.button("Book"),
        spacing="2",
    ),
)
```

## Segments

UI SDK calls the input's children with its state, and renders a segment for each part of the date and the text between them. Pass a segment to style each one, or a Python function of the segment, a Var with `type`, `text`, `value`, `empty`, `editable` and `label`, that makes it.

```python demo
rx.ui.date_input(
    rx.ui.date_input.segment(class_name="date-part"),
    default_value="2026-11-02",
    aria_label="Styled date",
)
```

## Look

`size` (`"1"`, `"2"`, `"3"`), `variant` (`"classic"`, `"surface"`, `"soft"`), `color_scheme` and `radius` are those of a text field. The root keeps UI SDK's `data-slot="date-input"` with `data-invalid`, `data-empty`, `data-disabled`, `data-readonly` and `data-required`, and each segment `data-slot="date-input-segment"` with `data-type` (`year`, `month`, `day`, `hour`, `minute`, `second`, `dayPeriod`, `literal`) and `data-empty`.

## Events

| Event | Receives |
| --- | --- |
| `on_value_change` | The ISO value once every part holds something, None once one is emptied, and the details, whose reason is: `"input-change"`, `"step-key"`, `"paste"`, `"reset"` or `"restore"`. |

## Keyboard

| Key | Action |
| --- | --- |
| 0 to 9 | Fill the part, then move to the next one. |
| Up / Down Arrow | Step the part, wrapping around. |
| Page Up / Page Down | Take bigger steps. |
| Home / End | Go to the part's first or last value. |
| Left / Right Arrow | Move between parts. |
| Backspace / Delete | Empty the part. |
| A / P | Choose AM or PM on a 12-hour clock. |
| Enter | Submit the form. |
