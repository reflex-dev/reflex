import reflex as rx

config = rx.Config(app_name="dbdev", db_url="sqlite:///reflex.db", disable_plugins=["reflex_base.plugins.sitemap.SitemapPlugin"])
