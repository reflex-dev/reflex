import os

import reflex as rx

config = rx.Config(app_name="corsapp", cors_allowed_origins=os.environ["QA_CORS"].split(","))
