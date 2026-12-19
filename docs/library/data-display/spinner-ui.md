---
components:
  - rx.ui.spinner
---
```python exec
import reflex as rx
```

# Spinner

`rx.ui.spinner` takes the props of `rx.spinner` and renders an animated `span` whose styles are compiled at build time. The [API reference](#api-reference) below lists the props of each part, its events with what their handlers receive, and the element it renders; [rx.ui](/rx-ui/overview/) covers installing the package.

## Basic Example

```python demo
rx.ui.flex(
    rx.ui.spinner(size="1"),
    rx.ui.spinner(size="2"),
    rx.ui.spinner(size="3"),
    spacing="4",
    align="center",
)
```

```python test
def test_ui_spinner_sizes(demo):
    spinners = demo.locator(":scope > div > span")
    expect(spinners).to_have_count(3)
    for index in range(3):
        expect(spinners.nth(index).locator(":scope > span")).to_have_count(8)
    widths = spinners.evaluate_all(
        "els => els.map(el => el.getBoundingClientRect().width)"
    )
    assert widths[0] < widths[1] < widths[2]
```

## Around Content

With children, `loading` chooses between them and the spinner: the spinner
shows while `loading=True`, and the children otherwise.

```python demo
rx.ui.flex(
    rx.ui.spinner(rx.ui.badge("Ready"), loading=False),
    rx.ui.spinner(rx.ui.badge("Ready"), loading=True),
    spacing="4",
    align="center",
)
```

```python test
def test_ui_spinner_around_content(demo):
    ready = demo.get_by_text("Ready", exact=True)
    expect(ready).to_have_count(2)
    # Not loading: the badge shows.
    expect(ready.first).to_be_visible()
    # Loading: the spinner shows over the badge it hides.
    expect(ready.nth(1)).to_be_hidden()
    spinner = demo.locator(":scope > div > span").nth(1)
    expect(
        spinner.locator(":scope > span").nth(1).locator("span > span")
    ).to_have_count(8)
```
