"""Reflex configuration of the feedback example."""

import reflex as rx

config = rx.Config(
    app_name="feedback",
    plugins=[
        rx.plugins.RadixThemesPlugin(theme=rx.theme(accent_color="orange")),
        # A path rather than the event handler: the app module is imported after the config.
        rx.plugins.FeedbackPlugin(
            on_feedback_received="feedback.feedback.ReviewState.receive_feedback"
        ),
    ],
    disable_plugins=[rx.plugins.SitemapPlugin],
)
