import os

import reflex as rx
from reflex_otel import OtelPlugin

assert "/envs/" in rx.__file__, rx.__file__

OTLP_PORT = os.environ.get("QA_OTLP_PORT", "8848")  # tools/otlp_receiver.py, started by quickrun.sh
PG_PORT = os.environ.get("QA_PG_PORT", "8847")  # pg.sh; dummy local credentials qa:qa

plugins = [rx.plugins.SitemapPlugin()]
if os.environ.get("QA_NO_BROWSER_OTEL") != "1":
    plugins.append(OtelPlugin(endpoint=f"http://localhost:{OTLP_PORT}/v1/traces"))

_db = f"postgresql+psycopg://qa:qa@127.0.0.1:{PG_PORT}/" + os.environ.get("QA_PG_DB", "qa")
config = rx.Config(
    app_name="otelwf",
    db_url=_db,
    async_db_url=_db,
    plugins=plugins,
)
