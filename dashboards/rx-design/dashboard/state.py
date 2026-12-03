"""State of Northwind Ops."""

import math

import reflex as rx

from .data import (
    CHANNEL_REVENUE,
    TODAY,
    Customer,
    Order,
    seed_customers,
    seed_kpi_trends,
    seed_orders,
    seed_revenue,
)

PAGE_SIZE = 10
RANGES = {"7d": 7, "30d": 30, "90d": 90}
SORT_KEYS = ("id", "customer", "date", "channel", "status", "total")


class OverviewState(rx.State):
    """The overview page."""

    range: str = "30d"
    revenue: list[dict[str, str | int]] = seed_revenue()
    trends: dict[str, list[dict[str, float]]] = seed_kpi_trends()
    channels: list[dict[str, str | int]] = CHANNEL_REVENUE

    @rx.var
    def revenue_points(self) -> list[dict[str, str | int]]:
        """The revenue points of the selected range.

        Returns:
            The last 7, 30 or 90 days.
        """
        return self.revenue[-RANGES[self.range] :]

    @rx.var
    def range_total(self) -> str:
        """The revenue of the selected range.

        Returns:
            The sum, formatted as dollars.
        """
        return f"${sum(int(p['revenue']) for p in self.revenue_points):,}"

    @rx.event
    def set_range(self, value: str | list[str]):
        """Select the chart's range.

        Args:
            value: 7d, 30d or 90d.
        """
        if isinstance(value, str) and value in RANGES:
            self.range = value


