import os

import reflex as rx

_lvl = os.environ.get("QA_CFG_LOGLEVEL")
config = rx.Config(
    app_name="cliapp",
    disable_plugins=["reflex.plugins.sitemap.SitemapPlugin"],
    **({"loglevel": rx.constants.LogLevel(_lvl)} if _lvl else {}),
)
