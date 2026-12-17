import reflex as rx
from reflex_feedback import FeedbackPlugin

config = rx.Config(
    app_name="fbapp",
    plugins=[
        rx.plugins.SitemapPlugin(),
        FeedbackPlugin(on_feedback_received="fbapp.fbapp.FeedbackState.receive"),
    ],
)