class OrdersState(rx.State):
    """The orders table, its dialogs and actions."""

    orders: list[Order] = seed_orders()
    search: str = ""
    status_filter: str = "all"
    sort_key: str = "date"
    sort_desc: bool = True
    page: int = 1

    new_open: bool = False
    errors: rx.Field[dict[str, str]] = rx.field({})
    view_open: bool = False
    viewing: Order = Order("", "", "", "", "", 0.0)
    delete_open: bool = False
    pending_delete: str = ""

    @rx.var
    def filtered(self) -> list[Order]:
        """The orders that match the search and the status filter, sorted.

        Returns:
            The matching orders.
        """
        query = self.search.strip().lower()
        rows = [
            o
            for o in self.orders
            if (self.status_filter == "all" or o.status == self.status_filter)
            and (
                not query
                or query in o.id.lower()
                or query in o.customer.lower()
                or query in o.channel.lower()
            )
        ]
        rows.sort(key=lambda o: getattr(o, self.sort_key), reverse=self.sort_desc)
        return rows

    @rx.var
    def total_pages(self) -> int:
        """The number of pages.

        Returns:
            At least one.
        """
        return max(1, math.ceil(len(self.filtered) / PAGE_SIZE))

    @rx.var
    def page_rows(self) -> list[Order]:
        """The rows of the current page.

        Returns:
            Up to ten orders.
        """
        start = (self.page - 1) * PAGE_SIZE
        return self.filtered[start : start + PAGE_SIZE]

    @rx.var
    def page_numbers(self) -> list[int]:
        """The page numbers, for the pagination buttons.

        Returns:
            1 to the number of pages.
        """
        return list(range(1, self.total_pages + 1))

    @rx.var
    def range_label(self) -> str:
        """Which rows the page shows.

        Returns:
            For example "11–20 of 50".
        """
        count = len(self.filtered)
        if not count:
            return "0 results"
        start = (self.page - 1) * PAGE_SIZE + 1
        return f"{start}–{min(start + PAGE_SIZE - 1, count)} of {count}"

    @rx.var
    def recent(self) -> list[Order]:
        """The five latest orders.

        Returns:
            The orders with the latest dates.
        """
        return sorted(self.orders, key=lambda o: (o.date, o.id), reverse=True)[:5]

    @rx.event
    def set_search(self, value: str):
        """Filter by text.

        Args:
            value: The search text.
        """
        self.search = value
        self.page = 1

    @rx.event
    def search_from_topbar(self, form: dict[str, str]):
        """Search the orders from the top bar, and show them.

        Args:
            form: The top bar's form data.

        Returns:
            A redirect to the orders page.
        """
        self.search = form.get("q", "")
        self.status_filter = "all"
        self.page = 1
        return rx.redirect("/orders")

    @rx.event
    def set_status_filter(self, value: str):
        """Filter by status.

        Args:
            value: A status, or "all".
        """
        self.status_filter = value
        self.page = 1

    @rx.event
    def sort_by(self, key: str):
        """Sort by a column; sorting by the same column again flips the order.

        Args:
            key: The column.
        """
        if key not in SORT_KEYS:
            return
        if self.sort_key == key:
            self.sort_desc = not self.sort_desc
        else:
            self.sort_key = key
            self.sort_desc = key in ("date", "total")
        self.page = 1

    @rx.event
    def go_to(self, page: int):
        """Show a page.

        Args:
            page: The page number, clamped to the available pages.
        """
        self.page = min(max(1, page), self.total_pages)

    @rx.event
    def set_new_open(self, value: bool):
        """Open or close the new order dialog.

        Args:
            value: Whether it is open.
        """
        self.new_open = value
        self.errors = {}

    @rx.event
    def create_order(self, form: dict):
        """Validate the new order form and add the order.

        Args:
            form: The form data.

        Returns:
            A toast when the order was added.
        """
        customer = str(form.get("customer", "")).strip()
        channel = str(form.get("channel", "")).strip()
        amount_text = str(form.get("amount", "")).strip()
        errors = {}
        if not customer:
            errors["customer"] = "Enter the customer's name."
        if channel not in ("Online", "Retail", "Wholesale", "Marketplace"):
            errors["channel"] = "Choose a channel."
        try:
            amount = round(float(amount_text), 2)
            if amount <= 0:
                errors["amount"] = "The amount must be more than zero."
        except ValueError:
            amount = 0.0
            errors["amount"] = "Enter an amount, for example 249.00."
        self.errors = errors
        if errors:
            return None
        next_id = max(int(o.id.split("-")[1]) for o in self.orders) + 1
        order = Order(
            id=f"NW-{next_id}",
            customer=customer,
            date=TODAY.isoformat(),
            channel=channel,
            status="Paid" if form.get("paid") else "Pending",
            total=amount,
        )
        self.orders.insert(0, order)
        self.new_open = False
        self.search = ""
        self.status_filter = "all"
        self.sort_key, self.sort_desc, self.page = "date", True, 1
        return rx.toast.success(
            f"Order {order.id} created",
            description=f"{customer} · ${amount:,.2f} · {channel}",
        )

    def _find(self, order_id: str) -> Order | None:
        return next((o for o in self.orders if o.id == order_id), None)

    @rx.event
    def view(self, order_id: str):
        """Show an order's details.

        Args:
            order_id: The order.
        """
        if (order := self._find(order_id)) is not None:
            self.viewing = order
            self.view_open = True

    @rx.event
    def set_view_open(self, value: bool):
        """Open or close the order details.

        Args:
            value: Whether they are open.
        """
        self.view_open = value

    @rx.event
    def refund(self, order_id: str):
        """Refund an order.

        Args:
            order_id: The order.

        Returns:
            A toast saying what happened.
        """
        order = self._find(order_id)
        if order is None:
            return None
        if order.status != "Paid":
            return rx.toast.warning(f"Only paid orders can be refunded ({order.id}).")
        order.status = "Refunded"
        self.orders = self.orders
        return rx.toast.success(f"Order {order.id} refunded")

    @rx.event
    def ask_delete(self, order_id: str):
        """Ask to confirm deleting an order.

        Args:
            order_id: The order.
        """
        self.pending_delete = order_id
        self.delete_open = True

    @rx.event
    def set_delete_open(self, value: bool):
        """Open or close the delete confirmation.

        Args:
            value: Whether it is open.
        """
        self.delete_open = value

    @rx.event
    def confirm_delete(self):
        """Delete the order waiting for confirmation.

        Returns:
            A toast saying what happened.
        """
        self.orders = [o for o in self.orders if o.id != self.pending_delete]
        self.delete_open = False
        self.page = min(self.page, self.total_pages)
        return rx.toast.success(f"Order {self.pending_delete} deleted")


