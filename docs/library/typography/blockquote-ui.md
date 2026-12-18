---
components:
  - rx.ui.blockquote
---
```python exec
import reflex as rx
```

# Blockquote

`rx.ui.blockquote` takes the props of `rx.blockquote` and renders a `blockquote` element whose styles are compiled at build time. The [API reference](#api-reference) below lists the props of each part, its events with what their handlers receive, and the element it renders; [rx.ui](/rx-ui/overview/) covers installing the package.

## Basic Example

```python demo
rx.ui.blockquote("Perfect typography is certainly the most elusive of all arts.")
```

```python test
def test_ui_blockquote_renders_quote(demo):
    quote = demo.get_by_role("blockquote")
    expect(quote).to_have_text(
        "Perfect typography is certainly the most elusive of all arts."
    )
    expect(quote).to_have_css("font-size", "16px")
```

## Size and Color

```python demo
rx.ui.flex(
    rx.ui.blockquote("Size 2", size="2"),
    rx.ui.blockquote("Size 5", size="5"),
    rx.ui.blockquote("Cyan", color_scheme="cyan"),
    direction="column",
    spacing="3",
)
```

```python test
def test_ui_blockquote_sizes_and_color(demo):
    quotes = demo.get_by_role("blockquote")
    expect(quotes).to_have_text(["Size 2", "Size 5", "Cyan"])
    for index, size in enumerate(["14px", "20px", "16px"]):
        expect(quotes.nth(index)).to_have_css("font-size", size)
    expect(quotes.nth(2)).to_have_css("border-left-color", "rgba(0, 167, 193, 0.384)")
```
