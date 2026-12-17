import os

import reflex as rx
from reflex_otel import OtelPlugin

assert "/envs/" in rx.__file__, rx.__file__

plugins = [rx.plugins.SitemapPlugin()]
if os.environ.get("QA_NO_BROWSER_OTEL") != "1":
    plugins.append(OtelPlugin(endpoint="http://localhost:8558/v1/traces"))

_db = "postgresql+psycopg://qa:qa@127.0.0.1:8557/" + os.environ.get("QA_PG_DB", "qa")
config = rx.Config(
    app_name="otelwf",
    db_url=_db,
    async_db_url=_db,
    plugins=plugins,
)
