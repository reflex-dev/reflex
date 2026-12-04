"""Reflex configuration of the whiteboard proof app."""

import reflex as rx

config = rx.Config(
    app_name="whiteboard_app",
    plugins=[rx.plugins.UIPlugin(theme=rx.ui.Theme(accent_color="indigo"))],
)
