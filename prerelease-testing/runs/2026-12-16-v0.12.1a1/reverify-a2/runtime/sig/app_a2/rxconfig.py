import os
assert f"/envs/{__import__("os").environ.get("EXPECT_VENV", "a2")}/" in __import__("reflex").__file__, __import__("reflex").__file__

import reflex as rx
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
