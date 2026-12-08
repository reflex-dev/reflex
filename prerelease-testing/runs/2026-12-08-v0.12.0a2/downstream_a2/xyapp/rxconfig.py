import reflex as rx
import reflex_xy as rxy

config = rx.Config(app_name="xyapp", plugins=[rxy.XYPlugin()], disable_plugins=[rx.plugins.SitemapPlugin])
