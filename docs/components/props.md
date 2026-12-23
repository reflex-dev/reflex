```python exec
import reflex as rx
```

# Props

Props modify the behavior and appearance of a component. They are passed in as keyword arguments to a component.

## Component Props

There are props that are shared between all components, but each component can also define its own props.

For example, the `rx.image` component has a `src` prop that specifies the URL of the image to display and an `alt` prop that specifies the alternate text for the image.

```python demo
rx.image(
    src="https://web.reflex-assets.dev/other/logo.jpg",
    alt="Reflex Logo",
)
```

```python test
def test_image_props(demo):
    expect(demo.get_by_role("img", name="Reflex Logo")).to_have_attribute(
        "src", "https://web.reflex-assets.dev/other/logo.jpg"
    )
```

Check the docs for the component you are using to see what props are available and how they affect the component (see the `rx.image` [reference](/docs/library/media/image/#api-reference) page for example).

## Common Props

Components support many standard HTML properties as props. For example: the HTML [id](https://developer.mozilla.org/en-US/docs/Web/API/Element/id) property is exposed directly as the prop `id`. The HTML [className](https://developer.mozilla.org/en-US/docs/Web/API/Element/className) property is exposed as the prop `class_name` (note the Pythonic snake_casing!).

```python demo
rx.box(
    "Hello World",
    id="box-id",
    class_name=[
        "class-name-1",
        "class-name-2",
    ],
)
```

```python test
def test_box_id_and_class_names(demo):
    box = demo.locator("#box-id")
    expect(box).to_have_text("Hello World")
    expect(box).to_contain_class("class-name-1 class-name-2")
```

In the example above, the `class_name` prop of the `rx.box` component is assigned a list of class names. This means the `rx.box` component will be styled with the CSS classes `class-name-1` and `class-name-2`.

## Style Props

In addition to component-specific props, most built-in components support a full range of style props. You can use any [CSS property](https://developer.mozilla.org/en-US/docs/Web/CSS/Reference/Properties) to style a component.

```python demo
rx.button(
    "Fancy Button",
    border_radius="1em",
    box_shadow="rgba(151, 65, 252, 0.8) 0 15px 30px -10px",
    background_image="linear-gradient(144deg,#AF40FF,#5B42F3 50%,#00DDEB)",
    box_sizing="border-box",
    color="white",
    opacity=1,
)
```

```python test
def test_fancy_button_styles(demo):
    button = demo.get_by_role("button", name="Fancy Button")
    expect(button).to_have_css("color", "rgb(255, 255, 255)")
    expect(button).to_have_css(
        "background-image",
        "linear-gradient(144deg, rgb(175, 64, 255), rgb(91, 66, 243) 50%, rgb(0, 221, 235))",
    )
```

See the [styling docs](/docs/styling/overview/) to learn more about customizing the appearance of your app.

## Binding Props to State

```md alert warning
# Optional: Learn all about [State](/docs/state/overview/) first.
```

Reflex apps define [State](/docs/state/overview/) classes that hold variables that can change over time.

State may be modified in response to things like user input like clicking a button, or in response to events like loading a page.

State vars can be bound to component props, so that the UI always reflects the current state of the app.

Try clicking the badge below to change its color.

```python demo exec
class PropExampleState(rx.State):
    text: str = "Hello World"
    color: str = "plum"

    @rx.event
    def flip_color(self):
        if self.color == "plum":
            self.color = "indigo"
        else:
            self.color = "plum"


def index():
    return rx.button(
        PropExampleState.text,
        color_scheme=PropExampleState.color,
        on_click=PropExampleState.flip_color,
    )
```

```python test
def test_state_var_prop_flips_color(demo):
    button = demo.get_by_role("button", name="Hello World")
    expect(button).to_have_attribute("data-accent-color", "plum")
    button.click()
    expect(button).to_have_attribute("data-accent-color", "indigo")
    button.click()
    expect(button).to_have_attribute("data-accent-color", "plum")
```

In this example, the `color_scheme` prop is bound to the `color` state var.

When the `flip_color` event handler is called, the `color` var is updated, and the `color_scheme` prop is updated to match.
