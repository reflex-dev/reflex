---
components:
  - rx.ui.timeline.root
  - rx.ui.timeline.item
  - rx.ui.timeline.marker
  - rx.ui.timeline.connector
  - rx.ui.timeline.title
  - rx.ui.timeline.time
  - rx.ui.timeline.description
---
```python exec
import reflex as rx
```

# Timeline

`rx.ui.timeline` shows dated events in order, like an activity feed, a changelog or an order's progress. It renders the parts of a UI SDK timeline, whose styles are compiled at build time: UI SDK makes the events a list (or a feed of articles) with one tab stop, moves between them with the arrow keys, Home and End, names each event by its title and describes it by its time and description, and marks the current step with `aria-current="step"`. [rx.ui](/rx-ui/overview/) covers installing the package.

## Parts

| Part | Renders | Does |
| --- | --- | --- |
| `rx.ui.timeline.root` | a `div`, a `list` or a `feed` | Holds the events, with one tab stop. |
| `rx.ui.timeline.item` | a `div`, a `listitem` or an `article` | One event, which the arrow keys move to. |
| `rx.ui.timeline.marker` | a `div` | The dot on the line, or an icon inside it. Hidden from screen readers. |
| `rx.ui.timeline.connector` | a `div` | The line to the next event, not drawn after the last. Hidden from screen readers. |
| `rx.ui.timeline.title` | a `div` | What happened: the event's name. |
| `rx.ui.timeline.time` | a `time` | When it happened. |
| `rx.ui.timeline.description` | a `div` | More about the event. |

## Basic Example

`rx.ui.timeline` takes a list of events, each a dict of `title`, `time`, `date_time`, `description`, `status` and `value`, all optional, and renders an item for each. Name the timeline with `aria_label`.

```python demo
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

```python test
def test_ui_timeline_events_and_keyboard(demo, page):
    timeline = demo.get_by_role("list", name="Activity")
    items = timeline.get_by_role("listitem")
    expect(items).to_have_count(3)
    expect(timeline.locator('[data-slot="timeline-title"]')).to_have_text([
        "Deployed to production",
        "Checks passed",
        "Pull request merged",
    ])
    times = timeline.locator("time")
    expect(times).to_have_text(["Today, 2:32 PM", "Today, 2:20 PM", "Today, 1:58 PM"])
    assert times.evaluate_all("els => els.map(el => el.dateTime)") == [
        "2026-11-10T14:32",
        "2026-11-10T14:20",
        "2026-11-10T13:58",
    ]
    expect(timeline.locator('[data-slot="timeline-description"]')).to_have_text([
        "Version 2.4.1 is live in every region.",
        "312 tests and the bundle size budget.",
        "Ada merged Cache search results into main.",
    ])
    first = timeline.get_by_role("listitem", name="Deployed to production")
    expect(first).to_have_attribute("tabindex", "0")
    first.focus()
    page.keyboard.press("ArrowDown")
    expect(timeline.get_by_role("listitem", name="Checks passed")).to_be_focused()
    page.keyboard.press("End")
    expect(timeline.get_by_role("listitem", name="Pull request merged")).to_be_focused()
    page.keyboard.press("Home")
    expect(first).to_be_focused()
```

Tab into the activity, then use Up and Down to move between events.

## Status

Give each event a `status` of `"complete"`, `"current"` or `"upcoming"` for a process. The current event says `aria-current="step"` and Tab lands on it first; complete events and the line after them take the accent color. Say the status in the title or description too, since the marker shows it only to sighted people.

```python demo
rx.ui.timeline.root(
    rx.ui.timeline.item(
        rx.ui.timeline.marker(),
        rx.ui.timeline.connector(),
        rx.ui.timeline.title("Order placed"),
        rx.ui.timeline.time("Nov 1", date_time="2026-11-01"),
        status="complete",
    ),
    rx.ui.timeline.item(
        rx.ui.timeline.marker(),
        rx.ui.timeline.connector(),
        rx.ui.timeline.title("Shipped, in progress"),
        rx.ui.timeline.time("Nov 3", date_time="2026-11-03"),
        rx.ui.timeline.description("On its way with the carrier."),
        status="current",
    ),
    rx.ui.timeline.item(
        rx.ui.timeline.marker(),
        rx.ui.timeline.connector(),
        rx.ui.timeline.title("Delivered"),
        rx.ui.timeline.time("Nov 5", date_time="2026-11-05"),
        status="upcoming",
    ),
    aria_label="Order status",
)
```

```python test
def test_ui_timeline_status(demo):
    timeline = demo.get_by_role("list", name="Order status")
    items = timeline.get_by_role("listitem")
    expect(items.locator('[data-slot="timeline-title"]')).to_have_text([
        "Order placed",
        "Shipped, in progress",
        "Delivered",
    ])
    expect(items.nth(0)).to_have_attribute("data-complete", "")
    expect(items.nth(1)).to_have_attribute("data-current", "")
    expect(items.nth(2)).to_have_attribute("data-upcoming", "")
    current = timeline.locator('[aria-current="step"]')
    expect(current).to_have_count(1)
    expect(current).to_have_accessible_name("Shipped, in progress")
    # Tab lands on the current event.
    tabindexes = items.evaluate_all("els => els.map(el => el.tabIndex)")
    assert tabindexes == [-1, 0, -1]
    expect(items.nth(1).locator("time")).to_have_text("Nov 3")
    expect(items.nth(1).locator('[data-slot="timeline-description"]')).to_have_text(
        "On its way with the carrier."
    )
