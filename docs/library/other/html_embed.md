---
components:
  - rx.html
---

```python exec
import reflex as rx
```

# HTML Embed

The HTML component can be used to render raw HTML code.

Before you reach for this component, consider using Reflex's raw HTML element support instead.

```python demo
rx.vstack(
    rx.html("<h2>Hello World</h2>"),
    rx.html("<h3>Hello World</h3>"),
    rx.html("<h4>Hello World</h4>"),
    rx.html("<h5>Hello World</h5>"),
    rx.html("<h6>Hello World</h6>"),
)
```

```python test
def test_html_embed_headings(demo):
    for level in range(2, 7):
        expect(demo.get_by_role("heading", level=level)).to_have_text("Hello World")
```

```md alert
# Missing Styles?

Reflex uses Radix-UI and tailwind for styling, both of which reset default styles for headings.
If you are using the html component and want pretty default styles, consider setting `class_name='prose'`, adding `@tailwindcss/typography` package to `frontend_packages` and enabling it via `tailwind` config in `rxconfig.py`. See the [Tailwind docs](/docs/styling/overview/) for an example of adding this plugin.
```

In this example, we render an image.

```python demo
rx.html(
    "<img src='https://web.reflex-assets.dev/other/reflex_banner.png' alt='Reflex banner' />"
)
```

```python test
def test_html_embed_image(demo):
    expect(demo.get_by_role("img", name="Reflex banner")).to_have_attribute(
        "src", "https://web.reflex-assets.dev/other/reflex_banner.png"
    )
```

## Sanitizing HTML

HTML that depends on state, such as user input, may contain scripts that run in your users' browsers. When the HTML is a state var, Reflex sanitizes it with [DOMPurify](https://github.com/cure53/DOMPurify), which removes scripts, event handlers, iframes and other markup that can run code, as well as `<style>` elements and `style` attributes. HTML written as a literal string in your app is trusted and renders as is.

Pass `sanitize=True` to sanitize literal HTML too, or `sanitize=False` to render trusted state-dependent HTML unchanged:

```python
rx.html(State.comment)  # sanitized
rx.html(State.trusted_embed, sanitize=False)  # rendered as is
```

Only pass `sanitize=False` when no user can influence the HTML.

Two situations call for setting `sanitize` yourself:

**Use `sanitize=True` when the backend builds the component from user-supplied values.** Inside an event handler or a computed var, a state var is a plain Python string, so `rx.html` sees a literal and trusts it. This applies to any `rx.html` returned from the backend, such as a computed var that returns a component:

```python
class CommentState(rx.State):
    comment: str = ""  # Set from user input.

    @rx.var
    def preview(self) -> rx.Component:
        # self.comment is a plain str here, so sanitize it explicitly.
        return rx.html(self.comment, sanitize=True)
```

**Use `sanitize=False` when rendering HTML from a library that needs its embedded styles or frames.** Sanitizing removes them without an error, so the output renders unstyled, incomplete or empty. Examples are a Matplotlib SVG, which styles its shapes with `style` attributes, a pandas `Styler.to_html()` table, which carries a `<style>` element, and a Folium map or video embed, which is an iframe. A `<script>` element is kept too, but the browser does not run scripts inserted this way in either mode, so script-drawn output such as Plotly's `fig.to_html()` belongs in an iframe, or in `rx.plotly`. Do this only when no user-supplied text reaches that output unescaped.

```python
rx.html(State.chart_svg, sanitize=False)  # HTML your own code generated.
```
