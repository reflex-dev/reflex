---
title: "rx.ui: Compiled Components"
meta_description: "rx.ui components take the props of the Radix-backed rx components and compile their styles to static CSS, with behaviour from UI SDK. Install the ui extra and add UIPlugin."
---

```python exec
import reflex as rx
from reflex_docs.pages.docs import ui_library_pages
```

# rx.ui

`rx.ui` is a set of components that take the same props as the Radix-backed
`rx` components. Their styles are compiled to static CSS by
[StyleX](https://stylexjs.com) in your app's own build. A component with
behaviour, such as a menu, a dialog or a select, renders the parts of
[UI SDK](https://ui-sdk.dev), pinned to one version; the others render plain
HTML elements with no JavaScript of their own.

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
# `rx.ui` is experimental.
Its components, props and styles may change before it is stable, and the app
warns once when it uses `rx.ui`. The package is optional, and the `rx`
components are unchanged and remain supported.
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
- **Each component** adds only its own compiled classes. A component with
  behaviour adds the parts of UI SDK it renders to the pages that use it, and
  a page without one does not load UI SDK.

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

## Icons

`rx.icon` (Lucide) is the icon set of `rx.ui`. It is meant to be used with
`rx.ui` components, inside them or beside them:

```python demo
rx.ui.flex(
    rx.ui.button(rx.icon("plus", size=16), "Add", variant="soft"),
    rx.ui.icon_button(rx.icon("trash-2"), aria_label="Delete", color_scheme="red"),
    rx.ui.badge(rx.icon("check", size=12), "Paid", color_scheme="green"),
    spacing="3",
    align="center",
)
```

```python test
def test_ui_overview_icons_inside_components(demo):
    add = demo.get_by_role("button", name="Add")
    expect(add).to_have_text("Add")
    expect(add.locator("svg.lucide-plus")).to_have_attribute("width", "16")
    delete = demo.get_by_role("button", name="Delete")
    expect(delete).to_have_text("")
    expect(delete.locator("svg.lucide-trash-2")).to_have_count(1)
    badge = demo.get_by_text("Paid", exact=True)
    expect(badge.locator("svg.lucide-check")).to_have_attribute("width", "12")
```

Moving to `rx.ui` does not mean dropping every `rx` name: `rx.icon`, `rx.cond`,
`rx.foreach`, `rx.el` and `rx.State` stay. Only components `rx.ui` has its own
version of move.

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
            ", ".join(components.names),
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

```python test
def test_ui_overview_lists_ui_library_pages(demo, page, reflex_app_manager):
    import os
    from urllib.parse import urlparse

    from reflex_docs.pages.docs import ui_library_pages

    # The app lists the rx.ui pages it built: the ones its whitelist lets in.
    name = "REFLEX_DOCS_WHITELIST"
    whitelist = os.environ.get(name, reflex_app_manager.settings.extra_env.get(name))
    built = [path for path in (whitelist or "").split(",") if path]
    expected = sorted(
        (title, route, ", ".join(components.names))
        for route, title, components in ui_library_pages.values()
        if not built or any(route.startswith(path) for path in built)
    )
    prefix = urlparse(page.url).path.removesuffix("/rx-ui/overview/")
    expect(demo.locator("ul")).to_be_attached()
    items = demo.get_by_role("listitem")
    expect(items).to_have_count(len(expected))
    for index, (title, route, names) in enumerate(expected):
        expect(items.nth(index)).to_have_text(f"{title}: {names}")
        expect(items.nth(index).get_by_role("link")).to_have_attribute(
            "href", prefix + route
        )
```

## Learn More

- [Styling](/rx-ui/styling/): how styles compile, what `style` accepts, and
  what each kind of dynamic value costs.
- [Theming and Tokens](/rx-ui/theming/): the theme of the app, nested themes
  and the design tokens.
- [Agents](/rx-ui/agents/): let an agent in the browser read and drive the
  components through UI SDK's agent bridge.
- [Primitives](/rx-ui/primitives/): build new components in Python from UI
  SDK's primitives, the pieces its own components are made of.
- [Built for Agents](/rx-ui/agent-docs/): the docs and the skill that rx.ui ships
  for coding agents, and the command that installs the skill.
