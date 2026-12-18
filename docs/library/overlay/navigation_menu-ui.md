---
components:
  - rx.ui.navigation_menu.root
  - rx.ui.navigation_menu.list
  - rx.ui.navigation_menu.item
  - rx.ui.navigation_menu.trigger
  - rx.ui.navigation_menu.content
  - rx.ui.navigation_menu.link
  - rx.ui.navigation_menu.link_icon
  - rx.ui.navigation_menu.viewport
  - rx.ui.navigation_menu.indicator
---
```python exec
import reflex as rx
```

# Navigation Menu

`rx.ui.navigation_menu` is a site's navigation: plain links, and triggers that show panels of links. It renders the parts of a UI SDK navigation menu, whose styles are compiled at build time: UI SDK opens a panel on a press or when the pointer rests on its trigger, moves between the triggers with the arrow keys, closes the panel on Escape, on a press outside and on a link, places it beside its trigger, and marks the current page with `aria-current="page"`. It follows the disclosure navigation pattern: for a menu of actions, use [dropdown menu](/library/overlay/dropdown-menu/ui/). [rx.ui](/rx-ui/overview/) covers installing the package.

## Parts

| Part | Renders | Does |
| --- | --- | --- |
| `rx.ui.navigation_menu.root` | a `nav` | Holds which item is open. Name it with `aria_label`. |
| `rx.ui.navigation_menu.list` | a `ul` | The top-level items. |
| `rx.ui.navigation_menu.item` | an `li` | A trigger and its panel, or a plain link. |
| `rx.ui.navigation_menu.trigger` | a `button` | Shows its item's panel, with a chevron that turns over while it is open. |
| `rx.ui.navigation_menu.content` | a `div` | The panel of an item: in the viewport, or a popup beside its trigger without one. |
| `rx.ui.navigation_menu.link` | an `a` | A link: a button of the list, or a row of a panel. With `as_child`, it renders as its child, such as an `rx.link`. |
| `rx.ui.navigation_menu.link_icon` | a `span` | An icon of a link, which lines up the links that have one. |
| `rx.ui.navigation_menu.viewport` | a `div` | The one popup that holds whichever panel is open, and follows its size. Optional. |
| `rx.ui.navigation_menu.indicator` | a `div` | A line under the open trigger, or the current page's link. Optional. |

## Basic Example

```python demo
rx.ui.navigation_menu.root(
    rx.ui.navigation_menu.list(
        rx.ui.navigation_menu.item(
            rx.ui.navigation_menu.trigger("Products"),
            rx.ui.navigation_menu.content(
                rx.ui.navigation_menu.link(
                    rx.ui.text("Analytics", weight="medium"),
                    rx.ui.text("Measure what matters.", color_scheme="gray", size="1"),
                    href="#analytics",
                ),
                rx.ui.navigation_menu.link(
                    rx.ui.text("Storage", weight="medium"),
                    rx.ui.text("Files and databases.", color_scheme="gray", size="1"),
                    href="#storage",
                ),
                style={"width": "240px"},
            ),
        ),
        rx.ui.navigation_menu.item(
            rx.ui.navigation_menu.trigger("Learn"),
            rx.ui.navigation_menu.content(
                rx.ui.navigation_menu.link("Guides", href="#guides"),
                rx.ui.navigation_menu.link("Examples", href="#examples"),
                style={"width": "180px"},
            ),
        ),
        rx.ui.navigation_menu.item(
            rx.ui.navigation_menu.link("Blog", href="#blog", current=True),
        ),
    ),
    rx.ui.navigation_menu.viewport(),
    rx.ui.navigation_menu.indicator(),
    aria_label="Main",
)
```

```python test
def test_ui_navigation_menu_panels(demo, page):
    nav = demo.get_by_role("navigation", name="Main")
    expect(nav.get_by_role("listitem")).to_have_count(3)
    blog = nav.get_by_role("link", name="Blog")
    expect(blog).to_have_attribute("aria-current", "page")
    expect(blog).to_have_attribute("href", "#blog")
    products = nav.get_by_role("button", name="Products")
    products.click()
    expect(products).to_have_attribute("aria-expanded", "true")
    expect(nav.get_by_role("link", name=re.compile("^Analytics"))).to_have_text(
        "AnalyticsMeasure what matters."
    )
    panel_links = nav.locator('[data-slot="navigation-menu-content"]').get_by_role(
        "link"
    )
    expect(panel_links).to_have_text([
        "AnalyticsMeasure what matters.",
        "StorageFiles and databases.",
    ])
    expect(panel_links.first).to_have_attribute("href", "#analytics")
    page.keyboard.press("Escape")
    expect(products).to_have_attribute("aria-expanded", "false")
    expect(nav.locator('[data-slot="navigation-menu-content"]')).to_have_count(0)
```

