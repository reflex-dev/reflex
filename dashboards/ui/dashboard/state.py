"""State of Northwind Ops."""

import dataclasses
import datetime
import math

import reflex as rx
from dashboard.data import (
    CUSTOMERS,
    ORDERS,
    REVENUE,
    TODAY,
    Customer,
    Order,
    initials_of,
)

PAGE_SIZE = 10
BLANK_ORDER = Order(
    id="", customer="", initials="", email="", date="", channel="", status="", total=0.0
)


def money(value: float) -> str:
    """Format a dollar amount.

    Args:
        value: The amount.

    Returns:
        The amount with a dollar sign and thousands separators.
    """
    return f"${value:,.2f}"


class ShellState(rx.State):
    """The navigation drawer on narrow screens."""

    nav_open: bool = False

    @rx.event
    def set_nav_open(self, value: bool):
        """Open or close the navigation drawer.

        Args:
            value: Whether it is open.
        """
        self.nav_open = value


class OverviewState(rx.State):
    """The range of the revenue chart."""

    range: str = "30"

    @rx.event
    def set_range(self, value: str):
        """Switch the revenue chart's range.

        Args:
            value: The number of days, as a string.
        """
        self.range = value

    @rx.var
    def revenue_series(self) -> list[dict]:
        """The daily revenue of the chosen range.

        Returns:
            A row per day, oldest first.
        """
        return REVENUE[-int(self.range) :]

    @rx.var
    def range_total(self) -> str:
        """The revenue of the chosen range.

        Returns:
            The formatted total.
        """
        return f"${sum(row['revenue'] for row in REVENUE[-int(self.range) :]):,}"

    @rx.var
    def range_change(self) -> str:
        """The change of the range's revenue against the range before it.

        Returns:
            A signed percentage.
        """
        days = int(self.range)
        now = sum(row["revenue"] for row in REVENUE[-days:])
        before = sum(row["revenue"] for row in REVENUE[-2 * days : -days])
        return f"{(now - before) / before * 100:+.1f}%"


