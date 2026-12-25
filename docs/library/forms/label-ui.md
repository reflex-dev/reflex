---
components:
  - rx.ui.label
---

```python exec
import reflex as rx
```

# Label

`rx.ui.label` renders UI SDK's `Label`: a native `label` that names any
control, a radio group or a slider among them, and reaches it on a press. A
press focuses the control, or checks it, as a native label does for an input.
See [rx.ui](/rx-ui/overview/) for how to install the package and opt in.

## Basic Example

Point `html_for` at the `id` of the control.

```python demo
rx.ui.flex(
    rx.ui.label("Volume", html_for="volume"),
    rx.ui.slider(id="volume", default_value=75),
    direction="column",
    spacing="2",
)
```

```python test
def test_ui_label_focuses_slider(demo, page):
    slider = demo.get_by_role("slider", name="Volume")
    expect(slider).to_have_value("75")
    demo.get_by_text("Volume", exact=True).click()
    expect(slider).to_be_focused()
    page.keyboard.press("ArrowRight")
    expect(slider).to_have_value("76")
    expect(slider).to_have_attribute("aria-valuetext", "76")
```

Press Volume, then use the arrow keys: the thumb moves, and a screen reader
reads it as Volume. A label reaches the controls rendered from UI SDK's parts,
such as a slider or a select; a native input it reaches as a native label does.

## Wrapping a Control

Put the control inside the label instead, and it needs no `id`.

```python demo
rx.ui.label(rx.ui.switch(), "Email me product updates")
```

```python test
def test_ui_label_wraps_switch(demo):
    switch = demo.get_by_role("switch", name="Email me product updates")
    expect(switch).not_to_be_checked()
    demo.get_by_text("Email me product updates", exact=True).click()
    expect(switch).to_be_checked()
    demo.get_by_text("Email me product updates", exact=True).click()
    expect(switch).not_to_be_checked()
```

## Sizes, Weights and Colors

`size` is `"1"`, `"2"` (the default) or `"3"`, the sizes of a control's text.
`weight` is `"light"`, `"regular"`, `"medium"` (the default) or `"bold"`.
`color_scheme` prints it in an accent color, and `high_contrast` in that
color's darkest step.

```python demo
rx.ui.flex(
    rx.ui.label("Size 1", size="1"),
    rx.ui.label("Size 2", size="2"),
    rx.ui.label("Size 3", size="3", weight="bold"),
    rx.ui.label("Ruby", color_scheme="ruby"),
    rx.ui.label("Ruby, high contrast", color_scheme="ruby", high_contrast=True),
    direction="column",
    spacing="2",
)
```

```python test
def test_ui_label_sizes_weights_and_colors(demo):
    labels = demo.locator("label")
    expect(labels).to_have_text([
        "Size 1",
        "Size 2",
        "Size 3",
        "Ruby",
        "Ruby, high contrast",
    ])
    for label in labels.all():
        expect(label).to_have_attribute("data-slot", "label")
    sizes = [
        float(label.evaluate("el => getComputedStyle(el).fontSize")[:-2])
        for label in labels.all()[:3]
    ]
    assert sizes == sorted(set(sizes)), sizes
    expect(labels.nth(0)).to_have_css("font-weight", "500")
    expect(labels.nth(2)).to_have_css("font-weight", "700")

    def color(value):
        return demo.evaluate(
            """(el, value) => {
                const probe = document.createElement("span");
                probe.style.color = value;
                el.appendChild(probe);
                const color = getComputedStyle(probe).color;
                probe.remove();
                return color;
            }""",
            value,
        )

    expect(labels.nth(3)).to_have_css("color", color("var(--ruby-a11)"))
    expect(labels.nth(4)).to_have_css("color", color("var(--ruby-12)"))
```

## Styling

The label renders a `label` with a `data-slot` of `label`, for styles of your
own. A control that has an `aria_label` or an `aria_labelledby` of its own keeps
that name, and a press on the label of a disabled control does nothing.
