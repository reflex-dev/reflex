import os

import reflex as rx

import reflex_enterprise as rxe

import reflex as _rx  # venv guard
assert f"/envs/{os.environ.get('QA_EXPECT_VENV', 'new-ent')}/" in _rx.__file__, _rx.__file__

config = rxe.Config(
    app_name="parity",
    plugins=[rxe.MCPPlugin(pending_updates="queue"), rxe.EventHandlerAPIPlugin()],
    disable_plugins=[rx.plugins.SitemapPlugin],
)
