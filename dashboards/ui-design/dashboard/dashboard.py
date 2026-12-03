"""Northwind Ops: an operations dashboard built with rx.ui."""

import reflex as rx

from .pages.customers import customers
from .pages.orders import orders
from .pages.overview import overview
from .pages.settings import settings
from .theme import FONTS

app = rx.App(stylesheets=[FONTS])
app.add_page(overview, route="/", title="Overview · Northwind Ops")
app.add_page(orders, route="/orders", title="Orders · Northwind Ops")
app.add_page(customers, route="/customers", title="Customers · Northwind Ops")
app.add_page(settings, route="/settings", title="Settings · Northwind Ops")
