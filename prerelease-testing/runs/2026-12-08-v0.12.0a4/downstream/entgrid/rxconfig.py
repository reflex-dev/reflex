import os

import reflex as rx

import reflex_enterprise as rxe

# ENTGRID_SINGLE=1 mirrors the shipped ag_grid demo (use_single_port=True).
config = rxe.Config(
    app_name="entgrid",
    db_url="sqlite:///entgrid.db",
    async_db_url="sqlite+aiosqlite:///entgrid.db",
    use_single_port=os.environ.get("ENTGRID_SINGLE") == "1",
    plugins=[rxe.EventHandlerAPIPlugin()],
    disable_plugins=[rx.plugins.SitemapPlugin],
)
