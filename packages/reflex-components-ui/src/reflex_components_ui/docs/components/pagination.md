# rx.ui.pagination

The navigation between pages. Name it with aria_label.

Human docs, with live demos: https://reflex.dev/docs/library/data-display/pagination/ui/

## Example

```python
rx.ui.pagination(page_count=10)
```

## Parts

| Call | Renders | Goes inside |
| --- | --- | --- |
| `rx.ui.pagination` | UI SDK's `Pagination` |   |
| `rx.ui.pagination.root` | UI SDK's `Pagination` |   |
| `rx.ui.pagination.list` | UI SDK's `PaginationList` |   |
| `rx.ui.pagination.item` | UI SDK's `PaginationItem` |   |
| `rx.ui.pagination.link` | UI SDK's `PaginationLink` `[data-slot="pagination-link"]` |   |
| `rx.ui.pagination.previous` | UI SDK's `PaginationPrevious` `[data-slot="pagination-previous"]` |   |
| `rx.ui.pagination.next` | UI SDK's `PaginationNext` `[data-slot="pagination-next"]` |   |
| `rx.ui.pagination.first` | UI SDK's `PaginationFirst` `[data-slot="pagination-first"]` |   |
| `rx.ui.pagination.last` | UI SDK's `PaginationLast` `[data-slot="pagination-last"]` |   |
| `rx.ui.pagination.ellipsis` | UI SDK's `PaginationEllipsis` |   |

## Events

A handler takes the arguments listed, or fewer: `def set_value(self, value: str)`.

| Event | On | Handler receives | Fires |
| --- | --- | --- | --- |
| `on_page_change` | `rx.ui.pagination`, `rx.ui.pagination.root` | `int`, `ChangeDetails` | Fired when the page changes, with the new page. |

## API Reference

### rx.ui.pagination

A pagination of UI SDK's range, in one call.

- Renders: UI SDK's `Pagination`.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → UI SDK's `Pagination`.
- Also takes the global HTML attributes (`title`, `tab_index`, `role`, ...), the DOM events (`on_click`, `on_focus`, `on_blur`, ...).

| Prop | Type | Description |
| --- | --- | --- |
| `page` | `float \| int` | The current page, from 1. Pass it with on_page_change to control the pagination. |
| `default_page` | `float \| int` | The page it starts on, when uncontrolled. |
| `page_count` | `float \| int` | How many pages there are. Or pass total and page_size. |
| `total` | `float \| int` | How many items there are, for the page count from page_size. |
| `page_size` | `float \| int` | How many items fit on a page, with total. 10 by default. |
| `siblings` | `float \| int` | How many pages show on each side of the current one. |
| `boundaries` | `float \| int` | How many pages always show at each end. |
| `href` | `str` | The URL of a page, with "{page}" where its number goes, such as "/results?page={page}". With it the pages are links that navigate and work before JavaScript loads; without it they are buttons. |
| `disabled` | `bool` | Whether every page and step does nothing, like a step at its end. |
| `size` | `Responsive["1" \| "2" \| "3"]` | The size of the pages: "1" - "3". |
| `variant` | `"outline" \| "soft" \| "solid" \| "surface"` | How the current page is drawn: "soft", "solid", "outline" or "surface". |
| `color_scheme` | `AccentColor` | The accent color of the current page. |
| `high_contrast` | `bool` | Whether the current page has a higher contrast color. |

| Event | Handler receives | Fires |
| --- | --- | --- |
| `on_page_change` | `int`, `ChangeDetails` | Fired when the page changes, with the new page. |

### rx.ui.pagination.root

The navigation between pages. Name it with aria_label.

- Renders: UI SDK's `Pagination`.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → UI SDK's `Pagination`.
- Also takes the global HTML attributes (`title`, `tab_index`, `role`, ...), the DOM events (`on_click`, `on_focus`, `on_blur`, ...).

| Prop | Type | Description |
| --- | --- | --- |
| `page` | `float \| int` | The current page, from 1. Pass it with on_page_change to control the pagination. |
| `default_page` | `float \| int` | The page it starts on, when uncontrolled. |
| `page_count` | `float \| int` | How many pages there are. Or pass total and page_size. |
| `total` | `float \| int` | How many items there are, for the page count from page_size. |
| `page_size` | `float \| int` | How many items fit on a page, with total. 10 by default. |
| `siblings` | `float \| int` | How many pages show on each side of the current one. |
| `boundaries` | `float \| int` | How many pages always show at each end. |
| `href` | `str` | The URL of a page, with "{page}" where its number goes, such as "/results?page={page}". With it the pages are links that navigate and work before JavaScript loads; without it they are buttons. |
| `disabled` | `bool` | Whether every page and step does nothing, like a step at its end. |
| `size` | `Responsive["1" \| "2" \| "3"]` | The size of the pages: "1" - "3". |
| `variant` | `"outline" \| "soft" \| "solid" \| "surface"` | How the current page is drawn: "soft", "solid", "outline" or "surface". |
| `color_scheme` | `AccentColor` | The accent color of the current page. |
| `high_contrast` | `bool` | Whether the current page has a higher contrast color. |

