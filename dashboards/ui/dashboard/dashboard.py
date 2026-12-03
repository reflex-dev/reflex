"""Northwind Ops: an operations dashboard built with rx.ui components."""

import reflex as rx
from dashboard.pages.customers import customers
from dashboard.pages.orders import orders
from dashboard.pages.overview import overview
from dashboard.pages.settings import settings

app = rx.App()
app.add_page(overview, route="/", title="Overview · Northwind Ops")
app.add_page(orders, route="/orders", title="Orders · Northwind Ops")
app.add_page(customers, route="/customers", title="Customers · Northwind Ops")
app.add_page(settings, route="/settings", title="Settings · Northwind Ops")
