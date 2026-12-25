# rx.ui.carousel

The carousel: a region that holds the slides and the controls that page them.

Human docs, with live demos: https://reflex.dev/docs/library/media/carousel/ui/

## Example

```python
rx.ui.carousel.root(
    rx.ui.flex(
        rx.ui.carousel.previous(),
        rx.ui.carousel.viewport(
            rx.ui.carousel.content(*[
                rx.ui.carousel.item(tile(str(n))) for n in range(1, 6)
            ]),
        ),
        rx.ui.carousel.next(),
        align="center",
        spacing="3",
    ),
    aria_label="Featured",
    width="420px",
)
```

## Parts

| Call | Renders | Goes inside |
| --- | --- | --- |
| `rx.ui.carousel` | UI SDK's `Carousel` `[data-slot="carousel"]` |   |
| `rx.ui.carousel.root` | UI SDK's `Carousel` `[data-slot="carousel"]` |   |
| `rx.ui.carousel.viewport` | UI SDK's `CarouselViewport` `[data-slot="carousel-viewport"]` |   |
| `rx.ui.carousel.content` | UI SDK's `CarouselContent` `[data-slot="carousel-content"]` |   |
| `rx.ui.carousel.item` | UI SDK's `CarouselItem` `[data-slot="carousel-item"]` |   |
| `rx.ui.carousel.previous` | UI SDK's `CarouselPrevious` `[data-slot="carousel-previous"]` |   |
| `rx.ui.carousel.next` | UI SDK's `CarouselNext` |   |
| `rx.ui.carousel.indicator_group` | UI SDK's `CarouselIndicatorGroup` |   |
| `rx.ui.carousel.indicator` | UI SDK's `CarouselIndicator` `[data-slot="carousel-indicator"]` |   |
| `rx.ui.carousel.play_toggle` | UI SDK's `CarouselPlayToggle` `[data-slot="carousel-play-toggle"]` |   |

## Events

A handler takes the arguments listed, or fewer: `def set_value(self, value: str)`.

| Event | On | Handler receives | Fires |
| --- | --- | --- | --- |
| `on_page_change` | `rx.ui.carousel`, `rx.ui.carousel.root` | `int`, `ChangeDetails` | Fired when the page changes, with the new page, from 1. |
| `on_page_change_complete` | `rx.ui.carousel`, `rx.ui.carousel.root` | `int` | Fired once the slides come to rest on a page, after a spring, a drag or a scroll, with that page. |
| `on_playing_change` | `rx.ui.carousel`, `rx.ui.carousel.root` | `bool`, `ChangeDetails` | Fired when rotation starts or stops, with whether it rotates. |

## API Reference

### rx.ui.carousel

The carousel: a region that holds the slides and the controls that page them.

- Renders: UI SDK's `Carousel` `[data-slot="carousel"]`.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → UI SDK's `Carousel` `[data-slot="carousel"]`.
- Also takes the DOM events (`on_click`, `on_focus`, `on_blur`, ...).

| Prop | Type | Description |
| --- | --- | --- |
| `page` | `int` | The current page, from 1. Pass it with on_page_change to control the carousel. |
| `default_page` | `int` | The page it starts on, from 1, when uncontrolled. |
| `playing` | `bool` | Whether it rotates through the pages on its own. Pass it with on_playing_change to control rotation. |
| `default_playing` | `bool` | Whether it starts rotating, when uncontrolled. It does not when the user prefers reduced motion. |
| `interval` | `int` | How long each page shows while rotating, in milliseconds. 5000 by default. |
| `orientation` | `"horizontal" \| "vertical"` | Which way the slides scroll, and which arrow keys page. |
| `align` | `"center" \| "end" \| "start"` | Where a page lines up in the viewport. |
| `slides_per_page` | `"auto" \| int` | How many slides one page holds: Next moves this many, and each indicator stands for this many. "auto" fits as many as the viewport shows. |
| `loop` | `bool` | Whether the slides go round: Next on the last page goes to the first. |
| `skip_snaps` | `bool` | Whether a fast swipe can pass over pages. Without it, one swipe moves one page. |
| `drag_free` | `bool` | Whether swipes and drags coast to wherever they stop instead of a page. |
| `drag` | `bool` | Whether swiping, dragging and scrolling move the slides. Without it, only the controls and keys do. |

| Event | Handler receives | Fires |
| --- | --- | --- |
| `on_page_change` | `int`, `ChangeDetails` | Fired when the page changes, with the new page, from 1. |
| `on_page_change_complete` | `int` | Fired once the slides come to rest on a page, after a spring, a drag or a scroll, with that page. |
| `on_playing_change` | `bool`, `ChangeDetails` | Fired when rotation starts or stops, with whether it rotates. |

Styling hooks:

- Selector: `[data-slot="carousel"]`
- `data-orientation` (`horizontal`, `vertical`): Which way the slides scroll, and which arrow keys page.
- `data-playing`: Present while it rotates on its own.
- `data-paused`: Present while rotation is paused for now: hovered, the tab hidden, scrolled out of view or held. Pause a progress animation with it.

