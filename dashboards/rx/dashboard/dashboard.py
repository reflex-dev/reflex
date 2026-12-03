"""Northwind Ops: an operations dashboard."""

import reflex as rx

from dashboard.pages.customers import customers
from dashboard.pages.orders import orders
from dashboard.pages.overview import overview
from dashboard.pages.settings import settings
from dashboard.state import OverviewState

app = rx.App(
    theme=rx.theme(
        accent_color="indigo",
        gray_color="slate",
        radius="medium",
        scaling="100%",
        has_background=True,
    ),
    stylesheets=[],
)
app.add_page(
    overview,
    route="/",
    title="Overview · Northwind Ops",
    on_load=OverviewState.apply_default_range,
)
app.add_page(orders, route="/orders", title="Orders · Northwind Ops")
app.add_page(customers, route="/customers", title="Customers · Northwind Ops")
app.add_page(settings, route="/settings", title="Settings · Northwind Ops")
