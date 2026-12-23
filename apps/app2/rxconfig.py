import reflex as rx

config = rx.Config(
    app_name="app2",
    plugins=[
        rx.plugins.SitemapPlugin(),
        rx.plugins.RadixThemesPlugin(theme=rx.theme(accent_color="teal", radius="none")),
        rx.plugins.UIPlugin(),
    ],
    telemetry_enabled=False,
    show_built_with_reflex=False,
)
