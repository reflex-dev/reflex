import os

import reflex as rx

plugins = []
if os.environ.get("QA_SCREENSHOT"):
    plugins.append(rx.plugins._ScreenshotPlugin())

config = rx.Config(
    app_name="fixapp",
    disable_plugins=["reflex.plugins.sitemap.SitemapPlugin"],
    plugins=plugins,
)
