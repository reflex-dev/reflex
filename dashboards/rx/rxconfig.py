"""Reflex config for the Northwind Ops dashboard."""

import reflex as rx

config = rx.Config(
    app_name="dashboard",
    show_built_with_reflex=False,
    plugins=[
        rx.plugins.SitemapPlugin(),
        rx.plugins.RadixThemesPlugin(),
    ],
)
