import os

import reflex as rx

_extra = {}
if os.environ.get("QA_BACKEND_PATH"):
    _extra["backend_path"] = os.environ["QA_BACKEND_PATH"]
if os.environ.get("QA_HOPS"):
    _extra["trusted_proxy_hops"] = int(os.environ["QA_HOPS"])
if os.environ.get("QA_DEPLOY_URL"):
    _extra["deploy_url"] = os.environ["QA_DEPLOY_URL"]
if os.environ.get("QA_CORS"):
    _extra["cors_allowed_origins"] = os.environ["QA_CORS"].split(",")
if os.environ.get("QA_API_URL"):
    _extra["api_url"] = os.environ["QA_API_URL"]

config = rx.Config(
    app_name="suapp",
    disable_plugins=["reflex.plugins.sitemap.SitemapPlugin"],
    **_extra,
)
