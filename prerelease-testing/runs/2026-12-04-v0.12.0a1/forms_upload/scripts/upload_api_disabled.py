"""Run from an upapp copy dir with UPMODE set: what rx.get_upload_url / get_upload_dir / upload do."""
import sys

import reflex as rx

assert "/envs/new/" in rx.__file__, rx.__file__
from reflex_base.config import get_config

print("disable_plugins =", get_config().disable_plugins)
for name, fn in [("get_upload_url", lambda: rx.get_upload_url("x.txt")), ("get_upload_dir", rx.get_upload_dir), ("upload", lambda: rx.upload(id="z"))]:
    try:
        r = fn()
        print(name, "OK", type(r).__name__)
    except Exception as e:
        print(name, "RAISED", type(e).__name__, str(e))