class OrdersState(rx.State):
    """The orders table, its filters and its dialogs."""

    orders: list[Order] = ORDERS
    search: str = ""
    status_filter: str = "all"
    sort_key: str = "date"
    sort_desc: bool = True
    page: int = 1

    form_open: bool = False
    form_customer: str = ""
    form_channel: str = ""
    form_amount: str = ""
    form_paid: bool = True
    form_errors: dict[str, str] = {}

    selected_id: str = ""
    view_open: bool = False
    delete_open: bool = False

    @rx.var
    def filtered(self) -> list[Order]:
        """The orders that match the search and filter, sorted.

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
        key = self.sort_key
        rows.sort(key=lambda o: (getattr(o, key), o.id), reverse=self.sort_desc)
        return rows

    @rx.var
    def page_count(self) -> int:
        """How many pages the filtered orders fill.

        Returns:
            At least one.
        """
        return max(1, math.ceil(len(self.filtered) / PAGE_SIZE))

    @rx.var
    def page_rows(self) -> list[Order]:
        """The orders on the current page.

        Returns:
            Up to ten orders.
        """
        start = (self.page - 1) * PAGE_SIZE
        return self.filtered[start : start + PAGE_SIZE]

    @rx.var
    def result_summary(self) -> str:
        """Which orders the page shows.

        Returns:
            A line such as "Showing 1–10 of 52 orders".
        """
        total = len(self.filtered)
        if not total:
            return "No orders"
        start = (self.page - 1) * PAGE_SIZE
        return f"Showing {start + 1}–{min(start + PAGE_SIZE, total)} of {total} orders"

    @rx.var
    def recent(self) -> list[Order]:
        """The five latest orders.

        Returns:
            The orders, newest first.
        """
        return sorted(self.orders, key=lambda o: (o.date, o.id), reverse=True)[:5]

    @rx.var
    def aria_sort(self) -> dict[str, str]:
        """The aria-sort of each sortable column.

        Returns:
            A value for every column key.
        """
        keys = ("id", "customer", "date", "channel", "status", "total")
        direction = "descending" if self.sort_desc else "ascending"
        return {k: direction if k == self.sort_key else "none" for k in keys}

    @rx.var
    def selected(self) -> Order:
        """The order the view or delete dialog is about.

        Returns:
            The order, or a blank one when none is selected.
        """
        return next((o for o in self.orders if o.id == self.selected_id), BLANK_ORDER)

    @rx.event
    def set_search(self, value: str):
        """Filter by text.

        Args:
            value: The search text.
        """
        self.search = value
        self.page = 1

    @rx.event
    def search_from_top_bar(self, form: dict):
        """Search the orders from the top bar and show them.

        Args:
            form: The submitted search form.

        Returns:
            A redirect to the orders page.
        """
        self.set_search(form.get("q", ""))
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
        """Sort by a column, flipping the direction when it is already sorted by it.

        Args:
            key: The column's field.
        """
        if self.sort_key == key:
            self.sort_desc = not self.sort_desc
        else:
            self.sort_key = key
            self.sort_desc = key in ("date", "total")
        self.page = 1

    @rx.event
    def set_page(self, page: int):
        """Go to a page.

        Args:
            page: The page, from one.
        """
        self.page = page

    @rx.event
    def set_form_open(self, value: bool):
        """Open or close the new order dialog, starting from a blank form.

        Args:
            value: Whether it is open.
        """
        self.form_open = value
        if value:
            self.form_customer = ""
            self.form_channel = ""
            self.form_amount = ""
            self.form_paid = True
            self.form_errors = {}

    @rx.event
    def set_form_customer(self, value: str):
        """Set the customer of the new order.

        Args:
            value: The name.
        """
        self.form_customer = value
        self.form_errors.pop("customer", None)

    @rx.event
    def set_form_channel(self, value: str):
        """Set the channel of the new order.

        Args:
            value: The channel.
        """
        self.form_channel = value
        self.form_errors.pop("channel", None)

    @rx.event
    def set_form_amount(self, value: str):
        """Set the amount of the new order.

        Args:
            value: The amount as typed.
        """
        self.form_amount = value
        self.form_errors.pop("amount", None)

    @rx.event
    def set_form_paid(self, value: bool):
        """Set whether the new order is paid.

        Args:
            value: Whether it is paid.
        """
        self.form_paid = value

    @rx.event
    def submit_order(self):
        """Validate the new order and add it.

        Returns:
            A success toast, when the order is added.
        """
        errors = {}
        name = self.form_customer.strip()
        if not name:
            errors["customer"] = "Enter the customer's name."
        if not self.form_channel:
            errors["channel"] = "Choose a channel."
        try:
            amount = round(float(self.form_amount), 2)
            if amount <= 0:
                errors["amount"] = "The amount must be more than zero."
        except ValueError:
            amount = 0.0
            errors["amount"] = "Enter an amount, such as 129.90."
        self.form_errors = errors
        if errors:
            return None
        next_id = max(int(o.id.removeprefix("NW-")) for o in self.orders) + 1
        order = Order(
            id=f"NW-{next_id}",
            customer=name,
            initials=initials_of(name),
            email=f"{'.'.join(name.lower().split())}@example.com",
            date=TODAY.isoformat(),
            channel=self.form_channel,
            status="Paid" if self.form_paid else "Pending",
            total=amount,
        )
        self.orders = [order, *self.orders]
        self.form_open = False
        self.search = ""
        self.status_filter = "all"
        self.sort_key = "date"
        self.sort_desc = True
        self.page = 1
        return rx.ui.toast.success(
            f"Order {order.id} created",
            description=f"{money(amount)} from {name} via {order.channel}.",
        )

    @rx.event
    def view(self, order_id: str):
        """Show an order's details.

        Args:
            order_id: The order.
        """
        self.selected_id = order_id
        self.view_open = True

    @rx.event
    def set_view_open(self, value: bool):
        """Open or close the order details.

        Args:
            value: Whether it is open.
        """
        self.view_open = value

    @rx.event
    def refund(self, order_id: str):
        """Refund an order.

        Args:
            order_id: The order.

        Returns:
            A toast that says what happened.
        """
        for i, order in enumerate(self.orders):
            if order.id == order_id:
                if order.status == "Refunded":
                    return rx.ui.toast.info(f"Order {order_id} is already refunded")
                self.orders[i] = dataclasses.replace(order, status="Refunded")
                return rx.ui.toast.success(
                    f"Order {order_id} refunded",
                    description=f"{money(order.total)} returned to {order.customer}.",
                )
        return None

    @rx.event
    def ask_delete(self, order_id: str):
        """Ask to confirm deleting an order.

        Args:
            order_id: The order.
        """
        self.selected_id = order_id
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
        """Delete the selected order.

        Returns:
            A toast that says it was deleted.
        """
        order_id = self.selected_id
        self.orders = [o for o in self.orders if o.id != order_id]
        self.delete_open = False
        self.page = min(self.page, self.page_count)
        return rx.ui.toast(f"Order {order_id} deleted")


class CustomersState(rx.State):
    """The customer grid's search and tier filter."""

    customers: list[Customer] = CUSTOMERS
    search: str = ""
    tier: str = "All"

    @rx.event
    def set_search(self, value: str):
        """Filter by name or email.

        Args:
            value: The search text.
        """
        self.search = value

    @rx.event
    def set_tier(self, value: str):
        """Filter by tier.

        Args:
            value: A tier, or "All".
        """
        self.tier = value

    @rx.var
    def filtered(self) -> list[Customer]:
        """The customers that match the search and tier.

        Returns:
            The matching customers.
        """
        query = self.search.strip().lower()
        return [
            c
            for c in self.customers
            if (self.tier == "All" or c.tier == self.tier)
            and (not query or query in c.name.lower() or query in c.email.lower())
        ]


