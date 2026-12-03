---
components:
  - rx.ui.time_input.root
  - rx.ui.time_input.segment
---
```python exec
import datetime

import reflex as rx
```

# Time Input

`rx.ui.time_input` takes a time of day one part at a time, on the clock of the reader's language: the hour, the minute and, on a 12-hour clock, AM or PM. It works as [Date Input](/docs/library/forms/date-input) does, and looks like a text field. It has no counterpart in `rx`; [rx.ui](/rx-ui/overview/) covers installing the package.

## Basic Example

```python demo
rx.ui.time_input(default_value="09:30", aria_label="Meeting time")
```

## Times in State

The value is a 24-hour time such as `"14:30"`, whatever clock the input shows, and None until every part holds something. A state field typed `datetime.time` is sent as one, and a handler whose argument is typed `datetime.time` receives one.

```python demo exec
class UITimeInputState(rx.State):
    alarm: datetime.time | None = datetime.time(7, 15)

    @rx.event
    def set_alarm(self, alarm: datetime.time | None):
        self.alarm = alarm

    @rx.var
    def label(self) -> str:
        return self.alarm.strftime("Rings at %I:%M %p") if self.alarm else "Off"


def ui_time_input_state_example():
    return rx.ui.flex(
        rx.ui.time_input(
            value=UITimeInputState.alarm,
            on_value_change=UITimeInputState.set_alarm,
            hour_cycle=24,
            aria_label="Alarm",
        ),
        rx.ui.text(UITimeInputState.label),
        spacing="3",
        align="center",
    )
```

## Clock and Seconds

`hour_cycle` chooses a 12 or 24 hour clock, and `granularity` adds seconds (`"second"`) or shows the hour alone (`"hour"`). `min` and `max` take times like `"09:00"`; a time outside them is invalid and rings red.

```python demo
rx.ui.flex(
    rx.ui.time_input(hour_cycle=12, default_value="18:45", aria_label="12-hour clock"),
    rx.ui.time_input(
        granularity="second",
        hour_cycle=24,
        default_value="18:45:30",
        aria_label="With seconds",
    ),
    rx.ui.time_input(
        min="09:00", max="17:30", default_value="18:00", aria_label="Office hours"
    ),
    spacing="3",
    wrap="wrap",
)
```

## Forms

`name` submits the time, `required` needs one, and `form` names a form elsewhere in the page. `disabled` and `read_only` work as on a date input.

## Segments and Look

Pass `rx.ui.time_input.segment`, or a Python function of the segment, to style each part, as on a [Date Input](/docs/library/forms/date-input). `size`, `variant`, `color_scheme` and `radius` are those of a text field. The root keeps `data-slot="time-input"` and the segments `data-slot="time-input-segment"`, with the AM or PM part at `data-type="dayPeriod"`.

## Events

| Event | Receives |
| --- | --- |
| `on_value_change` | The time once every part holds something, None once one is emptied, and the details, whose reason is: `"input-change"`, `"step-key"`, `"paste"`, `"reset"` or `"restore"`. |
