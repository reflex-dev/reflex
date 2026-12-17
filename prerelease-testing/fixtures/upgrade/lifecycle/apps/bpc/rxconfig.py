import os

import reflex as rx

_ev = os.environ.get("EXPECT_VENV")
if _ev:  # QA venv guard (sig_matrix.sh sets it)
    assert f"/envs/{_ev}/" in rx.__file__, rx.__file__
from bpc_plugins import HeadPluginA, HeadPluginB

plugins = [HeadPluginA(), HeadPluginB(), rx.plugins.SitemapPlugin()]
if os.environ.get("BPC_STATEFUL_PLUGIN"):
    from bpc_plugins import StatefulHeadPlugin

    plugins.append(StatefulHeadPlugin())

if os.environ.get("BPC_TW"):
    plugins.append(rx.plugins.TailwindV4Plugin())

kwargs = {}
if os.environ.get("BPC_MINIFIER"):
    kwargs["frontend_css_minifier"] = os.environ["BPC_MINIFIER"]

config = rx.Config(app_name="bpc", plugins=plugins, **kwargs)
