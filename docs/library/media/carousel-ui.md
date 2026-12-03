---
components:
  - rx.ui.carousel.root
  - rx.ui.carousel.viewport
  - rx.ui.carousel.content
  - rx.ui.carousel.item
  - rx.ui.carousel.previous
  - rx.ui.carousel.next
  - rx.ui.carousel.indicator_group
  - rx.ui.carousel.indicator
  - rx.ui.carousel.play_toggle
---
```python exec
import reflex as rx


def tile(label: str):
    return rx.ui.center(
        rx.ui.text(label, size="6", weight="bold"),
        height="140px",
        border_radius=rx.ui.tokens.radius[3],
        background_color=rx.ui.tokens.accent.a[3],
    )
```

# Carousel

`rx.ui.carousel` shows a set of slides one view at a time, like product photos or featured stories. It renders the parts of a UI SDK carousel, whose styles are compiled at build time: the slides scroll and snap natively, so swipes and trackpads work; Previous, Next, the indicators and the arrow keys page them; rotation stops when keyboard focus moves in; and the carousel, each slide and each control are named as the WAI-ARIA carousel pattern asks. [rx.ui](/rx-ui/overview/) covers installing the package.

## Parts

| Part | Renders | Does |
| --- | --- | --- |
| `rx.ui.carousel.root` | a `div`, a region | Holds the page and the rotation. Name it with `aria_label`. |
| `rx.ui.carousel.viewport` | a `div` | The scrolling window, which takes the focus for the arrow keys. |
| `rx.ui.carousel.content` | a `div` | The row of slides inside the viewport, a column when vertical. |
| `rx.ui.carousel.item` | a `div`, a group | One slide, named by its position, like "2 of 5". As wide as the viewport by default. |
| `rx.ui.carousel.previous` | a `button` | Shows the previous page: a soft icon button with a chevron, named "Previous slide", unless it is given children. |
| `rx.ui.carousel.next` | a `button` | Shows the next page, the same way. |
| `rx.ui.carousel.indicator_group` | a `div`, a tablist | Holds the indicators. Name it with `aria_label`. |
| `rx.ui.carousel.indicator` | a `button`, a tab | A dot that shows and selects its page. Those past the page count hide themselves. |
| `rx.ui.carousel.play_toggle` | a `button` | Starts and stops rotation: the icon of what pressing it does, unless it is given children. |

## Basic Example

```python demo
rx.ui.carousel.root(
    rx.ui.flex(
        rx.ui.carousel.previous(),
        rx.ui.carousel.viewport(
            rx.ui.carousel.content(
                *[rx.ui.carousel.item(tile(str(n))) for n in range(1, 6)]
            ),
        ),
        rx.ui.carousel.next(),
        align="center",
        spacing="3",
    ),
    aria_label="Featured",
    width="420px",
)
```

## Indicators

Write one indicator for each slide, and name each one. Its page is inferred from its place among them.

```python demo
rx.ui.carousel.root(
    rx.ui.carousel.viewport(
        rx.ui.carousel.content(
            *[
                rx.ui.carousel.item(tile(name))
                for name in ["Dunes", "Forest", "Glacier", "Canyon"]
            ]
        ),
    ),
    rx.ui.carousel.indicator_group(
        *[
            rx.ui.carousel.indicator(aria_label=name)
            for name in ["Dunes", "Forest", "Glacier", "Canyon"]
        ],
        aria_label="Choose a photo",
    ),
    aria_label="Photos",
    width="420px",
)
```

## Pages of Several Slides

`slides_per_page` is how many slides a page holds, or `"auto"` for as many as show. Give the slides a narrower `flex_basis`, and the room between them through `--carousel-gap` on the content.

```python demo
rx.ui.carousel.root(
    rx.ui.carousel.viewport(
        rx.ui.carousel.content(
            *[
                rx.ui.carousel.item(
                    tile(str(n)), flex_basis="calc((100% - 2 * var(--carousel-gap)) / 3)"
                )
                for n in range(1, 9)
            ]
        ),
    ),
    rx.ui.flex(
        rx.ui.carousel.previous(aria_label="Previous page"),
        rx.ui.carousel.next(aria_label="Next page"),
        spacing="2",
        justify="end",
    ),
    slides_per_page=3,
    aria_label="Products",
    width="480px",
)
```

## Autoplay

`default_playing` rotates the pages every `interval` milliseconds. Hovering pauses it, and moving the keyboard into the carousel or paging it stops it, as the carousel pattern asks. It does not start on its own when the user prefers reduced motion.

