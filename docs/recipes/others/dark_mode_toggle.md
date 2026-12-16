```python exec
import reflex as rx
from reflex.style import set_color_mode, color_mode
```

# Dark Mode Toggle

Let users follow their system appearance or choose light or dark mode. The segmented control reads `color_mode` and calls `set_color_mode` when the selection changes.

```python demo exec
import reflex as rx
from reflex.style import set_color_mode, color_mode


def dark_mode_toggle() -> rx.Component:
    return rx.segmented_control.root(
        rx.segmented_control.item(
            rx.icon(tag="monitor", size=20),
            value="system",
            aria_label="System",
        ),
        rx.segmented_control.item(
            rx.icon(tag="sun", size=20),
            value="light",
            aria_label="Light",
        ),
        rx.segmented_control.item(
            rx.icon(tag="moon", size=20),
            value="dark",
            aria_label="Dark",
        ),
        on_change=set_color_mode,
        variant="classic",
        radius="large",
        value=color_mode,
    )
```
