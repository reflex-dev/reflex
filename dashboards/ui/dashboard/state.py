"""State of the Northwind Ops dashboard."""

import datetime
import math

import reflex as rx

from dashboard.data import CHANNELS, TODAY, Customer, Order, make_order, money, seed

ORDERS, CUSTOMERS, DAYS = seed()
PAGE_SIZE = 10
RANGES = {"7d": 7, "30d": 30, "90d": 90}


def _change(current: float, previous: float) -> float:
    """Percentage change between two periods.

    Args:
        current: The value this period.
        previous: The value last period.

    Returns:
        The change, rounded to one decimal.
    """
    return round((current - previous) / previous * 100, 1) if previous else 0.0


def _kpis() -> list[dict]:
    """Compute the KPI cards from the last 30 days against the 30 before.

    Returns:
        One dict per KPI card.
    """
    cur, prev = DAYS[-30:], DAYS[-60:-30]
    rev = sum(d["revenue"] for d in cur), sum(d["revenue"] for d in prev)
    cnt = sum(d["orders"] for d in cur), sum(d["orders"] for d in prev)
    refunds = sum(d["refunds"] for d in cur), sum(d["refunds"] for d in prev)
    aov = rev[0] / cnt[0], rev[1] / cnt[1]
    rate = refunds[0] / cnt[0] * 100, refunds[1] / cnt[1] * 100
    spark = DAYS[-14:]
    cards = [
        ("Revenue", f"${rev[0] / 1000:,.1f}k", _change(*rev), False,
         [d["revenue"] for d in spark], "dollar-sign"),
        ("Orders", f"{cnt[0]:,}", _change(*cnt), False,
         [d["orders"] for d in spark], "shopping-cart"),
        ("Average order value", money(aov[0]), _change(*aov), False,
         [round(d["revenue"] / d["orders"], 2) for d in spark], "receipt"),
        ("Refund rate", f"{rate[0]:.2f}%", round(rate[0] - rate[1], 2), True,
         [round(d["refunds"] / d["orders"] * 100, 2) for d in spark], "undo-2"),
    ]  # fmt: skip
    return [
        {
            "label": label,
            "value": value,
            "change": f"{'+' if change >= 0 else ''}{change}{' pts' if lower_is_better else '%'}",
            "up": change >= 0,
            # A falling refund rate is good news, so it is green.
            "good": (change < 0) if lower_is_better else (change >= 0),
            "spark": [{"v": v} for v in series],
            "icon": icon,
        }
        for label, value, change, lower_is_better, series, icon in cards
    ]


KPIS = _kpis()


class UIState(rx.State):
    """Shell state: the mobile navigation drawer."""

    nav_open: bool = False

    @rx.event
    def set_nav_open(self, value: bool):
        """Open or close the navigation drawer.

        Args:
            value: Whether it is open.
        """
        self.nav_open = value


class OverviewState(rx.State):
    """The overview page: the revenue range."""

    range: str = "30d"

    @rx.event
    def set_range(self, value: str):
        """Choose the range of the revenue chart.

        Args:
            value: One of the RANGES keys.
        """
        if value in RANGES:
            self.range = value

    @rx.var
    def kpis(self) -> list[dict]:
        """The KPI cards.

        Returns:
            The cards.
        """
        return KPIS

    @rx.var
    def revenue_series(self) -> list[dict]:
        """Daily revenue for the chosen range, with the period before it.

        Returns:
            One point per day.
        """
        n = RANGES[self.range]
        cur, prev = DAYS[-n:], DAYS[-2 * n : -n]
        return [
            {"date": c["date"], "revenue": c["revenue"], "previous": p["revenue"]}
            for c, p in zip(cur, prev, strict=True)
        ]

    @rx.var
    def range_total(self) -> str:
        """Total revenue in the chosen range.

        Returns:
            The formatted total.
        """
        return money(sum(d["revenue"] for d in DAYS[-RANGES[self.range] :]))

    @rx.var
    def range_change(self) -> str:
        """Change of the range's revenue against the period before it.

        Returns:
            The formatted change.
        """
        n = RANGES[self.range]
        change = _change(
            sum(d["revenue"] for d in DAYS[-n:]),
            sum(d["revenue"] for d in DAYS[-2 * n : -n]),
        )
        return f"{'+' if change >= 0 else ''}{change}% vs previous {n} days"