SETTINGS_DEFAULTS = {
    "full_name": "Jordan Lee",
    "email": "jordan.lee@northwind.example",
    "role": "Operations lead",
    "bio": "Keeps the warehouse humming and the dashboards honest.",
    "timezone": "America/Los_Angeles",
    "notify_orders": True,
    "notify_refunds": True,
    "weekly_digest": False,
    "channels": ["email", "slack"],
    "digest": "daily",
    "low_stock": 25,
    "theme": "system",
    "density": "comfortable",
    "reduce_motion": False,
}


class SettingsState(rx.State):
    """The settings form: a draft the form edits, and the values saved."""

    full_name: str = SETTINGS_DEFAULTS["full_name"]
    email: str = SETTINGS_DEFAULTS["email"]
    role: str = SETTINGS_DEFAULTS["role"]
    bio: str = SETTINGS_DEFAULTS["bio"]
    timezone: str = SETTINGS_DEFAULTS["timezone"]
    notify_orders: bool = SETTINGS_DEFAULTS["notify_orders"]
    notify_refunds: bool = SETTINGS_DEFAULTS["notify_refunds"]
    weekly_digest: bool = SETTINGS_DEFAULTS["weekly_digest"]
    channels: list[str] = SETTINGS_DEFAULTS["channels"]
    digest: str = SETTINGS_DEFAULTS["digest"]
    low_stock: int = SETTINGS_DEFAULTS["low_stock"]
    theme: str = SETTINGS_DEFAULTS["theme"]
    density: str = SETTINGS_DEFAULTS["density"]
    reduce_motion: bool = SETTINGS_DEFAULTS["reduce_motion"]

    saved: dict[str, str | bool | int | list[str]] = SETTINGS_DEFAULTS
    saved_at: str = ""

    def _draft(self) -> dict:
        return {key: getattr(self, key) for key in SETTINGS_DEFAULTS}

    @rx.var(deps=[*SETTINGS_DEFAULTS, "saved"], auto_deps=False)
    def dirty(self) -> bool:
        """Whether the form differs from what was saved.

        Returns:
            True when there is something to save.
        """
        return self._draft() != self.saved

    @rx.var
    def name_error(self) -> str:
        """The error of the name field.

        Returns:
            A message, or "".
        """
        return "" if self.full_name.strip() else "Your name can't be empty."

    @rx.var
    def email_error(self) -> str:
        """The error of the email field.

        Returns:
            A message, or "".
        """
        local, _, domain = self.email.partition("@")
        return (
            "" if local and "." in domain else "Enter an email such as you@company.com."
        )

    @rx.event
    def set_field(self, field: str, value: str | bool | int | list[str]):
        """Set a field of the draft.

        Args:
            field: The field's name.
            value: Its new value.
        """
        setattr(self, field, value)

    @rx.event
    def set_low_stock(self, value: list[float]):
        """Set the low-stock threshold from the slider.

        Args:
            value: The slider's values.
        """
        self.low_stock = int(value[0])

    @rx.event
    def save(self):
        """Save the draft.

        Returns:
            A toast that confirms the save, or says what to fix.
        """
        if self.name_error or self.email_error:
            return rx.ui.toast.error(
                "Settings not saved", description="Fix the highlighted fields first."
            )
        self.saved = self._draft()
        self.saved_at = datetime.datetime.now().strftime("%H:%M")
        return rx.ui.toast.success(
            "Settings saved", description="Your changes are live."
        )

    @rx.event
    def cancel(self):
        """Discard the draft.

        Returns:
            A toast that says the changes were discarded.
        """
        for key, value in self.saved.items():
            setattr(self, key, list(value) if isinstance(value, list) else value)
        return rx.ui.toast.info("Changes discarded")
