"""Configuration of the DJ showcase."""

import reflex as rx

config = rx.Config(
    app_name="dj",
    plugins=[
        # The controller has a design of its own: rx.ui gives the behaviour,
        # assets/dj.css the look.
        rx.plugins.UIPlugin(
            theme=rx.ui.Theme(look="none", appearance="dark", has_background=False)
        ),
    ],
    disable_plugins=[rx.plugins.SitemapPlugin],
    telemetry_enabled=False,
    show_built_with_reflex=False,
)