### rx.ui.carousel.root

The carousel: a region that holds the slides and the controls that page them.

- Renders: UI SDK's `Carousel` `[data-slot="carousel"]`.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → UI SDK's `Carousel` `[data-slot="carousel"]`.
- Also takes the DOM events (`on_click`, `on_focus`, `on_blur`, ...).

| Prop | Type | Description |
| --- | --- | --- |
| `page` | `int` | The current page, from 1. Pass it with on_page_change to control the carousel. |
| `default_page` | `int` | The page it starts on, from 1, when uncontrolled. |
| `playing` | `bool` | Whether it rotates through the pages on its own. Pass it with on_playing_change to control rotation. |
| `default_playing` | `bool` | Whether it starts rotating, when uncontrolled. It does not when the user prefers reduced motion. |
| `interval` | `int` | How long each page shows while rotating, in milliseconds. 5000 by default. |
| `orientation` | `"horizontal" \| "vertical"` | Which way the slides scroll, and which arrow keys page. |
| `align` | `"center" \| "end" \| "start"` | Where a page lines up in the viewport. |
| `slides_per_page` | `"auto" \| int` | How many slides one page holds: Next moves this many, and each indicator stands for this many. "auto" fits as many as the viewport shows. |
| `loop` | `bool` | Whether the slides go round: Next on the last page goes to the first. |
| `skip_snaps` | `bool` | Whether a fast swipe can pass over pages. Without it, one swipe moves one page. |
| `drag_free` | `bool` | Whether swipes and drags coast to wherever they stop instead of a page. |
| `drag` | `bool` | Whether swiping, dragging and scrolling move the slides. Without it, only the controls and keys do. |

| Event | Handler receives | Fires |
| --- | --- | --- |
| `on_page_change` | `int`, `ChangeDetails` | Fired when the page changes, with the new page, from 1. |
| `on_page_change_complete` | `int` | Fired once the slides come to rest on a page, after a spring, a drag or a scroll, with that page. |
| `on_playing_change` | `bool`, `ChangeDetails` | Fired when rotation starts or stops, with whether it rotates. |

Styling hooks:

- Selector: `[data-slot="carousel"]`
- `data-orientation` (`horizontal`, `vertical`): Which way the slides scroll, and which arrow keys page.
- `data-playing`: Present while it rotates on its own.
- `data-paused`: Present while rotation is paused for now: hovered, the tab hidden, scrolled out of view or held. Pause a progress animation with it.

### rx.ui.carousel.viewport

The scrolling window, which takes the focus for the arrow keys.

- Renders: UI SDK's `CarouselViewport` `[data-slot="carousel-viewport"]`.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → UI SDK's `CarouselViewport` `[data-slot="carousel-viewport"]`.
- Also takes the DOM events (`on_click`, `on_focus`, `on_blur`, ...).

Styling hooks:

- Selector: `[data-slot="carousel-viewport"]`
- `data-orientation` (`horizontal`, `vertical`): Which way the slides scroll, and which arrow keys page.
- `data-dragging`: Present while a mouse or pen drags the slides.
- rx.ui's own styles select it by `:focus-visible`.

### rx.ui.carousel.content

The row of slides inside the viewport: a column when vertical.

- Renders: UI SDK's `CarouselContent` `[data-slot="carousel-content"]`.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → UI SDK's `CarouselContent` `[data-slot="carousel-content"]`.
- Also takes the DOM events (`on_click`, `on_focus`, `on_blur`, ...).

Styling hooks:

- Selector: `[data-slot="carousel-content"]`
- `data-orientation` (`horizontal`, `vertical`): Which way the slides scroll, and which arrow keys page.
- rx.ui's own styles select it by `[data-orientation='vertical']`.

### rx.ui.carousel.item

One slide, named by its position, like "2 of 5", and as wide as the viewport.

- Renders: UI SDK's `CarouselItem` `[data-slot="carousel-item"]`.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → UI SDK's `CarouselItem` `[data-slot="carousel-item"]`.
- Also takes the DOM events (`on_click`, `on_focus`, `on_blur`, ...).

Styling hooks:

- Selector: `[data-slot="carousel-item"]`
- `data-orientation` (`horizontal`, `vertical`): Which way the slides scroll, and which arrow keys page.
- `data-active`: Present on the slides of the current page.
- `data-in-view`: Present on slides at least half in view. Slides without it are inert and hidden from screen readers.

### rx.ui.carousel.previous

Shows the previous page. It stays focusable at the start, with ``aria-disabled``.

- Renders: UI SDK's `CarouselPrevious` `[data-slot="carousel-previous"]`.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → UI SDK's `CarouselPrevious` `[data-slot="carousel-previous"]`.
- Also takes the DOM events (`on_click`, `on_focus`, `on_blur`, ...).

