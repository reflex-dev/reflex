# Name every control

People using screen readers find controls by their names, and so do tests
and agents that drive the page. Every button, input, switch, checkbox,
select, slider, tab and menu item needs one.

## How each control gets its name

| Control                               | Name it with                                                       |
| ------------------------------------- | ------------------------------------------------------------------ |
| `rx.ui.button`, `rx.ui.link`          | Its text. An icon alone needs `aria_label`                         |
| `rx.ui.icon_button`                   | `aria_label="Delete"`, always                                      |
| `rx.ui.checkbox("Accept terms")`      | Its text: the shortcut renders the label                           |
| `rx.ui.switch`                        | Wrap it with its text in a label: `rx.ui.text(rx.ui.switch(...), " Notifications", as_="label")`, or `aria_label` |
| `rx.ui.input`, `rx.ui.text_area`      | `rx.ui.form.label` in a `rx.ui.form.field`, or `rx.ui.text("Email", as_="label", html_for="email")` with `id="email"`, or `aria_label`. A placeholder is not a name |
| `rx.ui.select`                        | The trigger: `rx.ui.select.trigger(aria_label="Plan")` in the composed form, or `custom_attrs={"aria-label": "Plan"}` on the shortcut. `aria_label=` on `rx.ui.select(...)` lands on the root, which renders no element |
| `rx.ui.radio_group`, `rx.ui.checkbox_group`, `rx.ui.segmented_control` | Each item's text; the group's `aria_label` names the group |
| `rx.ui.slider`                        | `aria_label`: it reaches the thumb                                 |
| `rx.ui.tabs.trigger`                  | Its text                                                           |
| `rx.ui.dialog.content`, `rx.ui.alert_dialog.content` | A `rx.ui.dialog.title` inside it, and a description when the dialog asks something |
| `rx.ui.tooltip`                       | Its `content` names or describes its trigger; the trigger still needs a name of its own when it has no text |

Each component's page says where `aria_label` lands ("Attributes"). When it
says "dropped", the part renders no element: name the part that does.

## Rules

- **Visible labels first.** A label people can see helps everyone; use
  `aria_label` when the design has none, as for an icon button.
- **One name per control, and unique on the page** where two controls do
  different things ("Delete invoice 42", not "Delete" twice).
- **Headings in order.** One `rx.ui.heading(as_="h1")` per page, then `h2`,
  `h3`. `size` sets the look, `as_` the level.
- **Color is not the only signal.** A red badge also says "Failed".
- **Contrast.** Text against its background 4.5:1, control edges and focus
  rings 3:1. The theme's steps meet it when used as meant: text on step 11 or
  12, solid fills on step 9 with `tokens.accent.contrast` text.
- **Don't remove focus rings.** `outline: none` without a replacement makes
  the keyboard invisible.
- **Use the component, not `role=`.** rx.ui's components carry the roles,
  states and keyboard of the WAI-ARIA patterns. A `role` on an `rx.el.div`
  carries none of that.
