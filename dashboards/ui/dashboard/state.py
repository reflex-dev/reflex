"""The state of the dashboard: shell, overview, orders, customers and settings."""

import asyncio
import dataclasses
import datetime

import reflex as rx
from dashboard import data

PAGE_SIZE = 10


class NoticeState(rx.State):
    """A short confirmation shown in the corner of the screen, then dismissed."""

    message: str = ""
    tone: str = "grass"
    serial: int = 0

    @rx.event
    def dismiss(self):
        """Hide the notice."""
        self.message = ""

    @rx.event(background=True)
    async def expire(self, serial: int):
        """Hide the notice after a while, unless a newer one replaced it.

        Args:
            serial: The number of the notice to hide.
        """
        await asyncio.sleep(4)
        async with self:
            if self.serial == serial:
                self.message = ""


async def notify(state: rx.State, message: str, tone: str = "grass"):
    """Show a notice from any event handler.

    Args:
        state: The state whose handler shows it.
        message: What the notice says.
        tone: Its color scheme.

    Returns:
        The event that hides it later.
    """
    notice = await state.get_state(NoticeState)
    notice.message = message
    notice.tone = tone
    notice.serial += 1
    return NoticeState.expire(notice.serial)


class ShellState(rx.State):
    """The navigation drawer of narrow screens and the global search."""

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
        """Search the orders for what was typed in the top bar.

        Args:
            form: The values of the search form.

        Returns:
            The redirect to the orders page.
        """
        orders = await self.get_state(OrdersState)
        orders.search = str(form.get("q", "")).strip()
        orders.page = 1
        self.nav_open = False
        return rx.redirect("/orders")


class OverviewState(rx.State):
    """The revenue chart and its range."""

    days: str = "30"
    revenue: list[dict[str, str | int]] = data.seed_revenue()

    @rx.event
    def set_range(self, value: str):
        """Pick how many days the revenue chart shows.

        Args:
            value: "7", "30" or "90".
        """
        self.days = value

    @rx.var
    def revenue_points(self) -> list[dict[str, str | int]]:
        """The revenue of the chosen range.

        Returns:
            The points of the last days of the range.
        """
        return self.revenue[-int(self.days) :]

    @rx.var
    def range_total(self) -> str:
        """The total revenue of the chosen range.

        Returns:
            The total, formatted.
        """
        return f"${sum(int(p['revenue']) for p in self.revenue_points):,}"