```

## Variants, Sizes and Colors

`variant` draws the markers `"solid"` (the default), `"soft"` or `"outline"`; `size` is `"1"` to `"3"`; `color_scheme` changes the accent of the complete and current events.

```python demo
rx.ui.flex(
    *[
        rx.ui.timeline(
            [
                {"title": "Placed", "status": "complete"},
                {"title": "Shipped", "status": "current"},
                {"title": "Delivered", "status": "upcoming"},
            ],
            variant=variant,
            size=size,
            color_scheme="grass",
            aria_label=f"{variant} timeline",
        )
        for variant, size in [("solid", "1"), ("soft", "2"), ("outline", "3")]
    ],
    spacing="6",
)
```

```python test
def test_ui_timeline_variants_and_sizes(demo):
    names = ["solid timeline", "soft timeline", "outline timeline"]
    markers = []
    for name in names:
        timeline = demo.get_by_role("list", name=name)
        expect(timeline.locator('[data-slot="timeline-title"]')).to_have_text([
            "Placed",
            "Shipped",
            "Delivered",
        ])
        expect(timeline.locator('[aria-current="step"]')).to_have_accessible_name(
            "Shipped"
        )
        markers.append(
            timeline.locator('[data-slot="timeline-marker"]').first.bounding_box()[
                "width"
            ]
        )
    # Sizes 1, 2 and 3.
    assert markers[0] < markers[1] < markers[2]
```

## Horizontal

`orientation="horizontal"` lays the events out in a row, like a roadmap: Left and Right move between them. `loop=False` stops the arrow keys at either end.

```python demo
rx.ui.timeline(
    [
        {"title": "Kickoff", "time": "January", "date_time": "2026-01"},
        {"title": "Design review", "time": "March", "date_time": "2026-03"},
        {"title": "Beta", "time": "June", "date_time": "2026-06"},
        {"title": "Launch", "time": "September", "date_time": "2026-09"},
    ],
    orientation="horizontal",
    loop=False,
    aria_label="Roadmap",
)
```

```python test
def test_ui_timeline_horizontal(demo, page):
    timeline = demo.get_by_role("list", name="Roadmap")
    expect(timeline).to_have_attribute("data-orientation", "horizontal")
    items = timeline.get_by_role("listitem")
    expect(items.locator('[data-slot="timeline-title"]')).to_have_text([
        "Kickoff",
        "Design review",
        "Beta",
        "Launch",
    ])
    expect(items.locator("time")).to_have_text([
        "January",
        "March",
        "June",
        "September",
    ])
    boxes = items.evaluate_all(
        "els => els.map(el => [el.getBoundingClientRect().left, el.getBoundingClientRect().top])"
    )
    assert [left for left, _ in boxes] == sorted({left for left, _ in boxes})
    assert len({top for _, top in boxes}) == 1
    items.first.focus()
    page.keyboard.press("ArrowRight")
    expect(items.nth(1)).to_be_focused()
    page.keyboard.press("End")
    expect(items.nth(3)).to_be_focused()
    # loop=False: Right stops at the last event.
    page.keyboard.press("ArrowRight")
    expect(items.nth(3)).to_be_focused()
```

## Events in State

The list may be in state: the timeline renders an item for each row.

```python demo exec
class UITimelineState(rx.State):
    updates: list[dict[str, str]] = [
        {
            "title": "Ada",
            "time": "Nov 10",
            "description": "Shipped the onboarding flow.",
        },
        {
            "title": "Grace",
            "time": "Nov 9",
            "description": "Fixed the flaky upload test.",
        },
    ]
    loading: bool = False

    @rx.event
    def load_more(self):
        self.updates.append({
            "title": "Linus",
            "time": "Nov 8",
            "description": "Moved the docs.",
        })


