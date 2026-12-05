---
components:
  - rx.ui.rating.root
  - rx.ui.rating.item
---
```python exec
import reflex as rx
```

# Rating

`rx.ui.rating` is a score out of a number of stars. It renders the parts of UI SDK's rating, a radio group with a radio for each score over each star, which a press or the arrow keys pick and a form submits. Its styles are compiled at build time; [rx.ui](/rx-ui/overview/) covers installing the package.

## Basic Example

Name the rating with `aria_label`, or with a label that points at it.

```python demo
rx.ui.rating(default_value=3, aria_label="Rating")
```

## Bound to State

`on_value_change` fires with the score, or `None` when `deselectable` lets a press on the checked star clear it.

```python demo exec
class UIRatingState(rx.State):
    score: float | None = 4

    @rx.event
    def set_score(self, score: float | None):
        self.score = score


def ui_rating_state_example():
    return rx.ui.flex(
        rx.ui.rating(
            value=UIRatingState.score,
            on_value_change=UIRatingState.set_score,
            deselectable=True,
            aria_label="Score",
        ),
        rx.ui.text("Score: ", rx.ui.code(UIRatingState.score.to_string())),
        spacing="3",
        align="center",
    )
```

Tab moves into the rating, onto the checked star; the arrow keys move to the next or the previous score and check it, and Space checks the focused star. `loop` lets the keys go round from the last star to the first.

## Half Stars and Averages

`step=0.5` splits each star in two, each half its own radio. A `read_only` rating shows any score, such as an average, as an image named by `value_label`, whose `{value}` and `{max}` are replaced by the score and the number of stars.

```python demo
rx.ui.flex(
    rx.ui.rating(default_value=3.5, step=0.5, aria_label="Half stars"),
    rx.ui.rating(default_value=4.2, read_only=True, value_label="{value} out of {max}"),
    direction="column",
    spacing="3",
)
```

## Sizes and Colors

`size` is `"1"`, `"2"` or `"3"`. `color_scheme` colors the part of the stars the score covers, and `high_contrast` draws it in the darkest step of that color. `max` sets the number of stars.

```python demo
rx.ui.flex(
    rx.ui.rating(default_value=2, size="1", aria_label="Small"),
    rx.ui.rating(default_value=3, color_scheme="amber", aria_label="Amber"),
    rx.ui.rating(
        default_value=7, max=10, size="3", high_contrast=True, aria_label="Ten"
    ),
    direction="column",
    spacing="3",
)
```

## Parts

`rx.ui.rating(...)` is `rx.ui.rating.root` with one `rx.ui.rating.item`, which UI SDK renders once for each star. Without children an item draws a star of Radix Icons twice: whole in gray, then in the accent color cut where the score ends. Give an item children to draw something else for each star; it holds its radios over them, so they need no events of their own.

```python demo
rx.ui.rating.root(
    rx.ui.rating.item(rx.icon("heart", size=18)),
    default_value=2,
    aria_label="Love",
)
```

## Forms

`name` submits the score with its form, `required` blocks the submission until there is a score, and `form` names a form the rating is not inside. `disabled` stops every star and submits nothing.

## Styling

The root has UI SDK's `data-slot` of `rating`, and `data-disabled`, `data-readonly` and `data-required`. Each star is `rating-item`, with `data-filled` when the score covers it whole, `data-partial` when the score ends in it partway, `data-checked` on the star the score ends in, `data-highlighted` on the stars up to the score a pointer previews, and `--rating-fill`, how much of it the score covers from 0 to 1. A `class_name` or a `style` lands on the root, or on each star.

## Props

| Prop | Type | Description |
| --- | --- | --- |
| `value` | `float \| None` | The score, to control it. `None` is no score yet. |
| `default_value` | `float \| None` | The score at first. A form reset returns to it. |
| `max` | `int` | How many stars there are. 5 by default. |
| `step` | `float` | The smallest change, as a part of a star. |
| `deselectable` | `bool` | Whether a press on the checked star clears the score. |
| `disabled` | `bool` | Disables every star. |
| `read_only` | `bool` | Shows the score as an image that cannot change. |
| `required` | `bool` | Blocks the form until there is a score. |
| `name` | `str` | The name the score submits under. |
| `form` | `str` | The id of the form it belongs to. |
| `loop` | `bool` | Whether the arrow keys go round. |
| `value_label` | `str` | How each score is named, with `{value}` and `{max}`. |
| `size` | `"1" \| "2" \| "3"` | The size of the stars. |
| `color_scheme` | accent color | The color of the score. |
| `high_contrast` | `bool` | The score in the darkest step of its color. |
| `on_value_change` | `float \| None` | Fired when a press, a key or a reset changes the score. |
