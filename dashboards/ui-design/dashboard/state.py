"""The state of every page."""

import datetime

import reflex as rx

from . import data

PAGE_SIZE = 10
RANGES = {"7d": 7, "30d": 30, "90d": 90}
SORT_KEYS = ["id", "customer", "date", "channel", "status", "total"]


class ShellState(rx.State):
    """The sidebar drawer and the global search."""

    nav_open: bool = False

    @rx.event
    def set_nav_open(self, value: bool):
        """Open or close the navigation drawer.

        Args:
            value: Whether it is open.
        """
        self.nav_open = value

    @rx.event
    async def search(self, form: dict):
        """Search the orders from the top bar.

        Args:
            form: The submitted search form.

        Returns:
            A redirect to the orders page.
        """
        orders = await self.get_state(OrdersState)
        orders.query = form.get("q", "").strip()
        orders.page = 1
        return rx.redirect("/orders")


class OverviewState(rx.State):
    """The revenue range of the overview chart."""

    range: str = "30d"

    @rx.event
    def set_range(self, value: str):
        """Switch the revenue range.

        Args:
            value: "7d", "30d" or "90d".
        """
        self.range = value

    @rx.var
    def revenue(self) -> list[dict]:
        """The revenue points of the selected range.

        Returns:
            The points, oldest first.
        """
        return data.REVENUE[-RANGES[self.range] :]

    @rx.var
    def revenue_total(self) -> str:
        """The revenue of the selected range.

        Returns:
            The formatted total.
        """
        return f"${sum(p['revenue'] for p in self.revenue):,.0f}"


