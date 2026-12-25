---
components:
  - rx.markdown
---

```python exec
import reflex as rx
```

# Markdown

The `rx.markdown` component can be used to render markdown text.
It is based on [Github Flavored Markdown](https://github.github.com/gfm/).

```python demo
rx.vstack(
    rx.markdown("## Hello World!"),
    rx.markdown("### Hello World!"),
    rx.markdown("#### Hello World!"),
    rx.markdown("Support us on [Github](https://github.com/reflex-dev/reflex)."),
    rx.markdown("Use `reflex deploy` to deploy your app with **a single command**."),
)
```

```python test
def test_markdown_basic_elements(demo):
    for level in (2, 3, 4):
        expect(demo.get_by_role("heading", level=level)).to_have_text("Hello World!")
    expect(demo.get_by_role("link", name="Github")).to_have_attribute(
        "href", "https://github.com/reflex-dev/reflex"
    )
    expect(demo.locator("code")).to_have_text("reflex deploy")
    expect(demo.locator("strong")).to_have_text("a single command")
```

## Math Equations

You can render math equations using LaTeX.
For inline equations, surround the equation with `$`:

```python demo
rx.markdown("Pythagorean theorem: $a^2 + b^2 = c^2$.")
```

```python test
def test_markdown_inline_math(demo):
    expect(demo.locator(".katex")).to_be_visible()
    expect(demo.locator(".katex annotation")).to_have_text("a^2 + b^2 = c^2")
```

```md alert warning
# Escaping dollar signs
Because `$` is used as the math delimiter, any pair of `$` characters in the content is interpreted as an inline LaTeX equation — the text between them may disappear or render as a garbled formula. This commonly affects prices and other monetary values, especially in dynamic content such as streamed LLM output. To render literal dollar signs, escape them before passing the text to `rx.markdown`, e.g. `content.replace("$", "\\$")`.
```

## Syntax Highlighting

You can render code blocks with syntax highlighting using the \`\`\`{language} syntax:

````python demo
rx.markdown(
    r"""
```python
import reflex as rx
from .pages import index

app = rx.App()
app.add_page(index)
```
"""
)
````

```python test
def test_markdown_code_block(demo):
    expect(demo.locator("pre code")).to_have_text(
        "import reflex as rx\nfrom .pages import index\n\napp = rx.App()\napp.add_page(index)"
    )
```

## Tables

You can render tables using the `|` syntax:

```python demo
rx.markdown(
    """
| Syntax      | Description |
| ----------- | ----------- |
| Header      | Title       |
| Paragraph   | Text        |
"""
)
```

```python test
def test_markdown_table(demo):
    table = demo.get_by_role("table")
    expect(table.get_by_role("columnheader")).to_have_text(["Syntax", "Description"])
    expect(table.get_by_role("cell")).to_have_text([
        "Header",
        "Title",
        "Paragraph",
        "Text",
    ])
```

## Plugins

Plugins can be used to extend the functionality of the markdown renderer.

By default Reflex uses the following plugins:

- `remark-gfm` for Github Flavored Markdown support (`use_gfm`).
- `remark-math` and `rehype-katex` for math equation support (`use_math`, `use_katex`).
- `rehype-unwrap-images` to remove paragraph tags around images (`use_unwrap_images`).
- `rehype-raw` to render raw HTML in markdown (`use_raw`).

These default plugins can be disabled by passing `use_[plugin_name]=False` to the `rx.markdown` component. For example, to disable raw HTML rendering, use `rx.markdown(..., use_raw=False)`.

## Sanitizing Raw HTML

Markdown that depends on state, such as user input or LLM output, may contain HTML that runs scripts in your users' browsers. When the markdown source is a state var, Reflex sanitizes its raw HTML with `rehype-sanitize`, using GitHub's schema: scripts, event handlers, iframes, `style` attributes and other markup outside the schema are removed, and element ids gain a `user-content-` prefix. Markdown written as a literal string in your app is trusted and renders raw HTML as is.

Pass `sanitize=True` to sanitize literal markdown too, or `sanitize=False` to render trusted state-dependent markdown unchanged:

```python
rx.markdown(State.chat_message)  # sanitized
rx.markdown(State.trusted_markdown, sanitize=False)  # rendered as is
```

```python demo
rx.markdown(
    """Here is some **bold** text and an <img src="x" alt="Missing" onerror="alert('XSS Attack!')">.""",
    sanitize=True,
)
```

```python test
def test_markdown_sanitizes_image(demo):
    expect(demo.locator("strong")).to_have_text("bold")
    image = demo.locator("img")
    expect(image).to_have_attribute("src", "x")
    expect(image).not_to_have_attribute("onerror", re.compile(".*"))
```

Only pass `sanitize=False` when no user can influence the markdown.

## Arbitrary Plugins

You can also add arbitrary remark or rehype plugins using the `remark_plugins`
and `rehype_plugins` props in conjunction with the `rx.markdown.plugin` helper.

`rx.markdown.plugin` takes two arguments:

1. The npm package name and version of the plugin (e.g. `remark-emoji@5.0.2`).
2. The named export to use from the plugin (e.g. `remarkEmoji`).

Plugins you pass run after the built-in ones, so rehype plugins see sanitized HTML when sanitizing is on.

### Remark Plugin Example

For example, to add support for emojis using the `remark-emoji` plugin:

```python demo
rx.markdown(
    "Hello :smile:! :rocket: :tada:",
    remark_plugins=[
        rx.markdown.plugin("remark-emoji@5.0.2", "remarkEmoji"),
    ],
)
```

```python test
def test_markdown_remark_emoji(demo):
    expect(demo.locator("p")).to_have_text("Hello 😄! 🚀 🎉")
```

### Plugin Options

Both `remark_plugins` and `rehype_plugins` accept a heterogeneous list of `plugin`
or tuple of `(plugin, options)` in case the plugin requires some kind of special
configuration.

For example, `rehype-slug` is a simple plugin that adds ID attributes to the
headings, but the `rehype-autolink-headings` plugin accepts options to specify
how to render the links to those anchors.

```python demo
rx.markdown(
    """
## Heading 2
### Heading 3
""",
    rehype_plugins=[
        rx.markdown.plugin("rehype-slug@6.0.0", "rehypeSlug"),
        (
            rx.markdown.plugin(
                "rehype-autolink-headings@7.1.0", "rehypeAutolinkHeadings"
            ),
            {
                "behavior": "wrap",
                "properties": {
                    "className": ["heading-link"],
                },
            },
        ),
    ],
)
```

```python test
def test_markdown_autolink_headings(demo):
    for level, slug in [(2, "heading-2"), (3, "heading-3")]:
        heading = demo.get_by_role("heading", level=level)
        expect(heading).to_have_attribute("id", slug)
        link = heading.get_by_role("link")
        expect(link).to_have_attribute("href", f"#{slug}")
        expect(link).to_have_class(re.compile(r"\bheading-link\b"))
```

## Component Map

You can specify which components to use for rendering markdown elements using the
`component_map` prop.

Each key in the `component_map` prop is a markdown element, and the value is
a function that takes the text of the element as input and returns a Reflex component.

```md alert
The `pre` and `a` tags are special cases. In addition to the `text`, they also receive a `props` argument containing additional props for the component.
```

````python demo exec
component_map = {
    "h1": lambda text: rx.heading(text, as_="h2", size="5", margin_y="1em"),
    "h2": lambda text: rx.heading(text, as_="h2", size="3", margin_y="1em"),
    "h3": lambda text: rx.heading(text, as_="h2", size="1", margin_y="1em"),
    "p": lambda text: rx.text(text, color="green", margin_y="1em"),
    "code": lambda text: rx.code(text, color="purple"),
    "pre": lambda text, **props: rx.code_block(
        text, **props, theme=rx.code_block.themes.dark, margin_y="1em"
    ),
    "a": lambda text, **props: rx.link(
        text, **props, color="blue", _hover={"color": "red"}
    ),
}


def index():
    return rx.box(
        rx.markdown(
            r"""
# Hello World!

## This is a Subheader

### And Another Subheader

Here is some `code`:

```python
import reflex as rx

component = rx.text("Hello World!")
```

And then some more text here,
followed by a link to
[Reflex](https://reflex.dev/).
""",
            component_map=component_map,
        )
    )
````

```python test
def test_markdown_component_map(demo):
    expect(demo.get_by_role("heading", level=2)).to_have_text([
        "Hello World!",
        "This is a Subheader",
        "And Another Subheader",
    ])
    expect(demo.get_by_text("And then some more text here")).to_have_css(
        "color", "rgb(0, 128, 0)"
    )
    expect(demo.get_by_role("link", name="Reflex")).to_have_css(
        "color", "rgb(0, 0, 255)"
    )
    expect(demo.locator("code", has_text=re.compile("^code$"))).to_have_css(
        "color", "rgb(128, 0, 128)"
    )
    expect(demo.get_by_text('component = rx.text("Hello World!")')).to_be_visible()
```
