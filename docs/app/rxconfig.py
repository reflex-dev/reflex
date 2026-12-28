import reflex as rx
import reflex_xy
from reflex_site_shared.plugins import (
    PaintFirstPlugin,
    RadixBreakpointsPlugin,
    SharedSiteStylesPlugin,
)

from agent_files import AgentFilesPlugin

config = rx.Config(
    app_name="reflex_docs",
    frontend_path="/docs",
    show_built_with_reflex=False,
    frontend_lazy_bundled_libraries=True,
    frontend_packages=[
        "tailwindcss-animated@2.1.0",
        "tailwindcss-scroll-mask@0.0.5",
        "@fontsource-variable/geist-mono@5.3.1",
        "@fontsource-variable/inter@5.3.2",
        "@fontsource-variable/instrument-sans@5.3.1",
        "@fontsource-variable/jetbrains-mono@5.3.1",
    ],
    telemetry_enabled=False,
    plugins=[
        reflex_xy.XYPlugin(),
        rx.plugins.TailwindV4Plugin(),
        RadixBreakpointsPlugin(),
        # The docs have a header of their own and only borrow links from this one.
        SharedSiteStylesPlugin(
            unused_modules=("reflex_site_shared.views.marketing_navbar",)
        ),
        rx.plugins.SitemapPlugin(trailing_slash="always"),
        AgentFilesPlugin(),
        PaintFirstPlugin(),
    ],
)
