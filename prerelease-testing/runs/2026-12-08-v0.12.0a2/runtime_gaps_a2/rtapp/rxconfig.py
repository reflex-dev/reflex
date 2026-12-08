import os

import reflex as rx

extra = {}
# QA_BCT / QA_GRACE: only honoured by reflex >= 0.12 (keys unknown to 0.11.0).
if os.environ.get("QA_BCT"):
    extra["browser_call_timeout"] = float(os.environ["QA_BCT"])
if os.environ.get("QA_GRACE"):
    extra["browser_call_grace_period"] = float(os.environ["QA_GRACE"])

config = rx.Config(
    app_name="rtapp",
    disable_plugins=[rx.plugins.SitemapPlugin],
    **extra,
)

# Venv guard: QA_EXPECT_VENV=new|prev|ctrl-0.12.0a1 must match the interpreter's reflex.
if os.environ.get("QA_EXPECT_VENV"):
    assert f"/a2/envs/{os.environ['QA_EXPECT_VENV']}/" in rx.__file__, rx.__file__