```python demo
rx.ui.carousel.root(
    rx.ui.carousel.viewport(
        rx.ui.carousel.content(
            *[rx.ui.carousel.item(tile(str(n))) for n in range(1, 5)]
        ),
    ),
    rx.ui.flex(
        rx.ui.carousel.play_toggle(),
        rx.ui.carousel.previous(),
        rx.ui.carousel.next(),
        spacing="2",
    ),
    default_playing=True,
    interval=3000,
    loop=True,
    aria_label="Highlights",
    width="420px",
)
```

## Controlled

`page` and `on_page_change` keep the page, from 1, in state. `on_page_change_complete` fires once the slides come to rest, and `playing` with `on_playing_change` controls rotation.

```python demo exec
class UICarouselState(rx.State):
    page: int = 1

    @rx.event
    def set_page(self, page: int):
        self.page = page


def ui_controlled_carousel():
    return rx.ui.flex(
        rx.ui.text("Page: ", rx.ui.code(UICarouselState.page)),
        rx.ui.carousel.root(
            rx.ui.carousel.viewport(
                rx.ui.carousel.content(
                    *[rx.ui.carousel.item(tile(str(n))) for n in range(1, 4)]
                ),
            ),
            rx.ui.flex(rx.ui.carousel.previous(), rx.ui.carousel.next(), spacing="2"),
            page=UICarouselState.page,
            on_page_change=UICarouselState.set_page,
            aria_label="Steps",
            width="420px",
        ),
        rx.ui.button("Back to the start", on_click=UICarouselState.set_page(1)),
        direction="column",
        spacing="3",
    )
```

## Props and Events

| Prop | On | Type | Does |
| --- | --- | --- | --- |
| `page` | root | `int` | The current page, from 1, with `on_page_change`. |
| `default_page` | root | `int` | The page it starts on. |
| `playing` | root | `bool` | Whether it rotates on its own, with `on_playing_change`. |
| `default_playing` | root | `bool` | Whether it starts rotating. |
| `interval` | root | `int` | How long each page shows while rotating, in milliseconds. |
| `orientation` | root | `"horizontal"`, `"vertical"` | Which way the slides scroll, and which arrow keys page. Give a vertical viewport a height. |
| `align` | root | `"start"`, `"center"`, `"end"` | Where a page lines up in the viewport. |
| `slides_per_page` | root | `int` or `"auto"` | How many slides one page holds. |
| `loop` | root | `bool` | Whether the slides go round. |
| `skip_snaps` | root | `bool` | Whether a fast swipe can pass over pages. |
| `drag_free` | root | `bool` | Whether swipes coast to wherever they stop instead of a page. |
| `drag` | root | `bool` | Whether swiping, dragging and scrolling move the slides. |
| `page` | indicator | `int` | The page it shows, from 1. Inferred from the order of the indicators. |
| `size`, `variant`, `color_scheme`, `high_contrast`, `radius` | previous, next, play toggle | as `rx.ui.icon_button` and `rx.ui.button` | Their look. Soft by default. |

| Event | On | Receives |
| --- | --- | --- |
| `on_page_change` | root | the new page, from 1 |
| `on_page_change_complete` | root | the page the slides came to rest on |
| `on_playing_change` | root | whether it rotates |

## Styling

Each part keeps UI SDK's `data-slot` (`carousel`, `carousel-viewport`, `carousel-item` and so on) and its state attributes: `data-orientation` on every part, `data-playing` and `data-paused` on the root and the play toggle, `data-dragging` on the viewport, `data-active` on the slides of the current page and `data-in-view` on slides in view, `data-disabled` on Previous and Next at their end, and `data-selected` on the current indicator. The root sets `--carousel-progress`, from 0 at the first page to 1 at the last, and `--carousel-interval`.

```python demo
rx.ui.carousel.root(
    rx.ui.carousel.viewport(
        rx.ui.carousel.content(
            *[
                rx.ui.carousel.item(
                    tile(str(n)),
                    style={"opacity": {"default": "0.4", "[data-active]": "1"}},
                )
                for n in range(1, 5)
            ]
        ),
    ),
    rx.ui.carousel.indicator_group(
        *[rx.ui.carousel.indicator(aria_label=f"Slide {n}") for n in range(1, 5)],
        aria_label="Choose a slide",
    ),
    aria_label="Faded",
    width="420px",
)
```
