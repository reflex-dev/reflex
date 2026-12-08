"""Guide probe: REFLEX_* vars loaded by the app module with load_dotenv()."""

import os

from dotenv import load_dotenv

load_dotenv()

import json
import pathlib

import reflex as rx
import sqlalchemy
from reflex_base.config import get_config


class S(rx.State):
    info: str = ""

    @rx.event
    def probe(self):
        from reflex.utils import prerequisites

        cfg = get_config()
        app = prerequisites.get_and_validate_app().app
        try:
            with rx.session() as s:
                s.exec(sqlalchemy.text("select 1"))
            db = "ok"
        except Exception as e:
            db = f"{type(e).__name__}: {e}"
        self.info = json.dumps(
            {
                "pid": os.getpid(),
                "env_REFLEX_DB_URL": os.environ.get("REFLEX_DB_URL"),
                "env_REFLEX_REDIS_URL": os.environ.get("REFLEX_REDIS_URL"),
                "cfg_db_url": cfg.db_url,
                "cfg_redis_url": cfg.redis_url,
                "db_session": db,
                "state_manager": type(app.state_manager).__name__,
                "db_files": sorted(p.name for p in pathlib.Path.cwd().glob("*.db")),
            }
        )


def index():
    return rx.vstack(
        rx.button("probe", id="probe", on_click=S.probe),
        rx.text(S.info, id="info"),
    )


app = rx.App()
app.add_page(index, on_load=S.probe)
print(
    "APPMOD",
    json.dumps(
        {
            "pid": os.getpid(),
            "env_REFLEX_DB_URL": os.environ.get("REFLEX_DB_URL"),
            "cfg_db_url": get_config().db_url,
            "cfg_redis_url": get_config().redis_url,
        }
    ),
    flush=True,
)
