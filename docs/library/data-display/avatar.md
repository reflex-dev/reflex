---
components:
  - rx.avatar
Avatar: |
  lambda **props: rx.hstack(
      rx.avatar(
          src="https://web.reflex-assets.dev/other/logo.jpg",
          alt="Reflex logo",
          **props
      ),
      rx.avatar(
          fallback="RX",
          **props
      ),
      spacing="3",
  )
---

# Avatar

```python exec
import reflex as rx
```

The Avatar component is used to represent a user, and display their profile pictures or fallback texts such as initials.

## Basic Example

To create an avatar component with an image, pass the image URL as the `src` prop and describe the image with `alt`.

```python demo
rx.avatar(src="https://web.reflex-assets.dev/other/logo.jpg", alt="Reflex logo")
```

```python test
def test_avatar_shows_image(demo):
    expect(demo.get_by_role("img")).to_have_attribute(
        "src", "https://web.reflex-assets.dev/other/logo.jpg"
    )
```

To display a text such as initials, set the `fallback` prop without passing the `src` prop.

```python demo
rx.avatar(fallback="RX")
```

```python test
def test_avatar_shows_fallback_initials(demo):
    expect(demo.locator(".rt-AvatarFallback")).to_have_text("RX")
    expect(demo.get_by_role("img")).to_have_count(0)
```

## Styling


### Size

The `size` prop controls the size and spacing of the avatar. The acceptable size is from `"1"` to `"9"`, with `"3"` being the default.

```python demo
rx.flex(
    rx.avatar(
        src="https://web.reflex-assets.dev/other/logo.jpg",
        alt="Reflex logo",
        fallback="RX",
        size="1",
    ),
    rx.avatar(
        src="https://web.reflex-assets.dev/other/logo.jpg",
        alt="Reflex logo",
        fallback="RX",
        size="2",
    ),
    rx.avatar(
        src="https://web.reflex-assets.dev/other/logo.jpg",
        alt="Reflex logo",
        fallback="RX",
        size="3",
    ),
    rx.avatar(
        src="https://web.reflex-assets.dev/other/logo.jpg",
        alt="Reflex logo",
        fallback="RX",
    ),
    rx.avatar(
        src="https://web.reflex-assets.dev/other/logo.jpg",
        alt="Reflex logo",
        fallback="RX",
        size="4",
    ),
    rx.avatar(
        src="https://web.reflex-assets.dev/other/logo.jpg",
        alt="Reflex logo",
        fallback="RX",
        size="5",
    ),
    rx.avatar(
        src="https://web.reflex-assets.dev/other/logo.jpg",
        alt="Reflex logo",
        fallback="RX",
        size="6",
    ),
    rx.avatar(
        src="https://web.reflex-assets.dev/other/logo.jpg",
        alt="Reflex logo",
        fallback="RX",
        size="7",
    ),
    rx.avatar(
        src="https://web.reflex-assets.dev/other/logo.jpg",
        alt="Reflex logo",
        fallback="RX",
        size="8",
    ),
    spacing="1",
)
```

```python test
def test_avatar_sizes(demo):
    expect(demo.locator(".rt-AvatarRoot")).to_have_count(9)
    expect(demo.get_by_role("img")).to_have_count(9)
```

### Variant

The `variant` prop controls the visual style of the avatar fallback text. The variant can be `"solid"` or `"soft"`. The default is `"soft"`.

```python demo
rx.flex(
    rx.avatar(fallback="RX", variant="solid"),
    rx.avatar(fallback="RX", variant="soft"),
    rx.avatar(fallback="RX"),
    spacing="2",
)
```

```python test
def test_avatar_variants(demo):
    expect(demo.get_by_text("RX")).to_have_count(3)
    expect(demo.locator(".rt-AvatarRoot.rt-variant-solid")).to_have_count(1)
    expect(demo.locator(".rt-AvatarRoot.rt-variant-soft")).to_have_count(2)
```

### Color Scheme

The `color_scheme` prop sets a specific color to the fallback text, ignoring the global theme.

```python demo
rx.flex(
    rx.avatar(fallback="RX", color_scheme="indigo"),
    rx.avatar(fallback="RX", color_scheme="sky"),
    rx.avatar(fallback="RX", color_scheme="bronze"),
    rx.avatar(fallback="RX", color_scheme="crimson"),
    spacing="2",
)
```

