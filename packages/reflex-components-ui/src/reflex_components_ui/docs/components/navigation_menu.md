# rx.ui.navigation_menu

The navigation. Name it with aria_label.

Human docs, with live demos: https://reflex.dev/docs/library/overlay/navigation_menu/ui/

## Example

```python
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

## Parts

| Call | Renders | Goes inside |
| --- | --- | --- |
| `rx.ui.navigation_menu` | UI SDK's `NavigationMenu` `[data-slot="navigation-menu"]` |   |
| `rx.ui.navigation_menu.root` | UI SDK's `NavigationMenu` `[data-slot="navigation-menu"]` |   |
| `rx.ui.navigation_menu.list` | UI SDK's `NavigationMenuList` `[data-slot="navigation-menu-list"]` |   |
| `rx.ui.navigation_menu.item` | UI SDK's `NavigationMenuItem` `[data-slot="navigation-menu-item"]` |   |
| `rx.ui.navigation_menu.trigger` | UI SDK's `NavigationMenuTrigger` `[data-slot="navigation-menu-trigger"]` |   |
| `rx.ui.navigation_menu.content` | UI SDK's `NavigationMenuContent` `[data-slot="navigation-menu-content"]` |   |
| `rx.ui.navigation_menu.link` | UI SDK's `NavigationMenuLink` `[data-slot="navigation-menu-link"]` |   |
| `rx.ui.navigation_menu.link_icon` | UI SDK's `NavigationMenuLinkIcon` `[data-slot="navigation-menu-link-icon"]` |   |
| `rx.ui.navigation_menu.viewport` | UI SDK's `NavigationMenuViewport` `[data-slot="navigation-menu-viewport"]` |   |
| `rx.ui.navigation_menu.indicator` | UI SDK's `NavigationMenuIndicator` `[data-slot="navigation-menu-indicator"]` |   |

## Events

A handler takes the arguments listed, or fewer: `def set_value(self, value: str)`.

| Event | On | Handler receives | Fires |
| --- | --- | --- | --- |
| `on_value_change` | `rx.ui.navigation_menu`, `rx.ui.navigation_menu.root` | `str`, `ChangeDetails` | Fired when an item opens, with its value, or the open one closes, with None. |
| `on_open_change_complete` | `rx.ui.navigation_menu`, `rx.ui.navigation_menu.root` | `bool` | Fired once the menu has finished opening or closing, after its animation. |

## API Reference

### rx.ui.navigation_menu

The navigation. Name it with aria_label.

- Renders: UI SDK's `NavigationMenu` `[data-slot="navigation-menu"]`.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → UI SDK's `NavigationMenu` `[data-slot="navigation-menu"]`.
- Also takes the global HTML attributes (`title`, `tab_index`, `role`, ...), the DOM events (`on_click`, `on_focus`, `on_blur`, ...).

| Prop | Type | Description |
| --- | --- | --- |
| `value` | `str` | The open item's value. Pass it with on_value_change to control the menu. None closes every panel. |
| `default_value` | `str` | The item open at first, when uncontrolled. |
| `delay` | `int` | Milliseconds the pointer rests on a trigger before its panel opens. |
| `close_delay` | `int` | Milliseconds before the open panel closes once the pointer leaves its trigger and the panel. |
| `open_on_hover` | `bool` | Whether resting the pointer on a trigger opens its panel. False makes a click-only menu. |
| `close_on_select` | `bool` | Whether pressing a link closes the menu. A link's own close_on_select wins. |
| `orientation` | `"horizontal" \| "vertical"` | Which arrow keys move between the top-level items, and the side panels open on. |
| `size` | `Responsive["1" \| "2"]` | The size of the triggers, the links and the panels: "1" or "2". |
| `color_scheme` | `AccentColor` | The accent color of the current page's link and of the indicator. |

| Event | Handler receives | Fires |
| --- | --- | --- |
| `on_value_change` | `str`, `ChangeDetails` | Fired when an item opens, with its value, or the open one closes, with None. |
| `on_open_change_complete` | `bool` | Fired once the menu has finished opening or closing, after its animation. |

Styling hooks:

- Selector: `[data-slot="navigation-menu"]`
- `data-orientation` (`horizontal`, `vertical`): Which arrow keys move between the items, and where panels open.
- `data-nested`: Present on a menu inside another menu's content.

### rx.ui.navigation_menu.root

The navigation. Name it with aria_label.

- Renders: UI SDK's `NavigationMenu` `[data-slot="navigation-menu"]`.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → UI SDK's `NavigationMenu` `[data-slot="navigation-menu"]`.
- Also takes the global HTML attributes (`title`, `tab_index`, `role`, ...), the DOM events (`on_click`, `on_focus`, `on_blur`, ...).

| Prop | Type | Description |
| --- | --- | --- |
| `value` | `str` | The open item's value. Pass it with on_value_change to control the menu. None closes every panel. |
| `default_value` | `str` | The item open at first, when uncontrolled. |
| `delay` | `int` | Milliseconds the pointer rests on a trigger before its panel opens. |
| `close_delay` | `int` | Milliseconds before the open panel closes once the pointer leaves its trigger and the panel. |
| `open_on_hover` | `bool` | Whether resting the pointer on a trigger opens its panel. False makes a click-only menu. |
| `close_on_select` | `bool` | Whether pressing a link closes the menu. A link's own close_on_select wins. |
| `orientation` | `"horizontal" \| "vertical"` | Which arrow keys move between the top-level items, and the side panels open on. |
| `size` | `Responsive["1" \| "2"]` | The size of the triggers, the links and the panels: "1" or "2". |
| `color_scheme` | `AccentColor` | The accent color of the current page's link and of the indicator. |

| Event | Handler receives | Fires |
| --- | --- | --- |
| `on_value_change` | `str`, `ChangeDetails` | Fired when an item opens, with its value, or the open one closes, with None. |
| `on_open_change_complete` | `bool` | Fired once the menu has finished opening or closing, after its animation. |

Styling hooks:

- Selector: `[data-slot="navigation-menu"]`
- `data-orientation` (`horizontal`, `vertical`): Which arrow keys move between the items, and where panels open.
- `data-nested`: Present on a menu inside another menu's content.

### rx.ui.navigation_menu.list

The list of the top-level items.

- Renders: UI SDK's `NavigationMenuList` `[data-slot="navigation-menu-list"]`.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → UI SDK's `NavigationMenuList` `[data-slot="navigation-menu-list"]`.
- Also takes the DOM events (`on_click`, `on_focus`, `on_blur`, ...).

Styling hooks:

- Selector: `[data-slot="navigation-menu-list"]`
- `data-orientation` (`horizontal`, `vertical`): Which arrow keys move between the items, and where panels open.
- `data-has-icons`: Present while any link inside holds an icon part, so items without one can line up.
- rx.ui's own styles select it by `[data-orientation='vertical']`.

### rx.ui.navigation_menu.item

An item: a trigger and its panel, or a plain link.

- Renders: UI SDK's `NavigationMenuItem` `[data-slot="navigation-menu-item"]`.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → UI SDK's `NavigationMenuItem` `[data-slot="navigation-menu-item"]`.
- Also takes the DOM events (`on_click`, `on_focus`, `on_blur`, ...).

| Prop | Type | Description |
| --- | --- | --- |
| `value` | `str` | Identifies the item, for value and on_value_change. Generated when left out. |

Styling hooks:

- Selector: `[data-slot="navigation-menu-item"]`
- `data-closed`: Present while the item's panel is closed, including while it animates out.
- `data-open`: Present while the item's panel is open.

### rx.ui.navigation_menu.trigger

The button that shows its item's panel, with a chevron after its text.

- Renders: UI SDK's `NavigationMenuTrigger` `[data-slot="navigation-menu-trigger"]`.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → UI SDK's `NavigationMenuTrigger` `[data-slot="navigation-menu-trigger"]`.
- Also takes the global HTML attributes (`title`, `tab_index`, `role`, ...), the DOM events (`on_click`, `on_focus`, `on_blur`, ...).

| Prop | Type | Description |
| --- | --- | --- |
| `auto_focus` | `bool` | Automatically focuses the button when the page loads |
| `disabled` | `bool` | Stops the trigger from opening its panel. |
| `form` | `str` | Associates the button with a form (by id) |
| `form_action` | `str` | URL to send the form data to (for type="submit" buttons) |
| `form_enc_type` | `str` | How the form data should be encoded when submitting to the server (for type="submit" buttons) |
| `form_method` | `str` | HTTP method to use for sending form data (for type="submit" buttons) |
| `form_no_validate` | `bool` | Bypasses form validation when submitting (for type="submit" buttons) |
| `form_target` | `str` | Specifies where to display the response after submitting the form (for type="submit" buttons) |
| `name` | `str` | Name of the button, used when sending form data |
| `type` | `"button" \| "reset" \| "submit"` | Type of the button (submit, reset, or button) |
| `value` | `float \| int \| str` | Value of the button, used when sending form data |

Styling hooks:

- Selector: `[data-slot="navigation-menu-trigger"]`
- `data-closed`: Present while the item's panel is closed, including while it animates out.
- `data-disabled`: Present when the trigger is disabled.
- `data-open`: Present while the item's panel is open.
- rx.ui's own styles select it by `[data-disabled]`, `[data-current]`, `[data-open]`, `:hover`, `:focus-visible`.

### rx.ui.navigation_menu.content

The panel of an item, shown in the viewport, or beside its trigger without one.

- Renders: UI SDK's `NavigationMenuContent` `[data-slot="navigation-menu-content"]`.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → UI SDK's `NavigationMenuContent` `[data-slot="navigation-menu-content"]`.
- Also takes the DOM events (`on_click`, `on_focus`, `on_blur`, ...).

| Prop | Type | Description |
| --- | --- | --- |
| `side` | `"bottom" \| "left" \| "right" \| "top"` | Which side of the trigger it opens on: below a horizontal menu, at the inline end of a vertical one. Flips when there isn't room. |
| `align` | `"center" \| "end" \| "start"` | How it lines up with the trigger along that side. |
| `side_offset` | `int` | Gap between the trigger and it, in pixels. |
| `align_offset` | `int` | Shift along the trigger, in pixels. |
| `collision_padding` | `int` | Space to keep from the viewport edges, in pixels. |
| `arrow_padding` | `int` | Space to keep between an arrow and the popup's corners, in pixels. |
| `anchor` | `str` | A CSS selector of the element to place it against instead of its trigger. |
| `keep_mounted` | `bool` | Whether the content stays in the page, hidden, while its item is closed, so crawlers and the server's HTML have it. |
| `hidden_until_found` | `bool` | Whether closed content stays findable with hidden="until-found", so find in page opens its item. Implies keep_mounted. |

Styling hooks:

- Selector: `[data-slot="navigation-menu-content"]`
- `data-orientation` (`horizontal`, `vertical`): Which arrow keys move between the items, and where panels open.
- `data-closed`: Present while the item's panel is closed, including while it animates out.
- `data-open`: Present while the item's panel is open.
- `data-starting-style`: Present for the first frame. Style the state you animate from.
- `data-ending-style`: Present while it animates out. Style the state you animate to.
- `data-motion` (`from-start`, `from-end`, `to-start`, `to-end`): Which way the content moves while another item takes over. Order is logical, so in right-to-left layouts the end is on the left.
- `data-side` (`top`, `right`, `bottom`, `left`): Where the viewport, or a content without one, ended up after flipping away from edges.
- `data-align` (`start`, `center`, `end`): How it lines up with the trigger.
- rx.ui's own styles select it by `[data-side='bottom']`, `[data-side='top']`, `[data-side='left']`, `[data-side='right']`, `[data-ending-style]`, `[data-starting-style]`, `[data-motion='from-end']`, `[data-motion='from-start']`, `[data-motion='to-end']`, `[data-motion='to-start']`.

### rx.ui.navigation_menu.link

A link: a button of the list, or a row of a panel. Use as_child to render an rx.link.

- Renders: UI SDK's `NavigationMenuLink` `[data-slot="navigation-menu-link"]`.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → UI SDK's `NavigationMenuLink` `[data-slot="navigation-menu-link"]`.
- Also takes `as_child`, the global HTML attributes (`title`, `tab_index`, `role`, ...), the DOM events (`on_click`, `on_focus`, `on_blur`, ...).

| Prop | Type | Description |
| --- | --- | --- |
| `download` | `bool \| str` | Specifies that the target (the file specified in the href attribute) will be downloaded when a user clicks on the hyperlink. |
| `href` | `str` | Specifies the URL of the page the link goes to |
| `href_lang` | `str` | Specifies the language of the linked document |
| `media` | `str` | Specifies what media/device the linked document is optimized for |
| `ping` | `str` | Specifies which referrer is sent when fetching the resource |
| `referrer_policy` | `"" \| "no-referrer" \| "no-referrer-when-downgrade" \| "origin" \| "origin-when-cross-origin" \| "same-origin" \| "strict-origin" \| "strict-origin-when-cross-origin" \| "unsafe-url"` | Specifies the relationship between the current document and the linked document |
| `rel` | `str` | Specifies the relationship between the linked document and the current document |
| `target` | `"_blank" \| "_parent" \| "_self" \| "_top" \| str` | Specifies where to open the linked document |
| `current` | `bool` | Whether the link is the current page. Sets aria-current="page" and data-current. |
| `close_on_select` | `bool` | Whether pressing the link closes the menu. Overrides the menu's close_on_select. |

Styling hooks:

- Selector: `[data-slot="navigation-menu-link"]`
- `data-has-icon`: Present on a link while it holds an icon part.
- rx.ui's own styles select it by `[data-disabled]`, `[data-current]`, `[data-open]`, `:hover`, `:focus-visible`, `[data-highlighted]`.

### rx.ui.navigation_menu.link_icon

An icon of a link, which lines up the links that have one.

- Renders: UI SDK's `NavigationMenuLinkIcon` `[data-slot="navigation-menu-link-icon"]`.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → UI SDK's `NavigationMenuLinkIcon` `[data-slot="navigation-menu-link-icon"]`.
- Also takes the DOM events (`on_click`, `on_focus`, `on_blur`, ...).

| Prop | Type | Description |
| --- | --- | --- |
| `mirror` | `bool` | Flips the icon in right-to-left text, for icons that point a way, like arrows. |

Styling hooks:

- Selector: `[data-slot="navigation-menu-link-icon"]`
- `data-mirror`: Present on an icon that flips in right-to-left text, with `mirror`.

### rx.ui.navigation_menu.viewport

The one popup that holds whichever panel is open, and follows its size.

- Renders: UI SDK's `NavigationMenuViewport` `[data-slot="navigation-menu-viewport"]`.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → UI SDK's `NavigationMenuViewport` `[data-slot="navigation-menu-viewport"]`.
- Also takes the DOM events (`on_click`, `on_focus`, `on_blur`, ...).

| Prop | Type | Description |
| --- | --- | --- |
| `side` | `"bottom" \| "left" \| "right" \| "top"` | Which side of the trigger it opens on: below a horizontal menu, at the inline end of a vertical one. Flips when there isn't room. |
| `align` | `"center" \| "end" \| "start"` | How it lines up with the trigger along that side. |
| `side_offset` | `int` | Gap between the trigger and it, in pixels. |
| `align_offset` | `int` | Shift along the trigger, in pixels. |
| `collision_padding` | `int` | Space to keep from the viewport edges, in pixels. |
| `arrow_padding` | `int` | Space to keep between an arrow and the popup's corners, in pixels. |
| `anchor` | `str` | A CSS selector of the element to place it against instead of its trigger. |

Styling hooks:

- Selector: `[data-slot="navigation-menu-viewport"]`
- `data-orientation` (`horizontal`, `vertical`): Which arrow keys move between the items, and where panels open.
- `data-closed`: Present while every panel is closed, including while it animates out.
- `data-open`: Present while a panel is open.
- `data-starting-style`: Present for the first frame. Style the state you animate from.
- `data-ending-style`: Present while it animates out. Style the state you animate to.
- `data-side` (`top`, `right`, `bottom`, `left`): Where the viewport, or a content without one, ended up after flipping away from edges.
- `data-align` (`start`, `center`, `end`): How it lines up with the trigger.
- rx.ui's own styles select it by `[data-side='bottom']`, `[data-side='top']`, `[data-side='left']`, `[data-side='right']`, `[data-ending-style]`.

### rx.ui.navigation_menu.indicator

A line under the open trigger, or the current page's link.

- Renders: UI SDK's `NavigationMenuIndicator` `[data-slot="navigation-menu-indicator"]`.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → UI SDK's `NavigationMenuIndicator` `[data-slot="navigation-menu-indicator"]`.
- Also takes the DOM events (`on_click`, `on_focus`, `on_blur`, ...).

Styling hooks:

- Selector: `[data-slot="navigation-menu-indicator"]`
- `data-orientation` (`horizontal`, `vertical`): Which arrow keys move between the items, and where panels open.
- `data-closed`: Present while every panel is closed.
- `data-open`: Present while a panel is open, so it sits under a trigger.
- `data-visible`: Present while there's a trigger or a current page's link to sit under.
- rx.ui's own styles select it by `[data-visible]`.
