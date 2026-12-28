---
components:
  - rx.ui.text
  - rx.ui.text.em
  - rx.ui.text.kbd
  - rx.ui.text.quote
  - rx.ui.text.span
  - rx.ui.text.strong
---
```python exec
import reflex as rx
```

# Text

`rx.ui.text` takes the props of `rx.text` and renders a `p`, or the element `as_` names, whose styles are compiled at build time. The [API reference](#api-reference) below lists the props of each part, its events with what their handlers receive, and the element it renders; [rx.ui](/rx-ui/overview/) covers installing the package.

## Basic Example

```python demo
rx.ui.text("The quick brown fox jumps over the lazy dog.")
```

```python test
def test_ui_text_renders_paragraph(demo):
    text = demo.get_by_role("paragraph")
    expect(text).to_have_text("The quick brown fox jumps over the lazy dog.")
    expect(text).to_have_css("font-size", "16px")
```

## As Another Element

```python demo
rx.ui.flex(
    rx.ui.text("A paragraph.", as_="p"),
    rx.ui.text("A div.", as_="div"),
    rx.ui.text("A label.", as_="label"),
    direction="column",
    spacing="2",
)
```

```python test
def test_ui_text_as_other_elements(demo):
    for text, tag in [("A paragraph.", "P"), ("A div.", "DIV"), ("A label.", "LABEL")]:
        expect(demo.get_by_text(text, exact=True)).to_have_js_property("tagName", tag)
```

`rx.ui.text(as_="label", html_for=...)` renders `for` on the label, so
clicking the label focuses its control; `rx.text` passes `html_for` on as a
CSS key, which the browser ignores.

## Size, Weight and Color

```python demo
rx.ui.flex(
    rx.ui.text("Size 1", size="1"),
    rx.ui.text("Size 3", size="3"),
    rx.ui.text("Size 6", size="6"),
    rx.ui.text("Bold", weight="bold"),
    rx.ui.text("Crimson", color_scheme="crimson"),
    rx.ui.text("Gray, high contrast", color_scheme="gray", high_contrast=True),
    direction="column",
    spacing="1",
)
```

```python test
def test_ui_text_size_weight_and_color(demo):
    texts = demo.get_by_role("paragraph")
    expect(texts).to_have_text([
        "Size 1",
        "Size 3",
        "Size 6",
        "Bold",
        "Crimson",
        "Gray, high contrast",
    ])
    for index, size in enumerate(["12px", "16px", "24px"]):
        expect(texts.nth(index)).to_have_css("font-size", size)
    expect(texts.nth(3)).to_have_css("font-weight", "700")
    expect(texts.nth(0)).to_have_css("font-weight", "400")
```

## Truncate and Wrap

`truncate=True` keeps the text to one line and ends it in an ellipsis where it
overflows. `wrap` sets how it wraps: `"wrap"`, `"nowrap"`, `"pretty"` (no lone
word on the last line) or `"balance"` (lines of even length), one per
breakpoint if you like. `rx.ui.heading`, `rx.ui.link`, `rx.ui.code`,
`rx.ui.blockquote` and the titles and descriptions of dialogs take them too;
`rx.text` passes both on as CSS keys, which the browser ignores.

```python demo
rx.ui.flex(
    rx.ui.text(
        "A line too long for its box ends in an ellipsis.",
        truncate=True,
        max_width="16em",
    ),
    rx.ui.text(
        "A balanced block of text keeps its lines of about the same length.",
        wrap="balance",
        max_width="16em",
    ),
    direction="column",
    spacing="2",
)
```

```python test
def test_ui_text_truncate_and_wrap(demo):
    texts = demo.get_by_role("paragraph")
    expect(texts).to_have_text([
        "A line too long for its box ends in an ellipsis.",
        "A balanced block of text keeps its lines of about the same length.",
    ])
    expect(texts.first).to_have_css("text-overflow", "ellipsis")
    expect(texts.first).to_have_css("white-space", "nowrap")
    expect(texts.last).to_have_css("text-wrap", "balance")
```

## Inline Elements

```python demo
rx.ui.text(
    "Press ",
    rx.ui.text.kbd("Ctrl"),
    " + ",
    rx.ui.text.kbd("K"),
    " to ",
    rx.ui.text.strong("search"),
    ", or read ",
    rx.ui.text.em("the docs"),
    ": ",
    rx.ui.text.quote("Web apps in pure Python"),
    ".",
)
```

```python test
def test_ui_text_inline_elements(demo):
    text = demo.get_by_role("paragraph")
    expect(text).to_have_text(
        "Press Ctrl + K to search, or read the docs: Web apps in pure Python."
    )
    expect(text.locator("kbd")).to_have_text(["Ctrl", "K"])
    expect(text.locator("strong")).to_have_text("search")
    expect(text.locator("em")).to_have_text("the docs")
    expect(text.locator("q")).to_have_text("Web apps in pure Python")
```
