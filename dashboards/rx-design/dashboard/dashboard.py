"""Northwind Ops: an operations dashboard in the Ledger identity."""

import reflex as rx

from .pages.customers import customers
from .pages.orders import orders
from .pages.overview import overview
from .pages.settings import settings

FONTS = (
    "https://fonts.googleapis.com/css2?family=Fraunces:opsz,wght@9..144,300..600"
    "&family=Inter:wght@400;500;600&display=swap"
)

app = rx.App(
    theme=rx.theme(
        accent_color="orange",
        gray_color="sand",
        radius="small",
        scaling="100%",
        panel_background="solid",
        has_background=True,
    ),
    stylesheets=[FONTS, "/ledger.css"],
    toaster=rx.toast.provider(
        position="bottom-right",
        close_button=True,
        rich_colors=False,
        toast_options=rx.toast.options(
            style=rx.Style({
                "background": "var(--color-panel-solid)",
                "color": "var(--gray-12)",
                "border": "1px solid var(--gray-a6)",
                "border_radius": "2px",
                "box_shadow": "none",
                "font_family": "var(--default-font-family)",
            }),
        ),
    ),
)
app.add_page(overview, route="/", title="Overview · Northwind Ops")
app.add_page(orders, route="/orders", title="Orders · Northwind Ops")
app.add_page(customers, route="/customers", title="Customers · Northwind Ops")
app.add_page(settings, route="/settings", title="Settings · Northwind Ops")