class OrdersState(rx.State):
    """The orders: table, filters, the new-order dialog and row actions."""

    orders: list[Order] = ORDERS
    search: str = ""
    status_filter: str = "All"
    sort_key: str = "date"
    sort_desc: bool = True
    page: int = 1

    dialog_open: bool = False
    form_errors: rx.Field[dict[str, str]] = rx.field(default_factory=dict)
    form_channel: str = "Web"
    form_paid: bool = True
    notice: str = ""

    view_id: str = ""
    delete_id: str = ""

    @rx.var
    def filtered(self) -> list[Order]:
        """Orders that match the search and status filter, sorted.

        Returns:
            The matching orders.
        """
        query = self.search.strip().lower()
        rows = [
            o
            for o in self.orders
            if (self.status_filter == "All" or o.status == self.status_filter)
            and (
                not query
                or query in o.id.lower()
                or query in o.customer.lower()
                or query in o.channel.lower()
            )
        ]
        rows.sort(
            key=lambda o: (getattr(o, self.sort_key), o.id), reverse=self.sort_desc
        )
        return rows

    @rx.var
    def page_count(self) -> int:
        """Number of pages of the filtered orders.

        Returns:
            At least one.
        """
        return max(1, math.ceil(len(self.filtered) / PAGE_SIZE))

    @rx.var
    def current_page(self) -> int:
        """The page shown, clamped to the pages that exist.

        Returns:
            The page number.
        """
        return min(self.page, self.page_count)

    @rx.var
    def page_rows(self) -> list[Order]:
        """The orders on the current page.

        Returns:
            Up to PAGE_SIZE orders.
        """
        start = (self.current_page - 1) * PAGE_SIZE
        return self.filtered[start : start + PAGE_SIZE]

    @rx.var
    def range_label(self) -> str:
        """Which rows the page shows, out of how many.

        Returns:
            For example "Showing 11-20 of 52".
        """
        total = len(self.filtered)
        if not total:
            return "No orders"
        start = (self.current_page - 1) * PAGE_SIZE
        return f"Showing {start + 1}–{min(start + PAGE_SIZE, total)} of {total} orders"  # noqa: RUF001

    @rx.var
    def recent(self) -> list[Order]:
        """The five latest orders.

        Returns:
            The orders.
        """
        return sorted(self.orders, key=lambda o: (o.date, o.id), reverse=True)[:5]

    @rx.var
    def by_channel(self) -> list[dict]:
        """Order count and revenue per channel.

        Returns:
            One row per channel.
        """
        return [
            {
                "channel": c,
                "orders": sum(1 for o in self.orders if o.channel == c),
                "revenue": round(sum(o.total for o in self.orders if o.channel == c)),
            }
            for c in CHANNELS
        ]

    @rx.var
    def viewed(self) -> Order | None:
        """The order the details dialog shows.

        Returns:
            The order, if one is open.
        """
        return next((o for o in self.orders if o.id == self.view_id), None)

    @rx.event
    def set_search(self, value: str):
        """Filter by text.

        Args:
            value: The query.
        """
        self.search = value
        self.page = 1

    @rx.event
    def submit_global_search(self, form_data: dict):
        """Search orders from the top bar.

        Args:
            form_data: The search form, with its query under "q".

        Returns:
            A redirect to the orders page.
        """
        self.search = form_data.get("q", "")
        self.page = 1
        return rx.redirect("/orders")

    @rx.event
    def set_status_filter(self, value: str):
        """Filter by status.

        Args:
            value: A status, or "All".
        """
        self.status_filter = value
        self.page = 1

    @rx.event
    def sort_by(self, key: str):
        """Sort by a column, toggling the direction when it is already sorted.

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
            page: The page number.
        """
        self.page = max(1, min(page, self.page_count))

    @rx.event
    def set_dialog_open(self, value: bool):
        """Open or close the new-order dialog, resetting the form.

        Args:
            value: Whether it is open.
        """
        self.dialog_open = value
        self.form_errors = {}
        self.form_channel = "Web"
        self.form_paid = True

    @rx.event
    def set_form_channel(self, value: str):
        """Choose the channel of the new order.

        Args:
            value: The channel.
        """
        self.form_channel = value

    @rx.event
    def set_form_paid(self, value: bool):
        """Mark the new order as paid or pending.

        Args:
            value: Whether it is paid.
        """
        self.form_paid = value

    @rx.event
    def create_order(self, form_data: dict):
        """Validate the new-order form and add the order.

        Args:
            form_data: The form's values.
        """
        customer = str(form_data.get("customer", "")).strip()
        raw_amount = str(form_data.get("amount", "")).strip()
        errors = {}
        if not customer:
            errors["customer"] = "Enter the customer's name."
        try:
            amount = float(raw_amount)
            if amount <= 0:
                errors["amount"] = "The amount must be greater than zero."
        except ValueError:
            amount = 0.0
            errors["amount"] = "Enter an amount, for example 129.90."
        if self.form_channel not in CHANNELS:
            errors["channel"] = "Choose a channel."
        self.form_errors = errors
        if errors:
            return
        number = max(int(o.id.split("-")[1]) for o in self.orders) + 1
        order = make_order(
            number,
            customer,
            TODAY,
            self.form_channel,
            "Paid" if self.form_paid else "Pending",
            amount,
        )
        self.orders = [order, *self.orders]
        self.dialog_open = False
        self.notice = (
            f"Order {order.id} for {customer} ({order.total_label}) was created."
        )
        self.search = ""
        self.status_filter = "All"
        self.sort_key, self.sort_desc, self.page = "date", True, 1

    @rx.event
    def export_csv(self):
        """Download the orders as CSV.

        Returns:
            The download event.
        """
        lines = ["id,customer,date,channel,status,total"]
        lines += [
            f"{o.id},{o.customer},{o.date},{o.channel},{o.status},{o.total:.2f}"
            for o in self.orders
        ]
        return rx.download(data="\n".join(lines), filename="northwind-orders.csv")

    @rx.event
    def dismiss_notice(self):
        """Hide the success message."""
        self.notice = ""

    @rx.event
    def view(self, order_id: str):
        """Open the details of an order.

        Args:
            order_id: The order.
        """
        self.view_id = order_id

    @rx.event
    def close_view(self, value: bool):
        """Close the details dialog.

        Args:
            value: Whether the dialog stays open.
        """
        if not value:
            self.view_id = ""

    @rx.event
    def refund(self, order_id: str):
        """Mark an order as refunded.

        Args:
            order_id: The order.
        """
        for order in self.orders:
            if order.id == order_id:
                order.status = "Refunded"
                self.notice = f"Order {order_id} was refunded."
        self.orders = list(self.orders)

    @rx.event
    def ask_delete(self, order_id: str):
        """Ask to confirm deleting an order.

        Args:
            order_id: The order.
        """
        self.delete_id = order_id

    @rx.event
    def cancel_delete(self, value: bool):
        """Close the delete confirmation.

        Args:
            value: Whether the dialog stays open.
        """
        if not value:
            self.delete_id = ""

    @rx.event
    def confirm_delete(self):
        """Delete the order awaiting confirmation."""
        self.orders = [o for o in self.orders if o.id != self.delete_id]
        self.notice = f"Order {self.delete_id} was deleted."
        self.delete_id = ""
        self.page = min(self.page, self.page_count)


