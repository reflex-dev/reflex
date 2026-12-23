import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent / "vendor" / "site-packages"))

import reflex as rx

config = rx.Config(
    app_name="app3",
    plugins=[rx.plugins.SitemapPlugin()],
    telemetry_enabled=False,
    show_built_with_reflex=False,
)
