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

```python test
def test_ui_pagination_pages(demo):
    nav = demo.get_by_role("navigation", name="Pagination")
    items = nav.get_by_role("listitem")
    expect(items).to_have_text(["", "1", "2", "3", "4", "5", "…", "10", ""])
    current = nav.locator('[aria-current="page"]')
    expect(current).to_have_text("1")
    previous = nav.get_by_role("button", name="Previous page")
    expect(previous).to_have_attribute("aria-disabled", "true")
    nav.get_by_role("button", name="Next page").click()
    expect(current).to_have_text("2")
    expect(previous).not_to_have_attribute("aria-disabled", "true")
    nav.get_by_role("button", name="10", exact=True).click()
    expect(current).to_have_text("10")
    expect(items).to_have_text(["", "1", "…", "6", "7", "8", "9", "10", ""])
    expect(nav.get_by_role("button", name="Next page")).to_have_attribute(
        "aria-disabled", "true"
    )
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

```python test
def test_ui_pagination_controlled(demo):
    text = demo.locator("p")
    current = demo.locator('[aria-current="page"]')
    expect(text).to_have_text("Showing results 21 to 40")
    expect(current).to_have_text("2")
    expect(demo.get_by_role("listitem")).to_have_text([
        "",
        "1",
        "2",
        "3",
        "4",
        "5",
        "…",
        "24",
        "",
    ])
    demo.get_by_role("button", name="3", exact=True).click()
    expect(text).to_have_text("Showing results 41 to 60")
    expect(current).to_have_text("3")
    demo.get_by_role("button", name="Next page").click()
    expect(text).to_have_text("Showing results 61 to 80")
    expect(current).to_have_text("4")
```

## Range

`siblings` is how many pages show on each side of the current one, and `boundaries` how many always show at each end.

```python demo
rx.ui.pagination(page_count=50, default_page=25, siblings=2, boundaries=2)
```

```python test
def test_ui_pagination_range(demo):
    items = demo.get_by_role("listitem")
    expect(items).to_have_text([
        "",
        "1",
        "2",
        "…",
        "23",
        "24",
        "25",
        "26",
        "27",
        "…",
        "49",
        "50",
        "",
    ])
    expect(demo.locator('[aria-current="page"]')).to_have_text("25")
    demo.get_by_role("button", name="27", exact=True).click()
    expect(demo.locator('[aria-current="page"]')).to_have_text("27")
    expect(items).to_have_text([
        "",
        "1",
        "2",
        "…",
        "25",
        "26",
        "27",
        "28",
        "29",
        "…",
        "49",
        "50",
        "",
    ])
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

```python test
def test_ui_pagination_variants_and_sizes(demo):
    navs = demo.get_by_role("navigation", name="Pagination")
    expect(navs).to_have_count(4)
    for index in range(4):
        expect(navs.nth(index).get_by_role("listitem")).to_have_text([
            "",
            "1",
            "2",
            "3",
            "4",
            "5",
            "",
        ])
    current = demo.locator('[aria-current="page"]')
    expect(current).to_have_text(["2", "2", "2", "2"])
    heights = current.evaluate_all(
        "els => els.map(el => el.getBoundingClientRect().height)"
    )
    # Sizes 1, 2, 2 (the default) and 3.
    assert heights[0] < heights[1] == heights[2] < heights[3]
    backgrounds = current.evaluate_all(
        "els => els.map(el => getComputedStyle(el).backgroundColor)"
    )
    assert len(set(backgrounds)) == 4
```

## Links

`href` is the URL of a page, with `{page}` where its number goes. The pages are then links: they navigate, open in a new tab with a modifier key and work before JavaScript loads.

```python demo
rx.ui.pagination(page_count=8, href="?page={page}")
```

```python test
def test_ui_pagination_links(demo, page):
    links = demo.get_by_role("link")
    hrefs = links.evaluate_all("els => els.map(el => el.getAttribute('href'))")
    # Previous is disabled on the first page, so it has no URL.
    assert hrefs == [
        None,
        "?page=1",
        "?page=2",
        "?page=3",
        "?page=4",
        "?page=5",
        "?page=8",
        "?page=2",
    ]
    expect(demo.locator('[aria-current="page"]')).to_have_text("1")
    start = page.url
    demo.get_by_role("link", name="3", exact=True).click()
    expect(page).to_have_url(start + "?page=3")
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

```python test
def test_ui_pagination_composed_parts(demo):
    nav = demo.get_by_role("navigation", name="Chapters")
    expect(nav.get_by_role("button")).to_have_text([
        "",
        "Back",
        "1",
        "2",
        "3",
        "Forward",
        "",
    ])
    first = nav.get_by_role("button", name="First page")
    back = nav.get_by_role("button", name="Back")
    forward = nav.get_by_role("button", name="Forward")
    last = nav.get_by_role("button", name="Last page")
    current = nav.locator('[aria-current="page"]')
    expect(current).to_have_text("1")
    expect(first).to_have_attribute("aria-disabled", "true")
    expect(back).to_have_attribute("aria-disabled", "true")
    forward.click()
    expect(current).to_have_text("2")
    expect(back).not_to_have_attribute("aria-disabled", "true")
    last.click()
    expect(current).to_have_text("3")
    expect(forward).to_have_attribute("aria-disabled", "true")
    expect(last).to_have_attribute("aria-disabled", "true")
    first.click()
    expect(current).to_have_text("1")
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

```python test
def test_ui_pagination_styling_variables(demo):
    items = demo.get_by_role("listitem")
    expect(items).to_have_text(["", "1", "2", "3", "4", "5", "6", ""])
    # No gap between the items, and square pages.
    rects = items.evaluate_all(
        "els => els.map(el => [el.getBoundingClientRect().left, el.getBoundingClientRect().right])"
    )
    assert all(left == right for (_, right), (left, _) in zip(rects, rects[1:]))
    expect(demo.locator('[aria-current="page"]')).to_have_css(
        "border-top-left-radius", "0px"
    )
```