```python test
def test_ui_navigation_menu_hover_and_arrow_keys(demo, page):
    nav = demo.get_by_role("navigation", name="Main")
    learn = nav.get_by_role("button", name="Learn")
    learn.hover()
    expect(learn).to_have_attribute("aria-expanded", "true")
    expect(
        nav.locator('[data-slot="navigation-menu-content"]').get_by_role("link")
    ).to_have_text([
        "Guides",
        "Examples",
    ])
    page.keyboard.press("Escape")
    products = nav.get_by_role("button", name="Products")
    products.focus()
    products.press("ArrowRight")
    expect(learn).to_be_focused()
```

Rest the pointer on Products, or focus it and press Enter. The arrow keys move between the triggers, and Escape closes the panel.

## Without a Viewport

Leave out the viewport, and each panel is a popup of its own beside its trigger. `side`, `align`, `side_offset` and `align_offset` place it.

```python demo
rx.ui.navigation_menu.root(
    rx.ui.navigation_menu.list(
        rx.ui.navigation_menu.item(
            rx.ui.navigation_menu.trigger("Account"),
            rx.ui.navigation_menu.content(
                rx.ui.navigation_menu.link("Profile", href="#profile"),
                rx.ui.navigation_menu.link("Billing", href="#billing"),
                align="start",
            ),
        ),
    ),
    open_on_hover=False,
    aria_label="Account",
)
```

```python test
def test_ui_navigation_menu_without_viewport(demo, page):
    nav = demo.get_by_role("navigation", name="Account")
    trigger = nav.get_by_role("button", name="Account")
    trigger.hover()
    expect(trigger).to_have_attribute("aria-expanded", "false")
    trigger.click()
    expect(trigger).to_have_attribute("aria-expanded", "true")
    panel = page.locator('[data-slot="navigation-menu-content"]')
    expect(panel.get_by_role("link")).to_have_text(["Profile", "Billing"])
    expect(panel.get_by_role("link", name="Billing")).to_have_attribute(
        "href", "#billing"
    )
    expect(nav.locator('[data-slot="navigation-menu-viewport"]')).to_have_count(0)
    page.mouse.click(5, 5)
    expect(trigger).to_have_attribute("aria-expanded", "false")
```

## Controlled

`value` and `on_value_change` keep the open item in state. An item's `value` names it; `on_value_change` hands over `None` when every panel closes.

```python demo exec
class UINavigationMenuState(rx.State):
    open: str = ""

    @rx.event
    def set_open(self, value: str | None):
        self.open = value or ""


def ui_controlled_navigation_menu():
    return rx.ui.flex(
        rx.ui.text("Open: ", rx.ui.code(UINavigationMenuState.open)),
        rx.ui.navigation_menu.root(
            rx.ui.navigation_menu.list(
                rx.ui.navigation_menu.item(
                    rx.ui.navigation_menu.trigger("Docs"),
                    rx.ui.navigation_menu.content(
                        rx.ui.navigation_menu.link("Getting started", href="#start"),
                    ),
                    value="docs",
                ),
                rx.ui.navigation_menu.item(
                    rx.ui.navigation_menu.trigger("Community"),
                    rx.ui.navigation_menu.content(
                        rx.ui.navigation_menu.link("Forum", href="#forum"),
                    ),
                    value="community",
                ),
            ),
            rx.ui.navigation_menu.viewport(),
            value=UINavigationMenuState.open,
            on_value_change=UINavigationMenuState.set_open,
            aria_label="Site",
        ),
        direction="column",
        spacing="3",
    )
```

```python test
def test_ui_navigation_menu_controlled(demo, page):
    nav = demo.get_by_role("navigation", name="Site")
    open_item = demo.get_by_role("paragraph")
    expect(open_item).to_have_text("Open:")
    nav.get_by_role("button", name="Docs").click()
    expect(open_item).to_have_text("Open: docs")
    expect(nav.get_by_role("link", name="Getting started")).to_be_visible()
    nav.get_by_role("button", name="Community").click()
    expect(open_item).to_have_text("Open: community")
    expect(nav.get_by_role("link", name="Forum")).to_be_visible()
    page.keyboard.press("Escape")
    expect(open_item).to_have_text("Open:")
    expect(nav.get_by_role("button", name="Community")).to_have_attribute(
        "aria-expanded", "false"
    )
```

## Vertical

A vertical menu moves between its items with the up and down arrows, and opens its panels at the inline end.

```python demo
rx.ui.navigation_menu.root(
    rx.ui.navigation_menu.list(
        rx.ui.navigation_menu.item(
            rx.ui.navigation_menu.link("Overview", href="#overview", current=True)
        ),
        rx.ui.navigation_menu.item(
            rx.ui.navigation_menu.trigger("Settings"),
            rx.ui.navigation_menu.content(
                rx.ui.navigation_menu.link("Members", href="#members"),
                rx.ui.navigation_menu.link("Security", href="#security"),
            ),
        ),
    ),
    orientation="vertical",
    size="1",
    aria_label="Sidebar",
    style={"width": "160px"},
)
```

