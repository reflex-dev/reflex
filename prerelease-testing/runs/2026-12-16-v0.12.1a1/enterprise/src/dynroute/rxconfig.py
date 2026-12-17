import os

import reflex as rx
import reflex_enterprise as rxe
from reflex_enterprise.plugins.auth import AuthPlugin

plugins = [AuthPlugin()] if os.environ.get("DYN_AUTH", "1") == "1" else []
config = rxe.Config(app_name="dynroute", plugins=plugins, disable_plugins=[rx.plugins.SitemapPlugin])