class OrdersState(rx.State):
    """The orders table, its filters and the order dialogs."""

    orders: list[dict] = data.ORDERS
    query: str = ""
    status: str = "All"
    sort_key: str = "date"
    sort_desc: bool = True
    page: int = 1

    form_open: bool = False
    new_customer: str = ""
    new_channel: str = ""
    new_amount: str = ""
    new_paid: bool = True
    errors: dict[str, str] = {}

    selected_id: str = ""
    view_open: bool = False
    confirm_open: bool = False

    @rx.var
    def filtered(self) -> list[dict]:
        """The orders that match the search and the status, sorted.

        Returns:
            The matching orders.
        """
        query = self.query.lower()
        rows = [
            o
            for o in self.orders
            if (self.status == "All" or o["status"] == self.status)
            and (
                not query
                or query in o["id"].lower()
                or query in o["customer"].lower()
                or query in o["channel"].lower()
            )
        ]
        return sorted(rows, key=lambda o: o[self.sort_key], reverse=self.sort_desc)

    @rx.var
    def page_count(self) -> int:
        """How many pages the filtered orders fill.

        Returns:
            The page count, at least 1.
        """
        return max(1, -(-len(self.filtered) // PAGE_SIZE))

    @rx.var
    def page_rows(self) -> list[dict]:
        """The rows of the current page, formatted for display.

        Returns:
            Up to ten rows.
        """
        start = (min(self.page, self.page_count) - 1) * PAGE_SIZE
        return [
            {**o, "total_label": f"${o['total']:,.2f}"}
            for o in self.filtered[start : start + PAGE_SIZE]
        ]

    @rx.var
    def range_label(self) -> str:
        """Which rows the page shows.

        Returns:
            Such as "11–20 of 52".
        """
        total = len(self.filtered)
        if not total:
            return "No orders"
        start = (min(self.page, self.page_count) - 1) * PAGE_SIZE
        return f"{start + 1}–{min(start + PAGE_SIZE, total)} of {total}"

    @rx.var
    def recent(self) -> list[dict]:
        """The five newest orders.

        Returns:
            The orders, formatted for display.
        """
        newest = sorted(self.orders, key=lambda o: (o["date"], o["id"]), reverse=True)
        return [{**o, "total_label": f"${o['total']:,.2f}"} for o in newest[:5]]

    @rx.var
    def selected(self) -> dict:
        """The order the View dialog shows.

        Returns:
            The order, or an empty dict.
        """
        order = next((o for o in self.orders if o["id"] == self.selected_id), None)
        return {**order, "total_label": f"${order['total']:,.2f}"} if order else {}

    @rx.event
    def set_query(self, value: str):
        """Search the orders.

        Args:
            value: The search text.
        """
        self.query = value
        self.page = 1

    @rx.event
    def set_status(self, value: str):
        """Filter the orders by status.

        Args:
            value: A status, or "All".
        """
        self.status = value
        self.page = 1

    @rx.event
    def sort_by(self, key: str):
        """Sort by a column, toggling the direction when it is sorted already.

        Args:
            key: The column.
        """
        if self.sort_key == key:
            self.sort_desc = not self.sort_desc
        else:
            self.sort_key = key
            self.sort_desc = key in ("date", "total")

    @rx.event
    def set_page(self, page: int):
        """Go to a page.

        Args:
            page: The page, from 1.
        """
        self.page = page

    @rx.event
    def set_form_open(self, value: bool):
        """Open or close the New order dialog, clearing it on open.

        Args:
            value: Whether it is open.
        """
        self.form_open = value
        if value:
            self.new_customer = ""
            self.new_channel = ""
            self.new_amount = ""
            self.new_paid = True
            self.errors = {}

    @rx.event
    def set_new_customer(self, value: str):
        """Set the customer of the new order.

        Args:
            value: The name.
        """
        self.new_customer = value

    @rx.event
    def set_new_channel(self, value: str):
        """Set the channel of the new order.

        Args:
            value: The channel.
        """
        self.new_channel = value

    @rx.event
    def set_new_amount(self, value: str):
        """Set the amount of the new order.

        Args:
            value: The amount as typed.
        """
        self.new_amount = value

    @rx.event
    def set_new_paid(self, value: bool):
        """Set whether the new order is paid.

        Args:
            value: Whether it is paid.
        """
        self.new_paid = value

    @rx.event
    def create_order(self):
        """Validate the New order form and add the order.

        Returns:
            A toast on success.
        """
        errors = {}
        amount = 0.0
        if not self.new_customer.strip():
            errors["customer"] = "Enter the customer's name."
        if not self.new_channel:
            errors["channel"] = "Choose a channel."
        try:
            amount = float(self.new_amount)
            if amount <= 0:
                errors["amount"] = "The amount must be more than zero."
        except ValueError:
            errors["amount"] = "Enter an amount, such as 129.90."
        self.errors = errors
        if errors:
            return None
        number = max(int(o["id"].split("-")[1]) for o in self.orders) + 1
        order_id = f"NW-{number}"
        self.orders = [
            {
                "id": order_id,
                "customer": self.new_customer.strip(),
                "date": data.TODAY.isoformat(),
                "channel": self.new_channel,
                "status": "Paid" if self.new_paid else "Pending",
                "total": round(amount, 2),
            },
            *self.orders,
        ]
        self.form_open = False
        self.sort_key, self.sort_desc, self.page = "date", True, 1
        return rx.ui.toast(
            f"Order {order_id} created",
            description=f"{self.new_customer.strip()} · ${amount:,.2f}",
        )

    @rx.event
    def view(self, order_id: str):
        """Show an order.

        Args:
            order_id: The order.
        """
        self.selected_id = order_id
        self.view_open = True

    @rx.event
    def set_view_open(self, value: bool):
        """Open or close the View dialog.

        Args:
            value: Whether it is open.
        """
        self.view_open = value

    @rx.event
    def refund(self, order_id: str):
        """Mark an order as refunded.

        Args:
            order_id: The order.

        Returns:
            A toast.
        """
        self.orders = [
            {**o, "status": "Refunded"} if o["id"] == order_id else o
            for o in self.orders
        ]
        return rx.ui.toast(f"Order {order_id} refunded")

    @rx.event
    def ask_delete(self, order_id: str):
        """Ask to confirm deleting an order.

        Args:
            order_id: The order.
        """
        self.selected_id = order_id
        self.confirm_open = True

    @rx.event
    def set_confirm_open(self, value: bool):
        """Open or close the delete confirmation.

        Args:
            value: Whether it is open.
        """
        self.confirm_open = value

    @rx.event
    def delete(self):
        """Delete the order awaiting confirmation.

        Returns:
            A toast.
        """
        order_id = self.selected_id
        self.orders = [o for o in self.orders if o["id"] != order_id]
        self.confirm_open = False
        self.page = min(self.page, self.page_count)
        return rx.ui.toast(f"Order {order_id} deleted")


class CustomersState(rx.State):
    """The customer grid's search and tier filter."""

    query: str = ""
    tier: str = "All"

    @rx.event
    def set_query(self, value: str):
        """Search the customers.

        Args:
            value: The search text.
        """
        self.query = value

    @rx.event
    def set_tier(self, value: str):
        """Filter the customers by tier.

        Args:
            value: A tier, or "All".
        """
        self.tier = value

    @rx.var
    def customers(self) -> list[dict]:
        """The customers that match.

        Returns:
            The customers, by lifetime value.
        """
        query = self.query.lower()
        return sorted(
            (
                c
                for c in data.CUSTOMERS
                if (self.tier == "All" or c["tier"] == self.tier)
                and (not query or query in c["name"].lower() or query in c["email"])
            ),
            key=lambda c: -c["ltv"],
        )


_SETTINGS_DEFAULTS = {
    "name": "Morgan Reyes",
    "email": "morgan@northwind.example",
    "bio": "Operations lead for the EMEA warehouses.",
    "timezone": "Europe/Lisbon",
    "email_alerts": True,
    "push_alerts": False,
    "digest": ["orders", "refunds"],
    "frequency": "daily",
    "threshold": 25,
    "density": "compact",
    "reduce_motion": False,
}


class SettingsState(rx.State):
    """The settings form, with a saved copy to cancel back to."""

    name: str = _SETTINGS_DEFAULTS["name"]
    email: str = _SETTINGS_DEFAULTS["email"]
    bio: str = _SETTINGS_DEFAULTS["bio"]
    timezone: str = _SETTINGS_DEFAULTS["timezone"]
    email_alerts: bool = True
    push_alerts: bool = False
    digest: list[str] = ["orders", "refunds"]
    frequency: str = "daily"
    threshold: int = 25
    density: str = "compact"
    reduce_motion: bool = False
    saved: dict = _SETTINGS_DEFAULTS
    saved_at: str = ""
    tab: str = "profile"

    @rx.event
    def set_tab(self, value: str):
        """Switch the settings tab.

        Args:
            value: The tab.
        """
        self.tab = value

    @rx.event
    def set_field(self, field: str, value: str | bool | list[str]):
        """Set one field of the form.

        Args:
            field: The field.
            value: Its new value.
        """
        setattr(self, field, value)

    @rx.event
    def set_threshold(self, value: list[float]):
        """Set the low-stock threshold from the slider.

        Args:
            value: The slider's values.
        """
        self.threshold = int(value[0])

    @rx.event
    def save(self):
        """Store the form's values.

        Returns:
            A toast confirming the save.
        """
        self.saved = {key: getattr(self, key) for key in _SETTINGS_DEFAULTS}
        self.saved_at = datetime.datetime.now().strftime("%H:%M")
        return rx.ui.toast("Settings saved", description="Your changes are live.")

    @rx.event
    def cancel(self):
        """Put the form back to the last saved values."""
        for key, value in self.saved.items():
            setattr(self, key, value)

    @rx.var
    def dirty(self) -> bool:
        """Whether the form differs from the saved values.

        Returns:
            True when there are unsaved changes.
        """
        return any(getattr(self, key) != value for key, value in self.saved.items())
