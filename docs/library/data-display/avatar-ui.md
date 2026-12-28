---
components:
  - rx.ui.avatar
---
```python exec
import reflex as rx
```

# Avatar

`rx.ui.avatar` takes the props of `rx.avatar` and renders an image with a fallback whose styles are compiled at build time. The [API reference](#api-reference) below lists the props of each part, its events with what their handlers receive, and the element it renders; [rx.ui](/rx-ui/overview/) covers installing the package.

## Basic Example

```python demo
rx.ui.flex(
    rx.ui.avatar(
        src="https://web.reflex-assets.dev/other/logo.jpg",
        alt="Reflex logo",
        fallback="RX",
    ),
    rx.ui.avatar(fallback="RX"),
    rx.ui.avatar(fallback="RX", variant="solid", radius="full"),
    spacing="3",
)
```

```python test
def test_ui_avatar_image_and_fallbacks(demo, page):
    # Serve the logo locally, so the image loads without the network.
    page.route(
        "https://web.reflex-assets.dev/other/logo.jpg",
        lambda route: route.fulfill(
            body='<svg xmlns="http://www.w3.org/2000/svg" width="8" height="8"/>',
            content_type="image/svg+xml",
        ),
    )
    page.reload(wait_until="domcontentloaded")
    avatars = demo.locator('[data-slot="avatar"]')
    expect(avatars).to_have_count(3)
    expect(avatars.first).to_have_attribute("data-loading-status", "loaded")
    image = avatars.first.get_by_role("img", name="Reflex logo")
    expect(image).to_be_visible()
    expect(image).to_have_attribute(
        "src", "https://web.reflex-assets.dev/other/logo.jpg"
    )
    expect(avatars.first.locator('[data-slot="avatar-fallback"]')).to_have_count(0)
    expect(avatars.nth(1)).to_have_text("RX")
    expect(avatars.nth(2)).to_have_text("RX")
```

The fallback is in the page the server sends and shows until the image has
loaded. `rx.avatar` renders both once JavaScript has run.

## Sizes

```python demo
rx.ui.flex(
    *[rx.ui.avatar(fallback="RX", size=str(size)) for size in range(1, 7)],
    spacing="3",
    align="center",
)
```

```python test
def test_ui_avatar_sizes(demo):
    avatars = demo.locator('[data-slot="avatar"]')
    expect(avatars).to_have_text(["RX"] * 6)
    sizes = avatars.evaluate_all(
        "els => els.map(el => [el.offsetWidth, el.offsetHeight])"
    )
    assert sizes == [[24, 24], [32, 32], [40, 40], [48, 48], [64, 64], [80, 80]]
```
