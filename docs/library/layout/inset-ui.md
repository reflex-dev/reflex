---
components:
  - rx.ui.inset
---
```python exec
import reflex as rx
```

# Inset

`rx.ui.inset` takes the props of `rx.inset` and renders a `div` that extends its content to the edges of a card whose styles are compiled at build time. The [API reference](#api-reference) below lists the props of each part, its events with what their handlers receive, and the element it renders; [rx.ui](/rx-ui/overview/) covers installing the package.

## Basic Example

```python demo
rx.ui.card(
    rx.ui.inset(
        rx.image(
            src="https://web.reflex-assets.dev/other/reflex_banner.png",
            alt="Reflex banner image",
            width="100%",
            height="auto",
        ),
        side="top",
        pb="current",
    ),
    rx.ui.text(
        "Reflex is a web framework for building full-stack apps in Python.", size="2"
    ),
    style={"max_width": "320px"},
)
```

```python test
def test_ui_inset_image_reaches_the_card_edges(demo):
    card = demo.locator(":scope > div")
    image = card.get_by_role("img", name="Reflex banner image")
    expect(image).to_have_attribute(
        "src", "https://web.reflex-assets.dev/other/reflex_banner.png"
    )
    expect(card.locator("p")).to_have_text(
        "Reflex is a web framework for building full-stack apps in Python."
    )
    # The inset reaches the card's edges, inside its 1px border.
    outer, inset = card.bounding_box(), card.locator(":scope > div").bounding_box()
    assert [inset["x"], inset["y"], inset["width"]] == [
        outer["x"] + 1,
        outer["y"] + 1,
        outer["width"] - 2,
    ]
```

`rx.ui.inset` declares the spacing props of Radix Themes (`p`, `px`, `pt`,
...), so it takes them as `rx.inset` does: `pb="current"` keeps the card's
padding below the image.