class OrdersState(rx.State):
    """The orders table: its filters, sorting and paging, and the order forms."""

    orders: list[data.Order] = data.seed_orders()
    search: str = ""
    status: str = "All"
    sort_by: str = "date"
    sort_desc: bool = True
    page: int = 1

    form_open: bool = False
    customer: str = ""
    channel: str = ""
    amount: str = ""
    paid: bool = True
    errors: dict[str, str] = {}

    viewing: data.Order | None = None
    deleting: str = ""

    @rx.var
    def filtered(self) -> list[data.Order]:
        """The orders that match the search and the status, sorted.

        Returns:
            The matching orders.
        """
        query = self.search.lower()
        rows = [
            o
            for o in self.orders
            if (self.status == "All" or o.status == self.status)
            and (
                not query
                or query in o.customer.lower()
                or query in o.id.lower()
                or query in o.channel.lower()
            )
        ]
        rows.sort(key=lambda o: getattr(o, self.sort_by), reverse=self.sort_desc)
        return rows

    @rx.var
    def page_count(self) -> int:
        """The number of pages of the matching orders.

        Returns:
            At least one.
        """
        return max(1, -(-len(self.filtered) // PAGE_SIZE))

    @rx.var
    def page_rows(self) -> list[data.Order]:
        """The orders of the current page.

        Returns:
            Up to ten orders.
        """
        start = (self.page - 1) * PAGE_SIZE
        return self.filtered[start : start + PAGE_SIZE]

    @rx.var
    def range_label(self) -> str:
        """Which orders the page shows, as in "11–20 of 48".

        Returns:
            The label.
        """
        total = len(self.filtered)
        if not total:
            return "No orders"
        start = (self.page - 1) * PAGE_SIZE
        return f"{start + 1}–{min(start + PAGE_SIZE, total)} of {total}"

    @rx.var
    def recent(self) -> list[data.Order]:
        """The five latest orders.

        Returns:
            The orders, newest first.
        """
        return sorted(self.orders, key=lambda o: o.id, reverse=True)[:5]

    @rx.event
    def set_search(self, value: str):
        """Filter the orders by text.

        Args:
            value: What to look for.
        """
        self.search = value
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
    def sort(self, column: str):
        """Sort by a column, or flip the order when it already sorts by it.

        Args:
            column: The field to sort by.
        """
        if self.sort_by == column:
            self.sort_desc = not self.sort_desc
        else:
            self.sort_by = column
            self.sort_desc = column in ("date", "total")
        self.page = 1

    @rx.event
    def go(self, page: int):
        """Show a page of orders.

        Args:
            page: The page, clamped to those that exist.
        """
        self.page = min(max(1, page), self.page_count)

    @rx.event
    def set_form_open(self, value: bool):
        """Open or close the new order dialog, clearing it when it opens.

        Args:
            value: Whether it is open.
        """
        self.form_open = value
        if value:
            self.customer, self.channel, self.amount = "", "", ""
            self.paid = True
            self.errors = {}

    @rx.event
    def set_customer(self, value: str):
        """Set the customer of the new order.

        Args:
            value: The customer's name.
        """
        self.customer = value
        self.errors.pop("customer", None)

    @rx.event
    def set_channel(self, value: str):
        """Set the channel of the new order.

        Args:
            value: The channel.
        """
        self.channel = value
        self.errors.pop("channel", None)

    @rx.event
    def set_amount(self, value: str):
        """Set the amount of the new order.

        Args:
            value: The amount as typed.
        """
        self.amount = value
        self.errors.pop("amount", None)

    @rx.event
    def set_paid(self, value: bool):
        """Set whether the new order is paid.

        Args:
            value: Whether it is paid.
        """
        self.paid = value

    @rx.event
    async def create_order(self, _form: dict):
        """Validate the new order and add it to the top of the table.

        Args:
            _form: The values of the form, which state already holds.

        Returns:
            The event that hides the notice, when the order was added.
        """
        errors = {}
        if not self.customer.strip():
            errors["customer"] = "Enter the customer's name."
        if not self.channel:
            errors["channel"] = "Choose a channel."
        try:
            amount = round(float(self.amount), 2)
            if amount <= 0:
                raise ValueError
        except ValueError:
            errors["amount"] = "Enter an amount greater than 0."
            amount = 0.0
        self.errors = errors
        if errors:
            return None
        next_id = max(int(o.id.split("-")[1]) for o in self.orders) + 1
        order = data.Order(
            id=f"NW-{next_id}",
            customer=self.customer.strip(),
            date=data.TODAY.isoformat(),
            channel=self.channel,
            status="Paid" if self.paid else "Pending",
            total=amount,
        )
        self.orders = [order, *self.orders]
        self.form_open = False
        self.search, self.status, self.page = "", "All", 1
        return await notify(self, f"Order {order.id} for {order.customer} was created.")

    @rx.event
    def view(self, order_id: str):
        """Show the details of an order.

        Args:
            order_id: The id of the order.
        """
        self.viewing = next((o for o in self.orders if o.id == order_id), None)

    @rx.event
    def close_view(self, value: bool):
        """Close the details of an order.

        Args:
            value: Whether the dialog stays open.
        """
        if not value:
            self.viewing = None

    @rx.event
    async def refund(self, order_id: str):
        """Mark an order as refunded.

        Args:
            order_id: The id of the order.

        Returns:
            The event that hides the notice.
        """
        self.orders = [
            dataclasses.replace(o, status="Refunded") if o.id == order_id else o
            for o in self.orders
        ]
        return await notify(self, f"Order {order_id} was refunded.", "blue")

    @rx.event
    def ask_delete(self, order_id: str):
        """Ask to confirm deleting an order.

        Args:
            order_id: The id of the order.
        """
        self.deleting = order_id

    @rx.event
    def cancel_delete(self, value: bool):
        """Forget the order to delete when its dialog closes.

        Args:
            value: Whether the dialog stays open.
        """
        if not value:
            self.deleting = ""

    @rx.event
    async def confirm_delete(self):
        """Delete the order that was confirmed.

        Returns:
            The event that hides the notice.
        """
        order_id = self.deleting
        self.orders = [o for o in self.orders if o.id != order_id]
        self.deleting = ""
        self.page = min(self.page, self.page_count)
        return await notify(self, f"Order {order_id} was deleted.", "red")


class CustomersState(rx.State):
    """The customer cards and their filters."""

    customers: list[data.Customer] = data.seed_customers()
    search: str = ""
    tier: str = "All"

    @rx.event
    def set_search(self, value: str):
        """Filter the customers by text.

        Args:
            value: What to look for.
        """
        self.search = value

    @rx.event
    def set_tier(self, value: str):
        """Filter the customers by tier.

        Args:
            value: A tier, or "All".
        """
        self.tier = value

    @rx.var
    def shown(self) -> list[data.Customer]:
        """The customers that match the search and the tier.

        Returns:
            The matching customers.
        """
        query = self.search.lower()
        return [
            c
            for c in self.customers
            if (self.tier == "All" or c.tier == self.tier)
            and (not query or query in c.name.lower() or query in c.email.lower())
        ]


_SETTINGS_DEFAULTS = {
    "name": "Jordan Avery",
    "email": "jordan@northwind.example",
    "role": "Operations lead",
    "bio": "Runs fulfilment and returns for the EU warehouses.",
    "notify_email": True,
    "notify_push": False,
    "weekly_digest": True,
    "topics": ["orders", "refunds"],
    "density": "comfortable",
    "low_stock": 20,
    "currency": "USD",
}


class SettingsState(rx.State):
    """The settings form: what is edited and what was last saved."""

    name: str = _SETTINGS_DEFAULTS["name"]
    email: str = _SETTINGS_DEFAULTS["email"]
    role: str = _SETTINGS_DEFAULTS["role"]
    bio: str = _SETTINGS_DEFAULTS["bio"]
    notify_email: bool = True
    notify_push: bool = False
    weekly_digest: bool = True
    topics: list[str] = ["orders", "refunds"]
    density: str = "comfortable"
    low_stock: int = 20
    currency: str = "USD"
    saved: dict = dict(_SETTINGS_DEFAULTS)
    saved_at: str = ""
    error: str = ""

    def _values(self) -> dict:
        return {key: getattr(self, key) for key in _SETTINGS_DEFAULTS}

    # The fields are read through getattr, which dependency tracking cannot see.
    @rx.var(deps=[*_SETTINGS_DEFAULTS, "saved"], auto_deps=False)
    def dirty(self) -> bool:
        """Whether the form differs from what was saved.

        Returns:
            True when there are unsaved changes.
        """
        return self._values() != self.saved

    @rx.event
    def set_field(self, field: str, value: str | bool | list[str]):
        """Set one field of the form.

        Args:
            field: The name of the field.
            value: Its new value.
        """
        setattr(self, field, value)
        self.error = ""

    @rx.event
    def set_low_stock(self, value: list[int | float]):
        """Set the low-stock threshold from the slider.

        Args:
            value: The values of the slider's thumbs.
        """
        self.low_stock = int(value[0])

    @rx.event
    async def save(self):
        """Store the form, when its email is valid.

        Returns:
            The event that hides the notice, when it was saved.
        """
        if "@" not in self.email or not self.name.strip():
            self.error = "Enter a name and a valid email address."
            return None
        self.saved = self._values()
        self.saved_at = datetime.datetime.now().strftime("%H:%M")
        return await notify(self, "Settings saved.")

    @rx.event
    def cancel(self):
        """Put the form back to what was last saved."""
        for key, value in self.saved.items():
            setattr(self, key, value)
        self.error = ""
