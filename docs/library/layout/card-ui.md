---
components:
  - rx.ui.card
---
```python exec
import reflex as rx
```

# Card

`rx.ui.card` takes the props of `rx.card` and renders a `div` with the frame of a Radix card whose styles are compiled at build time. The [API reference](#api-reference) below lists the props of each part, its events with what their handlers receive, and the element it renders; [rx.ui](/rx-ui/overview/) covers installing the package.

## Basic Example

```python demo
rx.ui.card(
    rx.ui.flex(
        rx.ui.avatar(fallback="RX", size="3"),
        rx.ui.box(
            rx.ui.heading("Quick Start", size="3", as_="h3"),
            rx.ui.text(
                "Get started with Reflex in 5 minutes.", size="2", color_scheme="gray"
            ),
        ),
        spacing="3",
        align="center",
    ),
    style={"max_width": "360px"},
)
```

```python test
def test_ui_card_content(demo):
    card = demo.locator(":scope > div")
    expect(card.get_by_role("heading", level=3)).to_have_text("Quick Start")
    expect(card.locator("p")).to_have_text("Get started with Reflex in 5 minutes.")
    expect(card.locator('[data-slot="avatar"]')).to_have_text("RX")
    expect(card).to_have_css("max-width", "360px")
```

## Variants and Sizes

```python demo
rx.ui.flex(
    rx.ui.card("Surface", variant="surface"),
    rx.ui.card("Classic", variant="classic"),
    rx.ui.card("Ghost", variant="ghost"),
    spacing="3",
)
```

```python test
def test_ui_card_variants(demo):
    cards = demo.locator(":scope > div > div")
    expect(cards).to_have_text(["Surface", "Classic", "Ghost"])
    looks = cards.evaluate_all(
        """els => els.map(el => [
            getComputedStyle(el).boxShadow !== 'none',
            getComputedStyle(el, '::after').boxShadow !== 'none',
            getComputedStyle(el, '::before').backgroundColor !== 'rgba(0, 0, 0, 0)',
            getComputedStyle(el).margin,
        ])"""
    )
    # [shadow, border, background, margin]: the classic card adds a shadow,
    # and the ghost has neither border nor background, reaching past its padding.
    assert looks == [
        [False, True, True, "0px"],
        [True, True, True, "0px"],
        [False, False, False, "-12px"],
    ]
```

```python demo
rx.ui.flex(
    rx.ui.card("Size 1", size="1"),
    rx.ui.card("Size 2", size="2"),
    rx.ui.card("Size 3", size="3"),
    spacing="3",
    align="start",
)
```

```python test
def test_ui_card_sizes(demo):
    cards = demo.locator(":scope > div > div")
    expect(cards).to_have_text(["Size 1", "Size 2", "Size 3"])
    paddings = cards.evaluate_all(
        "els => els.map(el => getComputedStyle(el).paddingTop)"
    )
    assert paddings == ["12px", "16px", "24px"]
```

## As a Link

With `as_child`, the card styles the element it wraps, such as a link, instead
of rendering its own `div`.

```python demo
rx.ui.card(
    rx.ui.link(rx.ui.text("A card that is a link", weight="bold"), href="#as-a-link"),
    as_child=True,
    style={"max_width": "360px"},
)
```

```python test
def test_ui_card_as_link(demo, page):
    link = demo.get_by_role("link", name="A card that is a link")
    expect(link).to_have_attribute("href", "/docs/library/layout/card/ui/#as-a-link")
    # The card styles the link itself.
    expect(demo.locator(":scope > *")).to_have_count(1)
    expect(link).to_have_css("max-width", "360px")
    expect(link).to_have_css("padding-top", "12px")
    start = page.url
    link.click()
    expect(page).to_have_url(start + "#as-a-link")
```