class CustomersState(rx.State):
    """The customers page: search and tier filter."""

    customers: list[Customer] = CUSTOMERS
    search: str = ""
    tier: str = "All"

    @rx.var
    def visible(self) -> list[Customer]:
        """Customers matching the search and tier.

        Returns:
            The customers.
        """
        query = self.search.strip().lower()
        return [
            c
            for c in self.customers
            if (self.tier == "All" or c.tier == self.tier)
            and (not query or query in c.name.lower() or query in c.email.lower())
        ]

    @rx.event
    def set_search(self, value: str):
        """Filter by name or email.

        Args:
            value: The query.
        """
        self.search = value

    @rx.event
    def set_tier(self, value: str):
        """Filter by tier.

        Args:
            value: A tier, or "All".
        """
        self.tier = value


SETTINGS_DEFAULTS: dict = {
    "name": "Jordan Rivera",
    "email": "jordan@northwind.example",
    "role": "Operations lead",
    "bio": "Keeps the warehouse humming and the dashboards honest.",
    "email_alerts": True,
    "push_alerts": False,
    "weekly_digest": True,
    "topics": ["orders", "refunds"],
    "digest_day": "Monday",
    "low_stock": 25,
    "timezone": "Europe/London",
    "density": "comfortable",
    "currency": "USD",
    "reduce_motion": False,
}


class SettingsState(rx.State):
    """The settings form: a draft and the saved values."""

    draft: dict = dict(SETTINGS_DEFAULTS)
    saved: dict = dict(SETTINGS_DEFAULTS)
    saved_at: str = ""
    # Bumped to remount the uncontrolled slider when the draft is reset.
    revision: int = 0

    @rx.var
    def dirty(self) -> bool:
        """Whether the draft differs from the saved values.

        Returns:
            True when there is something to save.
        """
        return self.draft != self.saved

    @rx.event
    def set_text(self, key: str, value: str):
        """Set a text setting.

        Args:
            key: The setting.
            value: Its value.
        """
        self.draft = {**self.draft, key: value}

    @rx.event
    def set_flag(self, key: str, value: bool):
        """Set an on/off setting.

        Args:
            key: The setting.
            value: Its value.
        """
        self.draft = {**self.draft, key: value}

    @rx.event
    def set_topics(self, value: list[str]):
        """Choose the alert topics.

        Args:
            value: The chosen topics.
        """
        self.draft = {**self.draft, "topics": value}

    @rx.event
    def set_low_stock(self, value: list[int | float]):
        """Set the low-stock threshold.

        Args:
            value: The slider's values.
        """
        self.draft = {**self.draft, "low_stock": int(value[0])}

    @rx.event
    def save(self):
        """Store the draft."""
        self.saved = dict(self.draft)
        self.saved_at = datetime.datetime.now().strftime("%H:%M:%S")

    @rx.event
    def cancel(self):
        """Throw the draft away."""
        self.draft = dict(self.saved)
        self.saved_at = ""
        self.revision += 1