| Prop | Type | Description |
| --- | --- | --- |
| `size` | `Responsive["1" \| "2" \| "3" \| "4"]` | The size of the button: "1" - "4". |
| `variant` | `"classic" \| "ghost" \| "outline" \| "soft" \| "solid" \| "surface"` | The variant of the button: "classic" \| "solid" \| "soft" \| "surface" \| "outline" \| "ghost". Soft by default. |
| `color_scheme` | `AccentColor` | The color of the button. |
| `high_contrast` | `bool` | Whether the button has a higher contrast color against the background. |
| `radius` | `"full" \| "large" \| "medium" \| "none" \| "small"` | The radius of the button. |

Styling hooks:

- Selector: `[data-slot="carousel-previous"]`
- `data-disabled`: Present on Previous or Next when there's no page that way, beside `aria-disabled`. It stays focusable and does nothing.
- rx.ui's own styles select it by `:any-link`, `[data-disabled]`, `:hover`, `:active`, `[data-state='open']`, `[data-open]`, `:focus-visible`.

### rx.ui.carousel.next

Shows the next page. It stays focusable at the end, with ``aria-disabled``.

- Renders: UI SDK's `CarouselNext`.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → UI SDK's `CarouselNext`.
- Also takes the DOM events (`on_click`, `on_focus`, `on_blur`, ...).

| Prop | Type | Description |
| --- | --- | --- |
| `size` | `Responsive["1" \| "2" \| "3" \| "4"]` | The size of the button: "1" - "4". |
| `variant` | `"classic" \| "ghost" \| "outline" \| "soft" \| "solid" \| "surface"` | The variant of the button: "classic" \| "solid" \| "soft" \| "surface" \| "outline" \| "ghost". Soft by default. |
| `color_scheme` | `AccentColor` | The color of the button. |
| `high_contrast` | `bool` | Whether the button has a higher contrast color against the background. |
| `radius` | `"full" \| "large" \| "medium" \| "none" \| "small"` | The radius of the button. |

Styling hooks:

- rx.ui's own styles select it by `:any-link`, `[data-disabled]`, `:hover`, `:active`, `[data-state='open']`, `[data-open]`, `:focus-visible`.

### rx.ui.carousel.indicator_group

The dots of the pages: a tablist, one Tab stop on the current page.

- Renders: UI SDK's `CarouselIndicatorGroup`.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → UI SDK's `CarouselIndicatorGroup`.
- Also takes the DOM events (`on_click`, `on_focus`, `on_blur`, ...).

Styling hooks:

- rx.ui's own styles select it by `[data-orientation='vertical']`.

### rx.ui.carousel.indicator

A dot that shows and selects a page. Those past the page count hide themselves.

- Renders: UI SDK's `CarouselIndicator` `[data-slot="carousel-indicator"]`.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → UI SDK's `CarouselIndicator` `[data-slot="carousel-indicator"]`.
- Also takes the DOM events (`on_click`, `on_focus`, `on_blur`, ...).

| Prop | Type | Description |
| --- | --- | --- |
| `page` | `int` | The page it shows and selects, from 1. Inferred from the order of the indicators when left out. |

Styling hooks:

- Selector: `[data-slot="carousel-indicator"]`
- `data-selected`: Present on the current page's indicator, beside `aria-selected`.
- rx.ui's own styles select it by `:hover`, `[data-selected]`, `:focus-visible`.

### rx.ui.carousel.play_toggle

Starts and stops rotation: a button showing play or pause unless it is given what to show.

- Renders: UI SDK's `CarouselPlayToggle` `[data-slot="carousel-play-toggle"]`.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → UI SDK's `CarouselPlayToggle` `[data-slot="carousel-play-toggle"]`.
- Also takes the DOM events (`on_click`, `on_focus`, `on_blur`, ...).

| Prop | Type | Description |
| --- | --- | --- |
| `size` | `Responsive["1" \| "2" \| "3" \| "4"]` | The size of the button: "1" - "4". |
| `variant` | `"classic" \| "ghost" \| "outline" \| "soft" \| "solid" \| "surface"` | The variant of the button: "classic" \| "solid" \| "soft" \| "surface" \| "outline" \| "ghost". Soft by default. |
| `color_scheme` | `AccentColor` | The color of the button. |
| `high_contrast` | `bool` | Whether the button has a higher contrast color against the background. |
| `radius` | `"full" \| "large" \| "medium" \| "none" \| "small"` | The radius of the button. |

Styling hooks:

- Selector: `[data-slot="carousel-play-toggle"]`
- `data-playing`: Present while it rotates on its own.
- `data-paused`: Present while rotation is paused for now: hovered, the tab hidden, scrolled out of view or held. Pause a progress animation with it.
- rx.ui's own styles select it by `:any-link`, `[data-disabled]`, `[data-playing]`, `:hover`, `:active`, `[data-state='open']`, `[data-open]`, `:focus-visible`.
