---
components:
  - rx.ui.link
---
```python exec
import reflex as rx
```

# Link

`rx.ui.link` takes the props of `rx.link` and renders an `a` element; a relative `href` navigates in the app as `rx.link` does, whose styles are compiled at build time. The [API reference](#api-reference) below lists the props of each part, its events with what their handlers receive, and the element it renders; [rx.ui](/rx-ui/overview/) covers installing the package.

## Basic Example

```python demo
rx.ui.flex(
    rx.ui.link("Reflex docs", href="/getting-started/introduction/"),
    rx.ui.link("GitHub", href="https://github.com/reflex-dev/reflex", is_external=True),
    spacing="4",
)
```

```python test
def test_ui_link_internal_and_external(demo):
    links = demo.get_by_role("link")
    expect(links).to_have_text(["Reflex docs", "GitHub"])
    expect(links.first).to_have_attribute("href", "/docs/getting-started/introduction/")
    expect(links.first).not_to_have_attribute("target", "_blank")
    expect(links.last).to_have_attribute("href", "https://github.com/reflex-dev/reflex")
    expect(links.last).to_have_attribute("target", "_blank")
```

## Underline and Color

```python demo
rx.ui.flex(
    rx.ui.link("Auto", href="#underline-and-color", underline="auto"),
    rx.ui.link("Hover", href="#underline-and-color", underline="hover"),
    rx.ui.link("Always", href="#underline-and-color", underline="always"),
    rx.ui.link("Crimson", href="#underline-and-color", color_scheme="crimson"),
    spacing="4",
)
```

```python test
def test_ui_link_underline_and_color(demo, page):
    links = demo.get_by_role("link")
    expect(links).to_have_text(["Auto", "Hover", "Always", "Crimson"])
    for index in range(4):
        expect(links.nth(index)).to_have_attribute(
            "href", "/docs/library/typography/link/ui/#underline-and-color"
        )
    expect(links.nth(1)).to_have_css("text-decoration-line", "none")
    expect(links.nth(2)).to_have_css("text-decoration-line", "underline")
    links.nth(1).hover()
    expect(links.nth(1)).to_have_css("text-decoration-line", "underline")
```
