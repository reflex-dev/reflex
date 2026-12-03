# rx.ui.timeline

A list of dated events, with one tab stop and the arrow keys between them.

Human docs, with live demos: https://reflex.dev/docs/library/data-display/timeline/ui/

## Example

```python
rx.ui.timeline(
    [
        {
            "title": "Deployed to production",
            "time": "Today, 2:32 PM",
            "date_time": "2026-11-10T14:32",
            "description": "Version 2.4.1 is live in every region.",
        },
        {
            "title": "Checks passed",
            "time": "Today, 2:20 PM",
            "date_time": "2026-11-10T14:20",
            "description": "312 tests and the bundle size budget.",
        },
        {
            "title": "Pull request merged",
            "time": "Today, 1:58 PM",
            "date_time": "2026-11-10T13:58",
            "description": "Ada merged Cache search results into main.",
        },
    ],
    aria_label="Activity",
)
```

## Parts

| Call | Renders | Goes inside |
| --- | --- | --- |
| `rx.ui.timeline.root` | UI SDK's `Timeline` `[data-slot="timeline"]` |   |
| `rx.ui.timeline.item` | UI SDK's `TimelineItem` `[data-slot="timeline-item"]` |   |
| `rx.ui.timeline.marker` | UI SDK's `TimelineMarker` `[data-slot="timeline-marker"]` |   |
| `rx.ui.timeline.connector` | UI SDK's `TimelineConnector` `[data-slot="timeline-connector"]` |   |
| `rx.ui.timeline.title` | UI SDK's `TimelineTitle` `[data-slot="timeline-title"]` |   |
| `rx.ui.timeline.time` | UI SDK's `TimelineTime` `[data-slot="timeline-time"]` |   |
| `rx.ui.timeline.description` | UI SDK's `TimelineDescription` `[data-slot="timeline-description"]` |   |

## API Reference

### rx.ui.timeline.root

A list of dated events, with one tab stop and the arrow keys between them.

- Renders: UI SDK's `Timeline` `[data-slot="timeline"]`.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → UI SDK's `Timeline` `[data-slot="timeline"]`.
- Also takes the DOM events (`on_click`, `on_focus`, `on_blur`, ...).

| Prop | Type | Description |
| --- | --- | --- |
| `orientation` | `"horizontal" \| "vertical"` | Which way the events run, and which arrow keys move between them: "vertical" (Up and Down) or "horizontal" (Left and Right). |
| `loop` | `bool` | Whether the arrow keys wrap from the last event to the first. |
| `feed` | `bool` | Whether the events are a feed that loads more as people scroll, rather than a list: each event becomes an article, and Page Down and Page Up move between them. |
| `busy` | `bool` | Whether a feed is loading or changing events, which sets aria-busy so screen readers wait. |
| `size` | `Responsive["1" \| "2" \| "3"]` | The size of the markers and the text: "1" - "3". |
| `variant` | `"outline" \| "soft" \| "solid"` | How the markers are drawn: "solid", "soft" or "outline". |
| `color_scheme` | `AccentColor` | The accent color of the complete and current events. |

Styling hooks:

- Selector: `[data-slot="timeline"]`
- `data-orientation` (`horizontal`, `vertical`): Which way the events run.
- `data-busy`: Present while a feed is loading or changing events, with `busy`.
- rx.ui's own styles select it by `[data-orientation='horizontal']`.

### rx.ui.timeline.item

One event: its marker, its connector to the next one and its text.

- Renders: UI SDK's `TimelineItem` `[data-slot="timeline-item"]`.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → UI SDK's `TimelineItem` `[data-slot="timeline-item"]`.
- Also takes the DOM events (`on_click`, `on_focus`, `on_blur`, ...).

| Prop | Type | Description |
| --- | --- | --- |
| `value` | `str` | Names the event. Generated when left out. |
| `status` | `"complete" \| "current" \| "upcoming"` | Where the event stands in a process: "complete", "current" or "upcoming". The current one says aria-current="step" and takes the tab stop first. |

Styling hooks:

