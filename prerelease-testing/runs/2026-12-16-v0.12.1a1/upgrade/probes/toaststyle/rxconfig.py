import os

import reflex as rx

_ev = os.environ.get("QA_EXPECT_VENV")
if _ev:  # QA venv guard
    assert f"/envs/{_ev}/" in rx.__file__, rx.__file__

config = rx.Config(app_name="toaststyle", plugins=[rx.plugins.RadixThemesPlugin(theme=rx.theme(accent_color="grass", radius="full"))])
