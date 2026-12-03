"""Northwind Ops: an operations dashboard built with rx.ui."""

import reflex as rx
from dashboard.pages import customers, orders, overview, settings  # noqa: F401

app = rx.App()