```python test
def test_ui_navigation_menu_vertical(demo, page):
    nav = demo.get_by_role("navigation", name="Sidebar")
    expect(nav.get_by_role("list")).to_have_attribute("data-orientation", "vertical")
    overview = nav.get_by_role("link", name="Overview")
    expect(overview).to_have_attribute("aria-current", "page")
    settings = nav.get_by_role("button", name="Settings")
    overview.focus()
    overview.press("ArrowDown")
    expect(settings).to_be_focused()
    settings.press("Enter")
    panel = page.locator('[data-slot="navigation-menu-content"]')
    expect(panel.get_by_role("link")).to_have_text(["Members", "Security"])
    settings_box = settings.bounding_box()
    panel_box = panel.bounding_box()
    assert panel_box["x"] >= settings_box["x"] + settings_box["width"]
```

## Props and Events

| Prop | On | Type | Does |
| --- | --- | --- | --- |
| `value` | root | `str \| None` | The open item's value, with `on_value_change`. `None` closes every panel. |
| `default_value` | root | `str \| None` | The item open at first. |
| `delay` | root | `int` | Milliseconds the pointer rests on a trigger before its panel opens. |
| `close_delay` | root | `int` | Milliseconds before the open panel closes once the pointer leaves. |
| `open_on_hover` | root | `bool` | Whether resting the pointer on a trigger opens its panel. |
| `close_on_select` | root, link | `bool` | Whether pressing a link closes the menu. |
| `orientation` | root | `"horizontal"`, `"vertical"` | Which arrow keys move between the items, and the side panels open on. |
| `size` | root | `"1"`, `"2"` | The size of the triggers, the links and the panels. |
| `color_scheme` | root | an accent color | The color of the current page's link and of the indicator. |
| `value` | item | `str` | Names the item. Generated when left out. |
| `disabled` | trigger | `bool` | Stops the trigger from opening its panel. |
| `side`, `align` | content, viewport | `"top"`... , `"start"`... | Where the popup opens beside the trigger. |
| `side_offset`, `align_offset` | content, viewport | `int` | The gap from the trigger, and the shift along it, in pixels. |
| `collision_padding`, `arrow_padding` | content, viewport | `int` | The room kept from the edges of the viewport, and of an arrow from the corners. |
| `anchor` | content, viewport | `str` | A CSS selector of the element to place it against. |
| `keep_mounted` | content | `bool` | Keep a closed panel in the page, for crawlers and the server's HTML. |
| `hidden_until_found` | content | `bool` | Keep a closed panel findable by the browser's find in page. |
| `current` | link | `bool` | Whether the link is the current page. |
| `as_child` | link | `bool` | Render as the only child, such as an `rx.link`. |
| `mirror` | link_icon | `bool` | Flip the icon in right-to-left text. |

| Event | On | Receives |
| --- | --- | --- |
| `on_value_change` | root | the open item's value, or `None` |
| `on_open_change_complete` | root | whether a panel is open, once the animation has finished |

## Styling

Each part keeps UI SDK's `data-slot` (`navigation-menu`, `navigation-menu-list`, `navigation-menu-item`, `navigation-menu-trigger`, `navigation-menu-content`, `navigation-menu-link`, `navigation-menu-link-icon`, `navigation-menu-viewport`, `navigation-menu-indicator`) and its state attributes: `data-open` and `data-closed`, `data-orientation`, `data-current` on the current page's link, `data-motion` on a panel while another takes over, and `data-side` and `data-align` on a placed popup. The viewport sizes itself with `--viewport-width` and `--viewport-height`, and the indicator sits under the active item with `--active-item-left` and `--active-item-width`.

```python demo
rx.ui.navigation_menu.root(
    rx.ui.navigation_menu.list(
        rx.ui.navigation_menu.item(
            rx.ui.navigation_menu.link("Home", href="#home", current=True)
        ),
        rx.ui.navigation_menu.item(
            rx.ui.navigation_menu.link("Pricing", href="#pricing")
        ),
    ),
    rx.ui.navigation_menu.indicator(style={"height": "3px"}),
    color_scheme="crimson",
    aria_label="Marketing",
)
```

```python test
def test_ui_navigation_menu_indicator_style(demo):
    nav = demo.get_by_role("navigation", name="Marketing")
    expect(nav.get_by_role("link")).to_have_text(["Home", "Pricing"])
    expect(nav.get_by_role("link", name="Home")).to_have_attribute(
        "aria-current", "page"
    )
    expect(nav.get_by_role("link", name="Pricing")).not_to_have_attribute(
        "aria-current", "page"
    )
    expect(nav.locator('[data-slot="navigation-menu-indicator"]')).to_have_css(
        "height", "3px"
    )
```
