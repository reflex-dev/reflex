```python exec
import reflex as rx
```

# UI Overview

Build a page by nesting components inside one another. Start with a line of text, combine several components into a form, then give the page a URL.

## Component Basics

Components are made up of children and props.

```md definition
# Children

- Text or other Reflex components nested inside a component.
- Passed as **positional arguments**.

# Props

- Attributes that affect the behavior and appearance of a component.
- Passed as **keyword arguments**.
```

For example, `rx.text` takes the text to display as its first argument.

```python demo
rx.text("Hello World!", color="blue", font_size="1.5em")
```

Here `"Hello World!"` is the child text to display, while `color` and `font_size` are props that modify the appearance of the text.

You can also pass numbers and other simple Python values as children.

## Another Example

Use `rx.vstack` to arrange a heading, an input, and a checkbox vertically. Each child keeps its own props.

```python demo
rx.vstack(
    rx.heading("Sample Form", as_="h2"),
    rx.input(placeholder="Name"),
    rx.checkbox("Subscribe to Newsletter"),
)
```

The `placeholder` prop tells the input what to display before the user types. Styling props like `color` work across many components. Look up the props for each component in the [component library](/docs/library/).

## Pages

Reflex apps are organized into pages, each of which maps to a different URL.

Pages are defined as functions that return a component. By default, the function name will be used as the path, but you can also specify a route explicitly.

```python
def index():
    return rx.text("Root Page")


def about():
    return rx.text("About Page")


app = rx.App()
app.add_page(index, route="/")
app.add_page(about, route="/about")
```

````md guide-callout tip
### Check both routes

Run `reflex run`. With the default port, `http://localhost:3000/` should show **Root Page** and `http://localhost:3000/about` should show **About Page**.
````

````md guide-cards panels-top-left code
[Arrange components](/docs/styling/layout/)

Choose a container for rows, columns, or a grid.

[Customize components](/docs/components/props/)

Use props to change appearance and behavior.
````
