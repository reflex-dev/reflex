import reflex as rx

config = rx.Config(
    app_name="app4",
    plugins=[rx.plugins.SitemapPlugin(), rx.plugins.UIPlugin()],
    telemetry_enabled=False,
    show_built_with_reflex=False,
)
