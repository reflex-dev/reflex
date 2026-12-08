import os

import reflex as rx

_mode = os.environ.get("UPMODE", "implicit")
_kw = {}
if _mode == "explicit":
    _kw["plugins"] = [rx.plugins.UploadPlugin()]
elif _mode == "disabled":
    _kw["disable_plugins"] = [rx.plugins.UploadPlugin]
elif _mode == "disabled_str":
    _kw["disable_plugins"] = ["reflex.plugins.UploadPlugin"]
elif _mode == "both":
    _kw["plugins"] = [rx.plugins.UploadPlugin()]
    _kw["disable_plugins"] = [rx.plugins.UploadPlugin]

config = rx.Config(app_name="upapp", **_kw)
