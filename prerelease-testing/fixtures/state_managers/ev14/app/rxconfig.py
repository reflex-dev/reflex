import os

import reflex as rx

_ev = os.environ.get("EXPECT_VENV")
if _ev:  # QA venv guard (run_ev14.sh sets it)
    assert f"/envs/{_ev}/" in rx.__file__, rx.__file__
config = rx.Config(app_name="ev14", disable_plugins=["reflex.plugins.sitemap.SitemapPlugin"])
