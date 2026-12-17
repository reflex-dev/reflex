"""#7882 probe: user pages next to rxe AuthPlugin routes. ROUTES_CASE picks the extra page route."""
import os

import reflex as rx
import reflex_enterprise as rxe


class S(rx.State):
    x: int = 0


def page():
    return rx.text("user page ", S.x)


app = rxe.App()
app.add_page(page, route="/", auth=False) if "auth" in rxe.App.add_page.__code__.co_varnames else app.add_page(page, route="/")
case = os.environ.get("ROUTES_CASE", "")
if case:
    app.add_page(page, route=case)
