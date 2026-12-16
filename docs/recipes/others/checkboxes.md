```python exec
import reflex as rx
```

# Smart Checkboxes Group

Limit a group to two selections. After the second choice, disable only the unchecked boxes so users can still change their minds.

## Recipe

```python eval
rx.center(
    rx.image(
        src="https://web.reflex-assets.dev/templates/smart_checkboxes.webp",
        alt="Smart checkboxes recipe screenshot",
    )
)
```

Store the checked state for each label in a dictionary. The `choice_limit` computed var controls when the remaining checkboxes are disabled.

```python
import reflex as rx


class CheckboxState(rx.State):
    choices: dict[str, bool] = {k: False for k in ["Choice A", "Choice B", "Choice C"]}
    _check_limit = 2

    @rx.event
    def check_choice(self, value: bool, index: str):
        self.choices[index] = value

    @rx.var
    def choice_limit(self) -> bool:
        return sum(self.choices.values()) >= self._check_limit

    @rx.var
    def checked_choices(self) -> str:
        choices = [label for label, checked in self.choices.items() if checked]
        return " / ".join(choices) if choices else "None"


def render_checkboxes(values, limit, handler):
    return rx.vstack(
        rx.foreach(
            values,
            lambda choice: rx.checkbox(
                choice[0],
                checked=choice[1],
                disabled=~choice[1] & limit,
                on_change=lambda val: handler(val, choice[0]),
            ),
        )
    )


def index() -> rx.Component:
    return rx.center(
        rx.vstack(
            rx.text("Make your choices (2 max):"),
            render_checkboxes(
                CheckboxState.choices,
                CheckboxState.choice_limit,
                CheckboxState.check_choice,
            ),
            rx.text("Your choices: ", CheckboxState.checked_choices),
        ),
        height="100vh",
    )
```

````md guide-callout success
### Test the limit

Select **Choice A** and **Choice B**. **Choice C** should be disabled. Clear **Choice A** and you can select **Choice C** again.
````
