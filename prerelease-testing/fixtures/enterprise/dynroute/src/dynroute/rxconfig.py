import os

import reflex as rx
import reflex_enterprise as rxe
from reflex_enterprise.plugins.auth import AuthPlugin

_qa_ev = os.environ.get("QA_EXPECT_VENV")
if _qa_ev:  # QA venv guard
    assert f"/envs/{_qa_ev}/" in rx.__file__, rx.__file__

plugins = [AuthPlugin()] if os.environ.get("DYN_AUTH", "1") == "1" else []
config = rxe.Config(app_name="dynroute", plugins=plugins, disable_plugins=[rx.plugins.SitemapPlugin])
