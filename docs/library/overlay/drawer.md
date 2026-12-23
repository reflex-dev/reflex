---
components:
  - rx.drawer.root
  - rx.drawer.trigger
  - rx.drawer.overlay
  - rx.drawer.portal
  - rx.drawer.content
  - rx.drawer.close
meta_description: "Build slide-out panels and sidebars in Python with Reflex. rx.drawer creates accessible drawers from any screen edge, with state control and overlays."

only_low_level:
  - True

DrawerRoot: |
  lambda **props: rx.drawer.root(
      rx.drawer.trigger(rx.button("Open Drawer")),
      rx.drawer.overlay(z_index="5"),
      rx.drawer.portal(
          rx.drawer.content(
              rx.flex(
                  rx.drawer.close(rx.button("Close")),
              ),
              height="100%",
              width="20em",
              background_color="#FFF"
          ),
      ),
      **props,
  )
---

```python exec
import reflex as rx
```

# Drawer

```python demo
rx.drawer.root(
    rx.drawer.trigger(rx.button("Open Drawer")),
    rx.drawer.overlay(z_index="5"),
    rx.drawer.portal(
        rx.drawer.content(
            rx.flex(
                rx.drawer.close(rx.box(rx.button("Close"))),
                align_items="start",
                direction="column",
            ),
            top="auto",
            right="auto",
            height="100%",
            width="20em",
            padding="2em",
            background_color="#FFF",
            # background_color=rx.color("green", 3)
        )
    ),
    direction="left",
)
```

```python test
def test_drawer_opens_and_closes(demo, page):
    demo.get_by_role("button", name="Open Drawer").click()
    drawer = page.get_by_role("dialog")
    expect(drawer).to_be_visible()
    drawer.get_by_role("button", name="Close").click()
    expect(drawer).to_be_hidden()
```

## Sidebar Menu with a Drawer and State

This example shows how to create a sidebar menu with a drawer. The drawer is opened by clicking a button. The drawer contains links to different sections of the page. When a link is clicked the drawer closes and the page scrolls to the section.

The `rx.drawer.root` component has an `open` prop that is set by the state variable `is_open`, and its `on_open_change` event keeps that variable up to date. Setting the `modal` prop to `False` allows the user to interact with the rest of the page while the drawer is open and allows the page to be scrolled when a user clicks one of the links.

```python demo exec
class DrawerState(rx.State):
    is_open: bool = False

    @rx.event
    def set_is_open(self, value: bool):
        self.is_open = value


def drawer_content():
    return rx.drawer.content(
        rx.flex(
            rx.drawer.close(rx.button("Close")),
            rx.link("Link 1", href="#test1", on_click=DrawerState.set_is_open(False)),
            rx.link("Link 2", href="#test2", on_click=DrawerState.set_is_open(False)),
            align_items="start",
            direction="column",
        ),
        height="100%",
        width="20%",
        padding="2em",
        background_color=rx.color("grass", 7),
    )


def lateral_menu():
    return rx.drawer.root(
        rx.drawer.trigger(rx.button("Open Drawer")),
        rx.drawer.overlay(),
        rx.drawer.portal(drawer_content()),
        open=DrawerState.is_open,
        on_open_change=DrawerState.set_is_open,
        direction="left",
        modal=False,
    )


def drawer_sidebar():
    return rx.vstack(
        lateral_menu(),
        rx.section(
            rx.heading("Test1", as_="h2", size="8"),
            id="test1",
            height="400px",
        ),
        rx.section(
            rx.heading("Test2", as_="h2", size="8"),
            id="test2",
            height="400px",
        ),
    )
```

```python test
def test_drawer_sidebar_links(demo, page):
    expect(demo.get_by_role("heading")).to_have_text(["Test1", "Test2"])
    demo.get_by_role("button", name="Open Drawer").click()
    drawer = page.get_by_role("dialog")
    expect(drawer.get_by_role("link")).to_have_text(["Link 1", "Link 2"])
    drawer.get_by_role("link", name="Link 2").click()
    expect(drawer).to_be_hidden()
    expect(page).to_have_url(re.compile(r"#test2$"))
```
