import reflex as rx

config = rx.Config(
    app_name="denv",
    plugins=[rx.plugins.SitemapPlugin()],
    disable_plugins=["reflex.plugins.sitemap.SitemapPlugin"],
)
