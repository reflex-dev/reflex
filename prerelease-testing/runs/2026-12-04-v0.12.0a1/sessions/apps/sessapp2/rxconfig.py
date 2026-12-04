import os

import reflex as rx

_extra = {}
for _env, _key in (
    ("QA_MAX_AGE", "session_token_max_age"),
    ("QA_TTL", "session_token_ttl"),
    ("QA_REFRESH", "session_token_refresh_interval"),
):
    if os.environ.get(_env):
        _extra[_key] = int(os.environ[_env])

config = rx.Config(
    app_name="sessapp2",
    disable_plugins=["reflex.plugins.sitemap.SitemapPlugin"],
    **_extra,
)
