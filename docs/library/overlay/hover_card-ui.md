---
components:
  - rx.ui.hover_card.root
  - rx.ui.hover_card.trigger
  - rx.ui.hover_card.content
---
```python exec
import reflex as rx
```

# Hover Card

`rx.ui.hover_card` takes the props of `rx.hover_card` and renders the parts of a UI SDK hover card, which opens while its trigger is hovered or focused, whose styles are compiled at build time. The [API reference](#api-reference) below lists the props of each part, its events with what their handlers receive, and the element it renders; [rx.ui](/rx-ui/overview/) covers installing the package.

## Basic Example

```python demo
rx.ui.flex(
    rx.ui.text("Hover over the link to see the card:"),
    rx.ui.hover_card.root(
        rx.ui.hover_card.trigger(
            rx.ui.link(
                "@reflex_dev", href="https://github.com/reflex-dev", color_scheme="blue"
            )
        ),
        rx.ui.hover_card.content(
            rx.ui.flex(
                rx.ui.avatar(fallback="RX", radius="full"),
                rx.ui.box(
                    rx.ui.text("Reflex", size="3", weight="bold", as_="div"),
                    rx.ui.text("Web apps in pure Python.", size="2"),
                ),
                spacing="3",
            ),
        ),
    ),
    spacing="2",
    align="center",
)
```

```python test
def test_ui_hover_card_shows_on_hover(demo, page):
    link = demo.get_by_role("link", name="@reflex_dev")
    expect(link).to_have_attribute("href", "https://github.com/reflex-dev")
    link.hover()
    card = page.locator('[data-slot="hover-card-content"]')
    expect(card).to_have_text("RXReflexWeb apps in pure Python.")
    expect(card).to_be_visible()
    page.mouse.move(0, 0, steps=10)
    expect(card).to_have_count(0)
```