class CustomersState(rx.State):
    """The customers page."""

    customers: list[Customer] = seed_customers()
    search: str = ""
    tier: str = "All"

    @rx.var
    def visible(self) -> list[Customer]:
        """The customers that match the search and the tier.

        Returns:
            The matching customers.
        """
        query = self.search.strip().lower()
        return [
            c
            for c in self.customers
            if (self.tier == "All" or c.tier == self.tier)
            and (
                not query
                or query in c.name.lower()
                or query in c.email
                or query in c.company.lower()
            )
        ]

    @rx.event
    def set_search(self, value: str):
        """Filter by text.

        Args:
            value: The search text.
        """
        self.search = value

    @rx.event
    def set_tier(self, value: str | list[str]):
        """Filter by tier.

        Args:
            value: A tier, or "All".
        """
        if isinstance(value, str):
            self.tier = value


SETTINGS_DEFAULTS: dict[str, str | bool | int | list[str]] = {
    "name": "Mara Ellison",
    "email": "mara@northwind.example",
    "title": "Operations lead",
    "bio": "Runs fulfilment and the weekly ops review for the Northwind stores.",
    "order_alerts": True,
    "weekly_digest": True,
    "stock_alerts": False,
    "notify_channels": ["Email", "In-app"],
    "density": "compact",
    "currency": "USD",
    "low_stock": 25,
}


class SettingsState(rx.State):
    """The settings form: a draft, and the saved values."""

    name: str = str(SETTINGS_DEFAULTS["name"])
    email: str = str(SETTINGS_DEFAULTS["email"])
    title: str = str(SETTINGS_DEFAULTS["title"])
    bio: str = str(SETTINGS_DEFAULTS["bio"])
    order_alerts: bool = True
    weekly_digest: bool = True
    stock_alerts: bool = False
    notify_channels: rx.Field[list[str]] = rx.field(["Email", "In-app"])
    density: str = "compact"
    currency: str = "USD"
    low_stock: int = 25
    saved: dict[str, str | bool | int | list[str]] = dict(SETTINGS_DEFAULTS)
    saved_at: str = ""
    email_error: str = ""

    def _values(self) -> dict[str, str | bool | int | list[str]]:
        # Explicit reads: computed vars only track the attributes they name.
        return {
            "name": self.name,
            "email": self.email,
            "title": self.title,
            "bio": self.bio,
            "order_alerts": self.order_alerts,
            "weekly_digest": self.weekly_digest,
            "stock_alerts": self.stock_alerts,
            "notify_channels": self.notify_channels,
            "density": self.density,
            "currency": self.currency,
            "low_stock": self.low_stock,
        }

    @rx.var
    def dirty(self) -> bool:
        """Whether the draft differs from the saved values.

        Returns:
            True when there are unsaved changes.
        """
        return self._values() != self.saved

    @rx.event
    def set_field(self, field: str, value: str):
        """Set one text field of the draft.

        Args:
            field: The field's name.
            value: Its new value.
        """
        if field in ("name", "email", "title", "bio", "density", "currency"):
            setattr(self, field, value)
        if field == "email":
            self.email_error = ""

    @rx.event
    def set_flag(self, field: str, value: bool):
        """Set one switch of the draft.

        Args:
            field: The switch's name.
            value: Whether it is on.
        """
        if field in ("order_alerts", "weekly_digest", "stock_alerts"):
            setattr(self, field, value)

    @rx.event
    def set_low_stock(self, value: list[int | float]):
        """Set the low-stock threshold from the slider.

        Args:
            value: The slider's values.
        """
        self.low_stock = int(value[0])

    @rx.event
    def toggle_channel(self, channel: str, checked: bool):
        """Add or remove a notification channel.

        Args:
            channel: The channel.
            checked: Whether it is selected.
        """
        rest = [c for c in self.notify_channels if c != channel]
        self.notify_channels = [*rest, channel] if checked else rest

    @rx.event
    def save(self):
        """Save the draft.

        Returns:
            A toast confirming the save.
        """
        if "@" not in self.email or "." not in self.email.split("@")[-1]:
            self.email_error = "Enter a valid email address."
            return rx.toast.error("Settings not saved: check the highlighted field.")
        self.saved = self._values()
        self.saved_at = "Saved just now"
        return rx.toast.success("Settings saved")

    @rx.event
    def cancel(self):
        """Discard the draft's changes."""
        for key, value in self.saved.items():
            setattr(self, key, list(value) if isinstance(value, list) else value)
        self.email_error = ""
