---
title: "rx.ui: Compiled Components"
meta_description: "rx.ui components take the props of the Radix-backed rx components and compile to plain HTML elements with static CSS. Install the ui extra and add UIPlugin."
---

```python exec
import reflex as rx
from reflex_docs.pages.docs import ui_library_pages
```

# rx.ui

`rx.ui` is a set of components that take the same props as the Radix-backed
`rx` components and render plain HTML elements. Their styles are compiled to
static CSS by [StyleX](https://stylexjs.com) in your app's own build, and their
behaviour comes from the browser and a few small scripts, so no component
library is shipped to the browser.

Moving a component is an import change:

```python
# Before
rx.button("Save", variant="soft", size="2")

# After
rx.ui.button("Save", variant="soft", size="2")
```

The look follows Radix Themes, pixel for pixel where the browser allows it.
Where a component differs from its Radix counterpart, its page lists the
difference under "Differences from Radix". Each difference is checked by a
parity test that fails when the difference stops happening, so the lists stay
current.

```md alert warning
# `rx.ui` is a pre-release.
The package is optional and its API may still change. The `rx` components are
unchanged and remain supported.
```

## Installation

`rx.ui` lives in the `reflex-components-ui` package, which the `ui` extra of
Reflex installs:

```bash
pip install 'reflex[ui]'
```

Then add `UIPlugin` to the plugins in `rxconfig.py`. It adds StyleX to the
build and wraps every page in the element that carries the theme:

```python
import reflex as rx

config = rx.Config(
    app_name="my_app",
    plugins=[rx.plugins.UIPlugin()],
)
```

Without the plugin a compile stops with:

```text
rx.ui components need rx.plugins.UIPlugin() in rxconfig.py plugins.
```

Without the package, `rx.ui` raises:

```text
ModuleNotFoundError: `rx.ui` requires the reflex-components-ui package, which is not installed. Install it with `pip install 'reflex[ui]'`.
```

## What It Costs

- **An app that does not opt in pays nothing.** `rx.ui` is imported on first
  use, so `import reflex` does not load it, and without `UIPlugin` the build
  is unchanged.
- **The plugin** adds the theme of the app to every page: about 4.6 kB of
  gzipped CSS for the theme's accent and gray, and 0.6 kB of gzipped
  JavaScript in the chunk every page already loads. StyleX and its Vite plugin
  run only during the build.
- **Each component** adds only its own compiled classes. A component that
  needs a script, such as a select or a dialog, adds a small one to the pages
  that use it, and a page without it does not load it.

## Using Both

`rx` and `rx.ui` components can be mixed on one page, so an app can move one
component at a time. The theme element of `UIPlugin` sits inside the theme of
Radix Themes, and styles compiled by `rx.ui` sit in a cascade layer, so CSS of
your own beats them (see [Cascade Layers](/rx-ui/styling/#cascade-layers-and-tailwind)).
Give `UIPlugin` the same accent and radius as `rx.theme` so the two match:

```python
config = rx.Config(
    app_name="my_app",
    plugins=[
        rx.plugins.UIPlugin(
            theme=rx.ui.Theme(accent_color="violet", radius="large"),
        ),
    ],
)
```

The [Theming and Tokens](/rx-ui/theming/) page covers the theme options.

## Components

Each library page that has an `rx.ui` version has an **rx.ui** tab beside the
`rx` one, with live examples, the props, and the differences from Radix.

```python eval
rx.el.ul(
    *(
        rx.el.li(
            rx.el.a(
                title,
                href=route,
                class_name="docs-text-link underline underline-offset-4",
            ),
            ": ",
            ", ".join(name for _, name in components),
            class_name="mb-1 text-sm leading-6 text-secondary-11",
        )
        for title, (route, components) in sorted(
            (title, (route, components))
            for route, title, components in ui_library_pages.values()
        )
    ),
    class_name="list-disc pl-6 mb-6",
)
```

## Learn More

- [Styling](/rx-ui/styling/): how styles compile, what `style` accepts, and
  what each kind of dynamic value costs.
- [Theming and Tokens](/rx-ui/theming/): the theme of the app, nested themes
  and the design tokens.
