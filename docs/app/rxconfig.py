import reflex as rx
import reflex_xy
from reflex_site_shared.plugins import SharedSiteStylesPlugin

from agent_files import AgentFilesPlugin

config = rx.Config(
    app_name="reflex_docs",
    frontend_path="/docs",
    show_built_with_reflex=False,
    frontend_lazy_bundled_libraries=True,
    frontend_packages=[
        "tailwindcss-animated@2.1.0",
        "tailwindcss-scroll-mask@0.0.5",
        "@fontsource-variable/geist@5.3.0",
        "@fontsource-variable/inter@5.3.0",
        "@fontsource-variable/instrument-sans@5.3.0",
        "@fontsource-variable/jetbrains-mono@5.3.0",
    ],
    telemetry_enabled=False,
    plugins=[
        reflex_xy.XYPlugin(),
        rx.plugins.TailwindV4Plugin(),
        # Compiles the styles of the rx.ui previews. Its theme matches the
        # rx.theme of the app, so the two sets of previews look the same.
        rx.plugins.UIPlugin(
            theme=rx.ui.Theme(accent_color="violet", radius="large"),
        ),
        SharedSiteStylesPlugin(),
        rx.plugins.SitemapPlugin(trailing_slash="always"),
        AgentFilesPlugin(),
    ],
)
