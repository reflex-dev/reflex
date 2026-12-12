---
components:
  - rx.ui.label
---

```python exec
import reflex as rx
```

# Label

`rx.ui.label` renders UI SDK's `Label`: a native `label` that names any
control, a radio group or a slider among them, and reaches it on a press. A
press focuses the control, or checks it, as a native label does for an input.
See [rx.ui](/rx-ui/overview/) for how to install the package and opt in.

## Basic Example

Point `html_for` at the `id` of the control.

```python demo
rx.ui.flex(
    rx.ui.label("Volume", html_for="volume"),
    rx.ui.slider(id="volume", default_value=75),
    direction="column",
    spacing="2",
)
```

Press Volume, then use the arrow keys: the thumb moves, and a screen reader
reads it as Volume. A label reaches the controls rendered from UI SDK's parts,
such as a slider or a select; a native input it reaches as a native label does.

## Wrapping a Control

Put the control inside the label instead, and it needs no `id`.

```python demo
rx.ui.label(rx.ui.switch(), "Email me product updates")
```

## Sizes, Weights and Colors

`size` is `"1"`, `"2"` (the default) or `"3"`, the sizes of a control's text.
`weight` is `"light"`, `"regular"`, `"medium"` (the default) or `"bold"`.
`color_scheme` prints it in an accent color, and `high_contrast` in that
color's darkest step.

```python demo
rx.ui.flex(
    rx.ui.label("Size 1", size="1"),
    rx.ui.label("Size 2", size="2"),
    rx.ui.label("Size 3", size="3", weight="bold"),
    rx.ui.label("Ruby", color_scheme="ruby"),
    rx.ui.label("Ruby, high contrast", color_scheme="ruby", high_contrast=True),
    direction="column",
    spacing="2",
)
```

## Styling

The label renders a `label` with a `data-slot` of `label`, for styles of your
own. A control that has an `aria_label` or an `aria_labelledby` of its own keeps
that name, and a press on the label of a disabled control does nothing.
