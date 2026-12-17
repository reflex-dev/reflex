import reflex as rx
import reflex_enterprise as rxe
from reflex_enterprise.plugins.auth import AuthPlugin

config = rxe.Config(app_name="routes", plugins=[AuthPlugin()], disable_plugins=[rx.plugins.SitemapPlugin])
