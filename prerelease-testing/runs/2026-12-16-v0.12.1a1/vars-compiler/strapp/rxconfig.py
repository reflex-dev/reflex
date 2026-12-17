import reflex as rx
from reflex.plugins.sitemap import SitemapPlugin
config = rx.Config(app_name="strapp", disable_plugins=[SitemapPlugin])