- Selector: `[data-slot="timeline-item"]`
- `data-complete`: Present when the event's status is `complete`.
- `data-orientation` (`horizontal`, `vertical`): Which way the events run.
- `data-current`: Present when the event's status is `current`.
- `data-upcoming`: Present when the event's status is `upcoming`.
- `data-first`: Present on the first event. Written once it's in the page.
- `data-last`: Present on the last event. Written once it's in the page.
- rx.ui's own styles select it by `[data-orientation='horizontal']`, `:focus-visible`, `[data-last]`.

### rx.ui.timeline.marker

The dot on the line, or the icon it holds. Hidden from screen readers.

- Renders: UI SDK's `TimelineMarker` `[data-slot="timeline-marker"]`.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → UI SDK's `TimelineMarker` `[data-slot="timeline-marker"]`.
- Also takes the DOM events (`on_click`, `on_focus`, `on_blur`, ...).

Styling hooks:

- Selector: `[data-slot="timeline-marker"]`
- `data-complete`: Present when the event's status is `complete`.
- `data-orientation` (`horizontal`, `vertical`): Which way the events run.
- `data-current`: Present when the event's status is `current`.
- `data-upcoming`: Present when the event's status is `upcoming`.
- rx.ui's own styles select it by `[data-orientation='horizontal']`, `[data-complete]`, `[data-current]`.

### rx.ui.timeline.connector

The line to the next event, hidden after the last. Hidden from screen readers.

- Renders: UI SDK's `TimelineConnector` `[data-slot="timeline-connector"]`.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → UI SDK's `TimelineConnector` `[data-slot="timeline-connector"]`.
- Also takes the DOM events (`on_click`, `on_focus`, `on_blur`, ...).

Styling hooks:

- Selector: `[data-slot="timeline-connector"]`
- `data-complete`: Present when the event's status is `complete`.
- `data-orientation` (`horizontal`, `vertical`): Which way the events run.
- `data-current`: Present when the event's status is `current`.
- `data-upcoming`: Present when the event's status is `upcoming`.
- rx.ui's own styles select it by `[data-complete]`, `[data-orientation='horizontal']`.

### rx.ui.timeline.title

What happened: the name of the event.

- Renders: UI SDK's `TimelineTitle` `[data-slot="timeline-title"]`.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → UI SDK's `TimelineTitle` `[data-slot="timeline-title"]`.
- Also takes the DOM events (`on_click`, `on_focus`, `on_blur`, ...).

Styling hooks:

- Selector: `[data-slot="timeline-title"]`
- `data-complete`: Present when the event's status is `complete`.
- `data-orientation` (`horizontal`, `vertical`): Which way the events run.
- `data-current`: Present when the event's status is `current`.
- `data-upcoming`: Present when the event's status is `upcoming`.
- rx.ui's own styles select it by `[data-orientation='horizontal']`.

### rx.ui.timeline.time

When it happened: a ``time`` element.

- Renders: UI SDK's `TimelineTime` `[data-slot="timeline-time"]`.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → UI SDK's `TimelineTime` `[data-slot="timeline-time"]`.
- Also takes the DOM events (`on_click`, `on_focus`, `on_blur`, ...).

| Prop | Type | Description |
| --- | --- | --- |
| `date_time` | `str` | The date in a machine-readable form, such as "2026-11-10T14:32", while the text stays friendly. |

Styling hooks:

- Selector: `[data-slot="timeline-time"]`
- `data-complete`: Present when the event's status is `complete`.
- `data-orientation` (`horizontal`, `vertical`): Which way the events run.
- `data-current`: Present when the event's status is `current`.
- `data-upcoming`: Present when the event's status is `upcoming`.
- rx.ui's own styles select it by `[data-orientation='horizontal']`.

### rx.ui.timeline.description

More about the event.

- Renders: UI SDK's `TimelineDescription` `[data-slot="timeline-description"]`.
- Attributes: `aria_label`, `id`, `class_name`, `style`, `custom_attrs`, `on_click` → UI SDK's `TimelineDescription` `[data-slot="timeline-description"]`.
- Also takes the DOM events (`on_click`, `on_focus`, `on_blur`, ...).

Styling hooks:

- Selector: `[data-slot="timeline-description"]`
- `data-complete`: Present when the event's status is `complete`.
- `data-orientation` (`horizontal`, `vertical`): Which way the events run.
- `data-current`: Present when the event's status is `current`.
- `data-upcoming`: Present when the event's status is `upcoming`.
- rx.ui's own styles select it by `[data-orientation='horizontal']`.
