"""Reflex config of the Northwind Ops dashboard."""

import reflex as rx

config = rx.Config(
    app_name="dashboard",
    plugins=[
        rx.plugins.UIPlugin(
            theme=rx.ui.Theme(
                accent_color="indigo", gray_color="slate", radius="medium"
            ),
        ),
    ],
    disable_plugins=[rx.plugins.SitemapPlugin],
    telemetry_enabled=False,
)
