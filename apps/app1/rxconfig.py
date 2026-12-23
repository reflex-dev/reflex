import reflex as rx

config = rx.Config(
    app_name="app1",
    plugins=[
        rx.plugins.SitemapPlugin(),
        rx.plugins.UIPlugin(theme=rx.ui.Theme(accent_color="violet", radius="large")),
    ],
    telemetry_enabled=False,
)
