---
components:
  - rx.ui.pagination.root
  - rx.ui.pagination.list
  - rx.ui.pagination.item
  - rx.ui.pagination.link
  - rx.ui.pagination.previous
  - rx.ui.pagination.next
  - rx.ui.pagination.first
  - rx.ui.pagination.last
  - rx.ui.pagination.ellipsis
---
```python exec
import reflex as rx
```

# Pagination

`rx.ui.pagination` links to the pages of a long list. It renders the parts of a UI SDK pagination, whose styles are compiled at build time: UI SDK works out which pages to show and where the gaps go, marks the current page with `aria-current="page"`, disables a step at its end and changes the page. [rx.ui](/rx-ui/overview/) covers installing the package.

## Parts

| Part | Renders | Does |
| --- | --- | --- |
| `rx.ui.pagination` | a `nav` and its list | The whole pagination in one call: a step back, UI SDK's range of pages and a step forward. Takes the props of the root. |
| `rx.ui.pagination.root` | a `nav` | Holds the page and the page count, and says how the pages look. Name it with `aria_label`. |
| `rx.ui.pagination.list` | a `ul` | The pages and steps. Given no children, it renders UI SDK's range. |
| `rx.ui.pagination.item` | an `li` | An item of the list. |
| `rx.ui.pagination.link` | a `button`, or an `a` with `href` | A page. It shows its number unless given children. |
| `rx.ui.pagination.previous`, `next`, `first`, `last` | a `button`, or an `a` with `href` | A step. Given no children, it shows an icon and is named for screen readers. |
| `rx.ui.pagination.ellipsis` | a `span` | A gap in the range. It shows "…" and is hidden from screen readers. |

## Basic Example

```python demo
rx.ui.pagination(page_count=10)
```

## Controlled

`page` and `on_page_change` keep the page in state. `total` and `page_size` work out the page count from the number of items. Each number takes a value computed from state as it is, such as `page_count=(State.total + 9) // 10`, with no `.to(int)`.

```python demo exec
class UIPaginationState(rx.State):
    page: int = 2

    @rx.event
    def set_page(self, page: int):
        self.page = page


def ui_controlled_pagination():
    return rx.ui.flex(
        rx.ui.text(
            "Showing results ",
            (UIPaginationState.page - 1) * 20 + 1,
            " to ",
            UIPaginationState.page * 20,
        ),
        rx.ui.pagination(
            page=UIPaginationState.page,
            on_page_change=UIPaginationState.set_page,
            total=480,
            page_size=20,
        ),
        direction="column",
        spacing="3",
    )
```

## Range

`siblings` is how many pages show on each side of the current one, and `boundaries` how many always show at each end.

```python demo
rx.ui.pagination(page_count=50, default_page=25, siblings=2, boundaries=2)
```

## Variants and Sizes

`variant` is how the current page is drawn: `"soft"` (the default), `"solid"`, `"surface"` or `"outline"`. `size` is `"1"` to `"3"`, and `color_scheme` and `high_contrast` change its color.

```python demo
rx.ui.flex(
    rx.ui.pagination(page_count=5, default_page=2, variant="soft", size="1"),
    rx.ui.pagination(page_count=5, default_page=2, variant="solid", size="2"),
    rx.ui.pagination(
        page_count=5, default_page=2, variant="surface", color_scheme="green"
    ),
    rx.ui.pagination(
        page_count=5, default_page=2, variant="outline", size="3", high_contrast=True
    ),
    direction="column",
    spacing="3",
)
```

## Links

`href` is the URL of a page, with `{page}` where its number goes. The pages are then links: they navigate, open in a new tab with a modifier key and work before JavaScript loads.

```python demo
rx.ui.pagination(page_count=8, href="?page={page}")
```

## Composing the Parts

A list with children renders them instead of the range: here a step to the first and the last page around three pages.

```python demo
rx.ui.pagination.root(
    rx.ui.pagination.list(
        rx.ui.pagination.item(rx.ui.pagination.first()),
        rx.ui.pagination.item(rx.ui.pagination.previous("Back")),
        *[
            rx.ui.pagination.item(rx.ui.pagination.link(page=page))
            for page in (1, 2, 3)
        ],
        rx.ui.pagination.item(rx.ui.pagination.next("Forward")),
        rx.ui.pagination.item(rx.ui.pagination.last()),
    ),
    page_count=3,
    aria_label="Chapters",
)
```

## Props and Events

| Prop | On | Type | Does |
| --- | --- | --- | --- |
| `page` | root | `int` | The current page, from 1, with `on_page_change`. |
| `default_page` | root | `int` | The page it starts on. |
| `page_count` | root | `int` | How many pages there are. |
| `total` | root | `int` | How many items there are, for the page count from `page_size`. |
| `page_size` | root | `int` | How many items fit on a page, 10 by default. |
| `siblings` | root | `int` | How many pages show on each side of the current one. |
| `boundaries` | root | `int` | How many pages always show at each end. |
| `href` | root | `str` | The URL of a page, with `{page}` where its number goes. |
| `disabled` | root | `bool` | Whether every page and step does nothing. |
| `size` | root | `"1"` - `"3"` | The size of the pages. |
| `variant` | root | `"solid"`, `"soft"`, `"surface"`, `"outline"` | How the current page is drawn. |
| `color_scheme` | root | an accent color | The color of the current page. |
| `high_contrast` | root | `bool` | A higher contrast current page. |
| `page` | link | `int` | The page the link goes to. |
| `as_child` | link, steps | `bool` | Render as the only child. |

| Event | On | Receives |
| --- | --- | --- |
| `on_page_change` | root | the new page |

## Styling

Each part keeps UI SDK's `data-slot` (`pagination`, `pagination-list`, `pagination-item`, `pagination-link`, `pagination-previous`, `pagination-next`, `pagination-first`, `pagination-last`, `pagination-ellipsis`). The current page has `data-current` and `aria-current="page"`, and a step at its end `data-disabled` and `aria-disabled`.

```python demo
rx.ui.pagination(
    page_count=6,
    style={"--pagination-gap": "0", "--pagination-item-radius": "0"},
)
```
