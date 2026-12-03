"""Reflex configuration of the Northwind Ops dashboard."""

import reflex as rx

config = rx.Config(
    app_name="dashboard",
    plugins=[rx.plugins.SitemapPlugin()],
)
