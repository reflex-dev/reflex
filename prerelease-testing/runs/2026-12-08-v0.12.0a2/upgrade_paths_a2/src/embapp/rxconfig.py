import os

import reflex as rx

# upgrade_paths_a2 EmbedPlugin probe: QA_CORS = "*" | "<origin>[,<origin>]" | unset (default), QA_EMBED_ORIGIN = embed_origin.
_extra = {}
if os.environ.get("QA_CORS"):
    _extra["cors_allowed_origins"] = os.environ["QA_CORS"].split(",")

config = rx.Config(
    app_name="sessapp",
    disable_plugins=["reflex.plugins.sitemap.SitemapPlugin"],
    plugins=[
        rx.plugins.EmbedPlugin(mount_target="#reflex-root", embed_origin=os.environ.get("QA_EMBED_ORIGIN") or None),
    ],
    **_extra,
)
print("QA-CONFIG cors", _extra.get("cors_allowed_origins", "<default>"), "embed_origin", os.environ.get("QA_EMBED_ORIGIN"), flush=True)
