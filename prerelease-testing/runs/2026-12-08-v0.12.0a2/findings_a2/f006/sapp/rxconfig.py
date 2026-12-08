import os

import reflex as rx

extra = {}
# QA_BCT / QA_GRACE: only honoured by reflex >= 0.12 (keys unknown to 0.11.0).
if os.environ.get("QA_BCT"):
    extra["browser_call_timeout"] = float(os.environ["QA_BCT"])
if os.environ.get("QA_GRACE"):
    extra["browser_call_grace_period"] = float(os.environ["QA_GRACE"])

config = rx.Config(
    app_name="sapp",
    disable_plugins=[rx.plugins.SitemapPlugin],
    **extra,
)