| Event | Handler receives | Fires |
| --- | --- | --- |
| `on_page_change` | `int`, `ChangeDetails` | Fired when the page changes, with the new page. |

### rx.ui.pagination.list

The list of pages and steps. Given no children, it renders UI SDK's range.

- Renders: UI SDK's `PaginationList`.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → UI SDK's `PaginationList`.
- Also takes the DOM events (`on_click`, `on_focus`, `on_blur`, ...).

### rx.ui.pagination.item

An item of the list, around a page, a step or an ellipsis.

- Renders: UI SDK's `PaginationItem`.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → UI SDK's `PaginationItem`.
- Also takes the DOM events (`on_click`, `on_focus`, `on_blur`, ...).

### rx.ui.pagination.link

A page. It shows its number unless given children.

- Renders: UI SDK's `PaginationLink` `[data-slot="pagination-link"]`.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → UI SDK's `PaginationLink` `[data-slot="pagination-link"]`.
- Also takes `as_child`, the DOM events (`on_click`, `on_focus`, `on_blur`, ...).

| Prop | Type | Description |
| --- | --- | --- |
| `page` | `float \| int` | The page the link goes to, from 1. |

Styling hooks:

- Selector: `[data-slot="pagination-link"]`
- `data-current`: Present on the current page's link, beside `aria-current="page"`.
- rx.ui's own styles select it by `[data-disabled]`, `[data-current]`, `:hover`, `:focus-visible`.

### rx.ui.pagination.previous

The step to the previous page.

- Renders: UI SDK's `PaginationPrevious` `[data-slot="pagination-previous"]`.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → UI SDK's `PaginationPrevious` `[data-slot="pagination-previous"]`.
- Also takes `as_child`, the DOM events (`on_click`, `on_focus`, `on_blur`, ...).

Styling hooks:

- Selector: `[data-slot="pagination-previous"]`
- `data-disabled`: Present on a step at the end it goes to, beside `aria-disabled`. It stays focusable and does nothing.
- rx.ui's own styles select it by `[data-disabled]`, `[data-current]`, `:hover`, `:focus-visible`.

### rx.ui.pagination.next

The step to the next page.

- Renders: UI SDK's `PaginationNext` `[data-slot="pagination-next"]`.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → UI SDK's `PaginationNext` `[data-slot="pagination-next"]`.
- Also takes `as_child`, the DOM events (`on_click`, `on_focus`, `on_blur`, ...).

Styling hooks:

- Selector: `[data-slot="pagination-next"]`
- `data-disabled`: Present on a step at the end it goes to, beside `aria-disabled`. It stays focusable and does nothing.
- rx.ui's own styles select it by `[data-disabled]`, `[data-current]`, `:hover`, `:focus-visible`.

### rx.ui.pagination.first

The step to the first page.

- Renders: UI SDK's `PaginationFirst` `[data-slot="pagination-first"]`.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → UI SDK's `PaginationFirst` `[data-slot="pagination-first"]`.
- Also takes `as_child`, the DOM events (`on_click`, `on_focus`, `on_blur`, ...).

Styling hooks:

- Selector: `[data-slot="pagination-first"]`
- `data-disabled`: Present on a step at the end it goes to, beside `aria-disabled`. It stays focusable and does nothing.
- rx.ui's own styles select it by `[data-disabled]`, `[data-current]`, `:hover`, `:focus-visible`.

### rx.ui.pagination.last

The step to the last page.

- Renders: UI SDK's `PaginationLast` `[data-slot="pagination-last"]`.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → UI SDK's `PaginationLast` `[data-slot="pagination-last"]`.
- Also takes `as_child`, the DOM events (`on_click`, `on_focus`, `on_blur`, ...).

Styling hooks:

- Selector: `[data-slot="pagination-last"]`
- `data-disabled`: Present on a step at the end it goes to, beside `aria-disabled`. It stays focusable and does nothing.
- rx.ui's own styles select it by `[data-disabled]`, `[data-current]`, `:hover`, `:focus-visible`.

### rx.ui.pagination.ellipsis

A gap in the range of pages. It shows "…" and is hidden from screen readers.

- Renders: UI SDK's `PaginationEllipsis`.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → UI SDK's `PaginationEllipsis`.
- Also takes the DOM events (`on_click`, `on_focus`, `on_blur`, ...).