def ui_timeline_feed():
    return rx.ui.flex(
        rx.ui.button("Load More", on_click=UITimelineState.load_more),
        rx.ui.timeline(
            UITimelineState.updates,
            feed=True,
            busy=UITimelineState.loading,
            aria_label="Team updates",
        ),
        direction="column",
        spacing="3",
    )
```

```python test
def test_ui_timeline_feed_from_state(demo):
    feed = demo.get_by_role("feed", name="Team updates")
    articles = feed.get_by_role("article")
    expect(articles.locator('[data-slot="timeline-title"]')).to_have_text([
        "Ada",
        "Grace",
    ])
    expect(articles.locator("time")).to_have_text(["Nov 10", "Nov 9"])
    expect(articles.first).to_have_attribute("aria-setsize", "2")
    demo.get_by_role("button", name="Load More").click()
    expect(articles.locator('[data-slot="timeline-title"]')).to_have_text([
        "Ada",
        "Grace",
        "Linus",
    ])
    expect(articles.locator('[data-slot="timeline-description"]')).to_have_text([
        "Shipped the onboarding flow.",
        "Fixed the flaky upload test.",
        "Moved the docs.",
    ])
    expect(articles.nth(2)).to_have_attribute("aria-posinset", "3")
    expect(articles.first).to_have_attribute("aria-setsize", "3")
```

With `feed=True` the events are a feed of articles that loads more as people scroll, and Page Down and Page Up move between articles; `busy` says it is loading, so screen readers wait.

## Props

| Prop | On | Type | Does |
| --- | --- | --- | --- |
| `orientation` | root | `"vertical"`, `"horizontal"` | Which way the events run, and which arrow keys move between them. |
| `loop` | root | `bool` | Whether the arrow keys wrap from the last event to the first. |
| `feed` | root | `bool` | Make the events a feed of articles rather than a list. |
| `busy` | root | `bool` | A feed is loading or changing events: sets `aria-busy`. |
| `size` | root | `"1"` - `"3"` | The size of the markers and the text. |
| `variant` | root | `"solid"`, `"soft"`, `"outline"` | How the markers are drawn. |
| `color_scheme` | root | an accent color | The color of complete and current events. |
| `value` | item | `str` | Names the event. |
| `status` | item | `"complete"`, `"current"`, `"upcoming"` | Where the event stands in a process. |
| `date_time` | time | `str` | The machine-readable date, such as `"2026-11-10T14:32"`. |

A timeline fires no events of its own: put buttons or links inside an event, and Tab reaches them from it.

## Styling

Each part keeps UI SDK's `data-slot` (`timeline`, `timeline-item`, `timeline-marker`, `timeline-connector`, `timeline-title`, `timeline-time`, `timeline-description`) and its state attributes: `data-orientation` on every part, `data-complete`, `data-current` and `data-upcoming` on an event and its parts, `data-first` and `data-last` on the first and last items, and `data-busy` on a busy feed. The root writes `--timeline-count` and each item `--timeline-index`.

```python demo
rx.ui.timeline.root(
    rx.ui.timeline.item(
        rx.ui.timeline.marker(rx.icon("check", size=10)),
        rx.ui.timeline.connector(),
        rx.ui.timeline.title(
            "Payment received",
            style={
                "color": {
                    "default": "inherit",
                    "[data-complete]": rx.ui.tokens.accent[11],
                }
            },
        ),
        status="complete",
    ),
    rx.ui.timeline.item(
        rx.ui.timeline.marker(),
        rx.ui.timeline.title("Invoice sent"),
        status="upcoming",
    ),
    aria_label="Invoice",
)
```

```python test
def test_ui_timeline_styling_by_state(demo):
    timeline = demo.get_by_role("list", name="Invoice")
    items = timeline.get_by_role("listitem")
    titles = items.locator('[data-slot="timeline-title"]')
    expect(titles).to_have_text(["Payment received", "Invoice sent"])
    expect(items.first.locator('[data-slot="timeline-marker"] svg')).to_have_attribute(
        "class", "lucide lucide-check"
    )
    # The last event has no connector.
    expect(timeline.locator('[data-slot="timeline-connector"]')).to_have_count(1)
    colors = titles.evaluate_all("els => els.map(el => getComputedStyle(el).color)")
    root_color = timeline.evaluate("el => getComputedStyle(el).color")
    # The complete title takes the accent color; the other inherits.
    assert colors[1] == root_color
    assert colors[0] != root_color
```
