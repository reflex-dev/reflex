# rx.ui.rating

A score out of a number of stars, which a press or the arrow keys pick.

Human docs, with live demos: https://reflex.dev/docs/library/forms/rating/ui/

## Example

```python
rx.ui.rating(default_value=3, aria_label="Rating")
```

## Parts

| Call | Renders | Goes inside |
| --- | --- | --- |
| `rx.ui.rating` | UI SDK's `Rating` `[data-slot="rating"]` |   |
| `rx.ui.rating.root` | UI SDK's `Rating` `[data-slot="rating"]` |   |
| `rx.ui.rating.item` | UI SDK's `RatingItem` `[data-slot="rating-item"]` |   |

## Events

A handler takes the arguments listed, or fewer: `def set_value(self, value: str)`.

| Event | On | Handler receives | Fires |
| --- | --- | --- | --- |
| `on_value_change` | `rx.ui.rating`, `rx.ui.rating.root` | `float`, `ChangeDetails` | Fired when a press, a key or a form reset changes the score, with the score. |

## API Reference

### rx.ui.rating

A rating with stars.

- Renders: UI SDK's `Rating` `[data-slot="rating"]`.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → UI SDK's `Rating` `[data-slot="rating"]`.
- Also takes the DOM events (`on_click`, `on_focus`, `on_blur`, ...).

| Prop | Type | Description |
| --- | --- | --- |
| `size` | `Responsive["1" \| "2" \| "3"]` | The size of the stars: "1" \| "2" \| "3". |
| `color_scheme` | `AccentColor` | The color of the part of the stars the score covers. |
| `high_contrast` | `bool` | Whether the score is drawn in the darkest step of the accent color. |
| `value` | `float \| int` | The score, to control the rating with `on_value_change`. None means no score yet. |
| `default_value` | `float \| int` | The score at first, when it is not controlled. A form reset returns to it. |
| `max` | `int` | How many stars there are. 5 by default. |
| `step` | `float \| int` | The smallest change, as a part of a star: 0.5 makes half stars, each half its own radio. |
| `deselectable` | `bool` | Whether a press on the checked star clears the score. |
| `disabled` | `bool` | Disables every star: it cannot be focused or changed, and is not submitted. |
| `read_only` | `bool` | Shows the score as an image that cannot be changed: any score, such as an average of 4.2. |
| `required` | `bool` | Blocks the submission of the form until there is a score. |
| `name` | `str` | The name the score submits under. Without one, it submits nothing. |
| `form` | `str` | The id of the form the rating belongs to, when it is not inside it. |
| `loop` | `bool` | Whether the arrow keys go round from the last star to the first. |
| `value_label` | `str` | How each score is named, for its radio and a read-only rating: "{value}" and "{max}" are replaced by the score and the number of stars, as in "{value} of {max}". "1 star" and "3 stars" by default. |

| Event | Handler receives | Fires |
| --- | --- | --- |
| `on_value_change` | `float`, `ChangeDetails` | Fired when a press, a key or a form reset changes the score, with the score. |

Styling hooks:

- Selector: `[data-slot="rating"]`
- `data-required`: Present when the rating is required.
- `data-readonly`: Present when the rating only shows its score.
- `data-disabled`: Present when the rating is disabled, by its own prop or a `<fieldset>`.

### rx.ui.rating.root

A score out of a number of stars, which a press or the arrow keys pick.

- Renders: UI SDK's `Rating` `[data-slot="rating"]`.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → UI SDK's `Rating` `[data-slot="rating"]`.
- Also takes the DOM events (`on_click`, `on_focus`, `on_blur`, ...).

| Prop | Type | Description |
| --- | --- | --- |
| `size` | `Responsive["1" \| "2" \| "3"]` | The size of the stars: "1" \| "2" \| "3". |
| `color_scheme` | `AccentColor` | The color of the part of the stars the score covers. |
| `high_contrast` | `bool` | Whether the score is drawn in the darkest step of the accent color. |
| `value` | `float \| int` | The score, to control the rating with `on_value_change`. None means no score yet. |
| `default_value` | `float \| int` | The score at first, when it is not controlled. A form reset returns to it. |
| `max` | `int` | How many stars there are. 5 by default. |
| `step` | `float \| int` | The smallest change, as a part of a star: 0.5 makes half stars, each half its own radio. |
| `deselectable` | `bool` | Whether a press on the checked star clears the score. |
| `disabled` | `bool` | Disables every star: it cannot be focused or changed, and is not submitted. |
| `read_only` | `bool` | Shows the score as an image that cannot be changed: any score, such as an average of 4.2. |
| `required` | `bool` | Blocks the submission of the form until there is a score. |
| `name` | `str` | The name the score submits under. Without one, it submits nothing. |
| `form` | `str` | The id of the form the rating belongs to, when it is not inside it. |
| `loop` | `bool` | Whether the arrow keys go round from the last star to the first. |
| `value_label` | `str` | How each score is named, for its radio and a read-only rating: "{value}" and "{max}" are replaced by the score and the number of stars, as in "{value} of {max}". "1 star" and "3 stars" by default. |

| Event | Handler receives | Fires |
| --- | --- | --- |
| `on_value_change` | `float`, `ChangeDetails` | Fired when a press, a key or a form reset changes the score, with the score. |

Styling hooks:

- Selector: `[data-slot="rating"]`
- `data-required`: Present when the rating is required.
- `data-readonly`: Present when the rating only shows its score.
- `data-disabled`: Present when the rating is disabled, by its own prop or a `<fieldset>`.

### rx.ui.rating.item

A star: UI SDK renders it once for each, with the radios that pick a score.

- Renders: UI SDK's `RatingItem` `[data-slot="rating-item"]`.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → UI SDK's `RatingItem` `[data-slot="rating-item"]`.
- Also takes the DOM events (`on_click`, `on_focus`, `on_blur`, ...).

Styling hooks:

- Selector: `[data-slot="rating-item"]`
- `data-filled`: Present on stars the shown score covers whole.
- `data-partial`: Present on the star the shown score covers part of, like the last of 2.5.
- `data-checked`: Present on the star the score ends in.
- `data-disabled`: Present when the rating is disabled, by its own prop or a `<fieldset>`.
- `data-readonly`: Present when the rating only shows its score.
- `data-highlighted`: Present on the stars up to the score a pointer previews.
- rx.ui's own styles select it by `[data-readonly]`, `[data-disabled]`, `[data-highlighted]`, `:focus-visible`.