```python test
def test_avatar_color_schemes(demo):
    avatars = demo.locator(".rt-AvatarRoot")
    expect(avatars).to_have_count(4)
    for i, color in enumerate(["indigo", "sky", "bronze", "crimson"]):
        expect(avatars.nth(i)).to_have_attribute("data-accent-color", color)
```

### High Contrast

The `high_contrast` prop increases color contrast of the fallback text with the background.

```python demo
rx.grid(
    rx.avatar(fallback="RX", variant="solid"),
    rx.avatar(fallback="RX", variant="solid", high_contrast=True),
    rx.avatar(fallback="RX", variant="soft"),
    rx.avatar(fallback="RX", variant="soft", high_contrast=True),
    rows="2",
    spacing="2",
    flow="column",
)
```

```python test
def test_avatar_high_contrast(demo):
    expect(demo.get_by_text("RX")).to_have_count(4)
    expect(demo.locator(".rt-AvatarRoot.rt-high-contrast")).to_have_count(2)
```

### Radius

The `radius` prop sets specific radius value, ignoring the global theme. It can take values `"none" | "small" | "medium" | "large" | "full"`.

```python demo
rx.grid(
    rx.avatar(
        src="https://web.reflex-assets.dev/other/logo.jpg",
        alt="Reflex logo",
        fallback="RX",
        radius="none",
    ),
    rx.avatar(fallback="RX", radius="none"),
    rx.avatar(
        src="https://web.reflex-assets.dev/other/logo.jpg",
        alt="Reflex logo",
        fallback="RX",
        radius="small",
    ),
    rx.avatar(fallback="RX", radius="small"),
    rx.avatar(
        src="https://web.reflex-assets.dev/other/logo.jpg",
        alt="Reflex logo",
        fallback="RX",
        radius="medium",
    ),
    rx.avatar(fallback="RX", radius="medium"),
    rx.avatar(
        src="https://web.reflex-assets.dev/other/logo.jpg",
        alt="Reflex logo",
        fallback="RX",
        radius="large",
    ),
    rx.avatar(fallback="RX", radius="large"),
    rx.avatar(
        src="https://web.reflex-assets.dev/other/logo.jpg",
        alt="Reflex logo",
        fallback="RX",
        radius="full",
    ),
    rx.avatar(fallback="RX", radius="full"),
    rows="2",
    spacing="2",
    flow="column",
)
```

```python test
def test_avatar_radius(demo):
    expect(demo.locator(".rt-AvatarRoot")).to_have_count(10)
    expect(demo.get_by_role("img")).to_have_count(5)
    expect(demo.get_by_text("RX")).to_have_count(5)
```

### Fallback

The `fallback` prop indicates the rendered text when the `src` cannot be loaded.

```python demo
rx.flex(
    rx.avatar(fallback="RX"),
    rx.avatar(fallback="PC"),
    spacing="2",
)
```

```python test
def test_avatar_fallbacks(demo):
    expect(demo.locator(".rt-AvatarFallback")).to_have_text(["RX", "PC"])
```

## Final Example

As part of a user profile page, the Avatar component is used to display the user's profile picture, with the fallback text showing the user's initials. The picture sits beside the user's name, so `alt=""` marks it as decorative. Text components displays the user's full name and username handle and a Button component shows the edit profile button.

```python demo
rx.flex(
    rx.avatar(
        src="https://web.reflex-assets.dev/other/logo.jpg",
        alt="",
        fallback="RU",
        size="9",
    ),
    rx.text("Reflex User", weight="bold", size="4"),
    rx.text("@reflexuser", color_scheme="gray"),
    rx.button("Edit Profile", color_scheme="indigo", variant="solid"),
    direction="column",
    spacing="1",
)
```

```python test
def test_avatar_profile_card(demo):
    avatar = demo.locator("img")
    expect(avatar).to_have_attribute("alt", "")
    expect(avatar).to_have_attribute(
        "src", "https://web.reflex-assets.dev/other/logo.jpg"
    )
    expect(demo.get_by_text("Reflex User")).to_be_visible()
    expect(demo.get_by_text("@reflexuser")).to_be_visible()
    expect(demo.get_by_role("button", name="Edit Profile")).to_be_visible()
```
