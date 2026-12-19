# Build an interface from rx.ui components

## 1. Find the components

Read `llms.txt` (path from `python -m reflex_components_ui.agents docs`) for
the full list, then pick from this table. Read each picked component's page,
`components/<name>.md`, before writing it.

| The person needs to                                 | Use                                                                    |
| --------------------------------------------------- | ---------------------------------------------------------------------- |
| Run an action                                       | `rx.ui.button`, or `rx.ui.icon_button` for one icon                    |
| Turn a setting on or off                            | `rx.ui.switch`                                                         |
| Agree to one thing                                  | `rx.ui.checkbox`                                                       |
| Choose several of a few options                     | `rx.ui.checkbox_group`, or `rx.ui.checkbox_cards` for large targets   |
| Choose one of a few options, all visible            | `rx.ui.radio_group`, `rx.ui.radio_cards`, or `rx.ui.segmented_control` for a compact row |
| Choose one from a popup list                        | `rx.ui.select`                                                         |
| Enter text                                          | `rx.ui.input` (`rx.ui.text_field`), or `rx.ui.text_area` for lines    |
| Pick a number or range by dragging                  | `rx.ui.slider`                                                         |
| Enter a date                                        | `rx.ui.date_input`, or `rx.ui.date_picker` with a calendar             |
| Pick dates from a month grid                        | `rx.ui.calendar`                                                       |
| Enter a time                                        | `rx.ui.time_input`                                                     |
| Submit values together                              | `rx.ui.form`, with `rx.ui.form.field` for a label and messages         |
| Confirm before an action                            | `rx.ui.alert_dialog`                                                   |
| Do a focused task over the page                     | `rx.ui.dialog`, or `rx.ui.drawer` from an edge                         |
| Edit or explore something beside its trigger        | `rx.ui.popover`                                                        |
| Preview a link                                      | `rx.ui.hover_card`                                                     |
| Name a control or add a short hint                  | `rx.ui.tooltip`                                                        |
| Choose actions from a button                        | `rx.ui.dropdown_menu` (`rx.ui.menu`)                                   |
| Choose actions from a right click                   | `rx.ui.context_menu`                                                   |
| Switch between panels                               | `rx.ui.tabs`                                                           |
| Show and hide sections                              | `rx.ui.accordion`                                                      |
| Show rows and columns of data                       | `rx.ui.table`                                                          |
| Show label and value pairs                          | `rx.ui.data_list`                                                      |
| Show a status or a count                            | `rx.ui.badge`                                                          |
| Show a message that needs attention                 | `rx.ui.callout`                                                        |
| Group related content                               | `rx.ui.card`, with `rx.ui.inset` for an edge-to-edge image             |
| Progress of a task                                  | `rx.ui.progress`, or `rx.ui.spinner` when its length is unknown        |
| A placeholder while content loads                   | `rx.ui.skeleton`                                                       |
| A user's image with a fallback                      | `rx.ui.avatar`                                                         |
| Styled scrolling                                    | `rx.ui.scroll_area`                                                    |
| Divide content                                      | `rx.ui.separator`                                                      |
| Show an icon                                        | `rx.icon("name")` (Lucide), in any rx.ui component: never a hand-drawn SVG |
| Lay out content                                     | `rx.ui.flex`, `rx.ui.vstack`, `rx.ui.hstack`, `rx.ui.grid`, `rx.ui.box`, `rx.ui.center`, `rx.ui.container`, `rx.ui.section`, `rx.ui.spacer`, `rx.ui.aspect_ratio` |
| Text                                                | `rx.ui.heading`, `rx.ui.text` (`.em`, `.strong`, `.kbd`...), `rx.ui.link`, `rx.ui.code`, `rx.ui.blockquote`, `rx.ui.list` |
| Theme part of a page                                | `rx.ui.theme`                                                          |
| Switch light and dark                               | `rx.ui.color_mode.button`, `.icon` or `.switch`                        |

`llms.txt` lists components the table doesn't, and is current for the
installed version: check it before deciding rx.ui has no component for a job.

### Don't hand-roll what rx.ui ships

Before you write `role=` or build an interactive widget from `rx.el` and
state, look for it above. Each of these, next to an installed rx.ui, is
almost always a bug: it misses the keyboard, focus and ARIA the component has.

| Hand-rolled                                            | Use                         |
| ------------------------------------------------------ | --------------------------- |
| `rx.el.div(role="listbox")`, a list of clickable rows to pick one | `rx.ui.select`, `rx.ui.radio_group` |
| `rx.el.div(role="dialog")`, a fixed overlay with a box | `rx.ui.dialog`              |
| A box shown on `on_mouse_enter`                         | `rx.ui.tooltip`, `rx.ui.hover_card` |
| `rx.el.div(role="menu")`, a button toggling a list      | `rx.ui.dropdown_menu`       |
| Buttons that show and hide panels                       | `rx.ui.tabs`                |
| A heading that toggles a section                        | `rx.ui.accordion`           |
| `rx.el.div(role="switch")`, a styled checkbox           | `rx.ui.switch`              |
| A row of toggle buttons for one choice                  | `rx.ui.segmented_control`   |
| `rx.el.div(role="progressbar")`, a bar of a width       | `rx.ui.progress`            |
| `rx.el.hr`, a 1px box                                   | `rx.ui.separator`           |

If nothing fits, use the closest `rx` component, or wrap a React component
the way the Reflex docs describe. Say in your report what was missing.

## 2. Put the parts together

- Children are positional, props are keyword arguments in snake_case:
  `rx.ui.button("Save", variant="soft", on_click=State.save)`.
- A component with parts is a namespace. `rx.ui.select(["a", "b"], ...)`
  builds root, trigger and list for you; `rx.ui.select.root(rx.ui.select.trigger(...),
  rx.ui.select.content(rx.ui.select.item("A", value="a")))` composes them.
  The page's Parts table says what goes inside what.
- A trigger part (`rx.ui.dialog.trigger`, `rx.ui.popover.trigger`,
  `rx.ui.tooltip`) renders as its one child: give it exactly one element,
  such as `rx.ui.button(...)`.
- Lists from state use `rx.foreach(State.items, lambda item: ...)`. Items in
  the shortcut form, like `rx.ui.select(State.options)`, take a list var.
- Conditions use `rx.cond(State.flag, a, b)`, not Python `if`.

## 3. Lay out a page

Start with `rx.ui.container` for a page width, `rx.ui.vstack` or
`rx.ui.grid` inside it, and `rx.ui.card` for groups. Use the layout props:

```python
class Dashboard(rx.State):
    today: str = "$1,204"
    week: str = "$8,930"


rx.ui.container(
    rx.ui.vstack(
        rx.ui.heading("Revenue", size="6"),
        rx.ui.grid(
            rx.ui.card(rx.ui.text("Today"), rx.ui.heading(Dashboard.today, size="7")),
            rx.ui.card(
                rx.ui.text("This week"), rx.ui.heading(Dashboard.week, size="7")
            ),
            columns=rx.breakpoints(initial="1", sm="2"),
            spacing="4",
        ),
        spacing="5",
    ),
    size="3",
)
```

`spacing`, `columns` and `size` are props, so a value per breakpoint uses the
widths of Radix (see styling.md).
