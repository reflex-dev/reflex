---
components:
  - rx.ui.otp_input.root
  - rx.ui.otp_input.group
  - rx.ui.otp_input.slot
  - rx.ui.otp_input.separator
---
```python exec
import reflex as rx
```

# OTP Input

`rx.ui.otp_input` takes a one-time code, like a sign-in or verification code, with a box for each character. Its behaviour comes from UI SDK's OTP input: one native input holds the code, so pasting, undo, form submission and the codes phones and password managers offer (`autocomplete="one-time-code"`) all work, and the slots show its characters. Groups and separators change how the code reads, not how many fields there are. [rx.ui](/rx-ui/overview/) covers installing the package.

## Basic Example

```python demo exec
class UIOTPInputState(rx.State):
    code: str = ""
    verified: str = ""

    @rx.event
    def set_code(self, value: str):
        self.code = value

    @rx.event
    def verify(self, value: str):
        self.verified = value


def ui_otp_input_example():
    return rx.ui.flex(
        rx.ui.otp_input(
            groups=[3, 3],
            value=UIOTPInputState.code,
            on_value_change=UIOTPInputState.set_code,
            on_value_commit=UIOTPInputState.verify,
            aria_label="Verification code",
        ),
        rx.ui.text("Verified: ", UIOTPInputState.verified),
        direction="column",
        spacing="3",
    )
```

```python test
def test_ui_otp_input_commits_full_code(demo):
    code = demo.get_by_role("textbox", name="Verification code")
    slots = demo.locator('[data-slot="otp-input-slot"]')
    verified = demo.get_by_role("paragraph")
    expect(slots).to_have_count(6)
    expect(demo.locator('[data-slot="otp-input-group"]')).to_have_count(2)
    expect(demo.locator('[data-slot="otp-input-separator"]')).to_have_count(1)
    expect(code).to_have_attribute("autocomplete", "one-time-code")
    code.click()
    code.press_sequentially("12345")
    expect(code).to_have_value("12345")
    expect(slots).to_have_text(["1", "2", "3", "4", "5", ""])
    expect(verified).to_have_text("Verified:")
    code.press("6")
    expect(verified).to_have_text("Verified: 123456")
    expect(demo.locator('[data-slot="otp-input"]')).to_have_attribute(
        "data-complete", ""
    )
    code.press("Backspace")
    expect(code).to_have_value("12345")
    expect(verified).to_have_text("Verified: 123456")
```

`on_value_change` receives the code on every change: typing, a paste, undo, autofill or a form reset. `on_value_commit` receives the whole code when a change fills every slot, to verify it. A field bound to state shows what is typed at once: no key is lost while the state catches up.

`max_length` is how many characters the code has (6 by default); `groups` splits its slots into runs, with a separator between two. The `id` and the `aria_*` attributes of the root are the native input's.

## Pattern

`pattern` says which characters the code accepts: `"digits"`, `"letters"` or `"alphanumeric"`, or the source of a regular expression each character must match, like `"[0-9A-F]"`. Anything else typed or pasted is dropped, and a pasted `123-456` loses its dash. `input_mode` chooses the keyboard of a touch screen separately.

```python demo
rx.ui.otp_input(
    max_length=4, pattern="[0-9A-F]", input_mode="text", aria_label="Device code"
)
```

```python test
def test_ui_otp_input_pattern_drops_other_characters(demo):
    code = demo.get_by_role("textbox", name="Device code")
    expect(code).to_have_attribute("maxlength", "4")
    code.click()
    code.press_sequentially("1x2-AB")
    expect(code).to_have_value("12AB")
    expect(demo.locator('[data-slot="otp-input-slot"]')).to_have_text([
        "1",
        "2",
        "A",
        "B",
    ])
```

## Sizes and Variants

`size` (`"1"` to `"3"`), `variant` (`"surface"`, `"classic"` or `"soft"`), `color_scheme` and `radius` draw each slot as a text field draws its box. The slot typing goes to is ringed, and draws a blinking caret while it is empty (steady when the system asks for reduced motion).

```python demo
rx.ui.flex(
    rx.ui.otp_input(max_length=4, size="1", aria_label="Small"),
    rx.ui.otp_input(max_length=4, variant="classic", aria_label="Classic"),
    rx.ui.otp_input(
        max_length=4, size="3", variant="soft", radius="full", aria_label="Soft"
    ),
    direction="column",
    spacing="3",
)
```

```python test
def test_ui_otp_input_sizes_and_variants(demo):
    for name in ["Small", "Classic", "Soft"]:
        expect(demo.get_by_role("textbox", name=name)).to_have_attribute(
            "maxlength", "4"
        )
    roots = demo.locator('[data-slot="otp-input"]')
    expect(roots).to_have_count(3)
    for index, height in enumerate(["24px", "32px", "40px"]):
        slots = roots.nth(index).locator('[data-slot="otp-input-slot"]')
        expect(slots).to_have_count(4)
        expect(slots.first).to_have_css("height", height)
    expect(roots.nth(2).locator('[data-slot="otp-input-slot"]').first).to_have_css(
        "border-radius", "9999px"
    )
```

## Forms

`name` is what the code submits under, `form` the id of a form the input belongs to when it is not inside it, and `required` blocks the form until there is a code (a partial code is too short either way). `auto_complete` is the input's autocomplete, `"one-time-code"` by default. `disabled` stops the input and leaves it out of the form; `read_only` keeps it focusable and submitted while the code can't change. `auto_focus` focuses it on load, and `text_align` (`"start"`, `"center"` or `"end"`) is where the invisible input keeps its caret, which places the browser's own popups.

## Parts

The high-level `rx.ui.otp_input(...)` builds this anatomy. Compose the parts yourself for another layout:

- `rx.ui.otp_input.root` holds the code and the look of its slots, which it hands every slot below it.
- `rx.ui.otp_input.group` is a run of slots.
- `rx.ui.otp_input.slot` shows the character at its `index`, from 0.
- `rx.ui.otp_input.separator` stands between two groups: a dash without children.

```python demo
rx.ui.otp_input.root(
    rx.ui.otp_input.group(*[rx.ui.otp_input.slot(index=index) for index in range(2)]),
    rx.ui.otp_input.separator(rx.ui.text("/", size="3")),
    rx.ui.otp_input.group(*[
        rx.ui.otp_input.slot(index=index) for index in range(2, 4)
    ]),
    max_length=4,
    pattern="digits",
    aria_label="Expiry",
)
```

```python test
def test_ui_otp_input_composed_parts(demo):
    code = demo.get_by_role("textbox", name="Expiry")
    expect(demo.locator('[data-slot="otp-input-group"]')).to_have_count(2)
    expect(demo.locator('[data-slot="otp-input-separator"]')).to_have_text("/")
    code.click()
    code.press_sequentially("12a34")
    expect(code).to_have_value("1234")
    expect(demo.locator('[data-slot="otp-input-slot"]')).to_have_text([
        "1",
        "2",
        "3",
        "4",
    ])
```

## Styling

Every part keeps UI SDK's `data-slot` (`otp-input`, `otp-input-group`, `otp-input-slot`, `otp-input-separator`, and `otp-input-control` on the native input) and its state attributes: `data-complete`, `data-filled`, `data-focused` and `data-disabled` on the root and the groups; `data-filled`, `data-active` and `data-fake-caret` on a slot.

UI SDK's controller and debug option are not exposed: change the code through its state.
