"""Application state."""

import dataclasses
import datetime
from typing import Any

import reflex as rx

from dashboard import data

CUSTOMERS = data.seed_customers()
DAILY = data.seed_daily()
SORT_KEYS = {"id", "customer", "date", "channel", "status", "total"}
PAGE_SIZE = 10


@dataclasses.dataclass
class Kpi:
    """A KPI card."""

    label: str
    value: str
    change: str
    up: bool
    good: bool
    spark: list[dict[str, float]]


def _pct(now: float, before: float) -> float:
    return (now - before) / before * 100 if before else 0.0


def _bucket(rows: list[dict], points: int) -> list[list[dict]]:
    size = max(1, len(rows) // points)
    return [rows[i : i + size] for i in range(0, len(rows), size)]


class UIState(rx.State):
    """Shell state: the mobile navigation drawer."""

    nav_open: bool = False

    @rx.event
    def set_nav_open(self, value: bool):
        """Open or close the mobile navigation drawer.

        Args:
            value: Whether the drawer is open.
        """
        self.nav_open = value

    @rx.event
    def sign_out(self):
        """Pretend to sign out.

        Returns:
            A toast.
        """
        return rx.toast.info("Signed out (demo)", description="Sample data only.")


class OverviewState(rx.State):
    """Overview page state."""

    range: str = "30"

    @rx.event
    def set_range(self, value: str | list[str]):
        """Change the revenue range.

        Args:
            value: "7", "30" or "90".
        """
        if isinstance(value, str) and value in {"7", "30", "90"}:
            self.range = value
            self.range_touched = True

    range_touched: bool = False

    @rx.event
    async def apply_default_range(self):
        """Use the saved default range until the user picks one."""
        if not self.range_touched:
            settings = await self.get_state(SettingsState)
            self.range = settings.saved["default_range"]

    @rx.var
    def revenue_series(self) -> list[dict[str, Any]]:
        """Daily revenue for the selected range.

        Returns:
            Chart rows.
        """
        return [
            {"label": d["label"], "revenue": d["revenue"]}
            for d in DAILY[-int(self.range) :]
        ]

    @rx.var
    def revenue_total(self) -> str:
        """Total revenue in the selected range.

        Returns:
            The formatted total.
        """
        return data.money(sum(d["revenue"] for d in DAILY[-int(self.range) :]), False)

    @rx.var
    def kpis(self) -> list[Kpi]:
        """KPI cards comparing the selected range with the one before it.

        Returns:
            Revenue, orders, average order value and refund rate.
        """
        days = int(self.range)
        now, before = DAILY[-days:], DAILY[-2 * days : -days]

        def totals(rows: list[dict]) -> tuple[float, int, float, float]:
            revenue = sum(r["revenue"] for r in rows)
            orders = sum(r["orders"] for r in rows)
            refunds = sum(r["refunds"] for r in rows)
            return revenue, orders, revenue / orders, refunds / orders * 100

        cur, prev = totals(now), totals(before)
        buckets = [totals(b) for b in _bucket(now, 14)]
        specs = [
            ("Revenue", data.money(cur[0], False), True),
            ("Orders", f"{cur[1]:,}", True),
            ("Average order value", data.money(cur[2]), True),
            ("Refund rate", f"{cur[3]:.2f}%", False),
        ]
        kpis = []
        for i, (label, value, higher_is_better) in enumerate(specs):
            change = _pct(cur[i], prev[i])
            kpis.append(
                Kpi(
                    label=label,
                    value=value,
                    change=f"{'+' if change >= 0 else ''}{change:.1f}%",
                    up=change >= 0,
                    good=(change >= 0) == higher_is_better,
                    spark=[{"v": round(b[i], 2)} for b in buckets],
                )
            )
        return kpis


class OrdersState(rx.State):
    """Orders table state."""

    orders: list[data.Order] = data.seed_orders(CUSTOMERS)
    search: str = ""
    status_filter: str = "all"
    sort_key: str = "date"
    sort_desc: bool = True
    page: int = 1
    new_open: bool = False
    form_errors: dict[str, str] = {}
    view_open: bool = False
    selected: data.Order | None = None
    delete_id: str = ""
    next_number: int = 1251

    @rx.var
    def filtered(self) -> list[data.Order]:
        """Orders matching the search and status filter, sorted.

        Returns:
            The matching orders.
        """
        q = self.search.strip().lower()
        rows = [
            o
            for o in self.orders
            if (self.status_filter == "all" or o.status == self.status_filter)
            and (
                not q
                or q in o.id.lower()
                or q in o.customer.lower()
                or q in o.channel.lower()
            )
        ]
        key = self.sort_key
        # Ties fall back to the order id so the sort is stable across pages.
        rows.sort(key=lambda o: o.id, reverse=self.sort_desc)
        rows.sort(key=lambda o: getattr(o, key), reverse=self.sort_desc)
        return rows

    @rx.var
    def match_count(self) -> int:
        """Number of matching orders.

        Returns:
            The count.
        """
        return len(self.filtered)

    @rx.var
    def page_count(self) -> int:
        """Number of pages.

        Returns:
            At least 1.
        """
        return max(1, -(-len(self.filtered) // PAGE_SIZE))

    @rx.var
    def current_page(self) -> int:
        """The page, clamped to the available pages.

        Returns:
            The 1-based page.
        """
        return min(self.page, self.page_count)

    @rx.var
    def page_rows(self) -> list[data.Order]:
        """The rows on the current page.

        Returns:
            Up to 10 orders.
        """
        start = (self.current_page - 1) * PAGE_SIZE
        return self.filtered[start : start + PAGE_SIZE]

    @rx.var
    def range_label(self) -> str:
        """The "Showing x-y of z" text.

        Returns:
            The label.
        """
        if not self.match_count:
            return "No orders"
        start = (self.current_page - 1) * PAGE_SIZE
        end = min(start + PAGE_SIZE, self.match_count)
        return f"Showing {start + 1}–{end} of {self.match_count}"

    @rx.var
    def recent(self) -> list[data.Order]:
        """The five newest orders.

        Returns:
            The orders.
        """
        return sorted(self.orders, key=lambda o: (o.date, o.id), reverse=True)[:5]

    @rx.var
    def by_channel(self) -> list[dict[str, Any]]:
        """Order count and revenue per channel.

        Returns:
            Chart rows.
        """
        rows = {c: {"channel": c, "orders": 0, "revenue": 0.0} for c in data.CHANNELS}
        for o in self.orders:
            rows[o.channel]["orders"] += 1
            if o.status == "Paid":
                rows[o.channel]["revenue"] = round(
                    rows[o.channel]["revenue"] + o.total, 2
                )
        return list(rows.values())

    @rx.event
    def set_search(self, value: str):
        """Set the search text.

        Args:
            value: The text.
        """
        self.search = value
        self.page = 1

    @rx.event
    def set_status_filter(self, value: str):
        """Set the status filter.

        Args:
            value: A status or "all".
        """
        self.status_filter = value
        self.page = 1

    @rx.event
    def sort_by(self, key: str):
        """Sort by a column, toggling direction if it is already sorted.

        Args:
            key: The column key.
        """
        if key not in SORT_KEYS:
            return
        if self.sort_key == key:
            self.sort_desc = not self.sort_desc
        else:
            self.sort_key = key
            self.sort_desc = key in {"date", "total"}

    @rx.event
    def go_to(self, page: int):
        """Go to a page.

        Args:
            page: The 1-based page.
        """
        self.page = max(1, min(page, self.page_count))

    @rx.event
    def global_search(self, form: dict[str, Any]):
        """Search orders from the top bar.

        Args:
            form: The submitted form, with key "q".

        Returns:
            A redirect to the orders page.
        """
        self.search = str(form.get("q", ""))
        self.status_filter = "all"
        self.page = 1
        return rx.redirect("/orders")

    @rx.event
    def set_new_open(self, value: bool):
        """Open or close the new order dialog.

        Args:
            value: Whether it is open.
        """
        self.new_open = value
        self.form_errors = {}

    @rx.event
    def create_order(self, form: dict[str, Any]):
        """Validate the new order form and add the order.

        Args:
            form: The submitted form data.

        Returns:
            A success toast when the order was added.
        """
        customer = str(form.get("customer", "")).strip()
        channel = str(form.get("channel", ""))
        errors = {}
        if not customer:
            errors["customer"] = "Enter the customer's name."
        if channel not in data.CHANNELS:
            errors["channel"] = "Choose a channel."
        try:
            amount = float(form.get("amount") or "")
        except ValueError:
            amount = 0.0
        if not amount > 0:
            errors["amount"] = "Enter an amount greater than 0."
        self.form_errors = errors
        if errors:
            return None
        order = data.make_order(
            self.next_number,
            customer,
            data.TODAY,
            channel,
            "Paid" if form.get("paid") else "Pending",
            amount,
        )
        self.next_number += 1
        self.orders.insert(0, order)
        self.new_open = False
        self.search = ""
        self.status_filter = "all"
        self.sort_key, self.sort_desc, self.page = "date", True, 1
        return rx.toast.success(
            f"Order {order.id} created", description=f"{customer} · {order.total_label}"
        )

    def _find(self, order_id: str) -> int:
        return next(i for i, o in enumerate(self.orders) if o.id == order_id)

    @rx.event
    def view(self, order_id: str):
        """Show an order's details.

        Args:
            order_id: The order id.
        """
        self.selected = self.orders[self._find(order_id)]
        self.view_open = True

    @rx.event
    def set_view_open(self, value: bool):
        """Open or close the order details dialog.

        Args:
            value: Whether it is open.
        """
        self.view_open = value

    @rx.event
    def refund(self, order_id: str):
        """Refund an order.

        Args:
            order_id: The order id.

        Returns:
            A toast describing the result.
        """
        order = self.orders[self._find(order_id)]
        if order.status != "Paid":
            return rx.toast.warning(
                f"Only paid orders can be refunded ({order.status})."
            )
        order.status = "Refunded"
        return rx.toast.success(
            f"Order {order_id} refunded", description=order.total_label
        )

    @rx.event
    def ask_delete(self, order_id: str):
        """Ask to confirm deleting an order.

        Args:
            order_id: The order id.
        """
        self.delete_id = order_id

    @rx.event
    def cancel_delete(self, open_: bool = False):
        """Close the delete confirmation.

        Args:
            open_: The dialog's open state (ignored unless it is closing).
        """
        if not open_:
            self.delete_id = ""

    @rx.event
    def confirm_delete(self):
        """Delete the order awaiting confirmation.

        Returns:
            A toast.
        """
        order_id = self.delete_id
        self.orders.pop(self._find(order_id))
        self.delete_id = ""
        return rx.toast.success(f"Order {order_id} deleted")


class CustomersState(rx.State):
    """Customers page state."""

    customers: list[data.Customer] = CUSTOMERS
    search: str = ""
    tier: str = "All"

    @rx.var
    def visible(self) -> list[data.Customer]:
        """Customers matching the search and tier.

        Returns:
            The customers.
        """
        q = self.search.strip().lower()
        return [
            c
            for c in self.customers
            if (self.tier == "All" or c.tier == self.tier)
            and (not q or q in c.name.lower() or q in c.email.lower())
        ]

    @rx.event
    def set_search(self, value: str):
        """Set the search text.

        Args:
            value: The text.
        """
        self.search = value

    @rx.var
    def count_label(self) -> str:
        """How many customers are shown.

        Returns:
            The label, like "3 customers".
        """
        n = len(self.visible)
        return f"{n} customer{'' if n == 1 else 's'}"

    @rx.event
    def set_tier(self, value: str | list[str]):
        """Set the tier filter.

        Args:
            value: A tier or "All".
        """
        if isinstance(value, str):
            self.tier = value


SETTINGS_DEFAULTS: dict[str, Any] = {
    "full_name": "Jordan Avery",
    "email": "jordan@northwind.example",
    "company": "Northwind Traders",
    "bio": "Operations lead. I look after fulfilment, refunds and stock levels.",
    "timezone": "Europe/London",
    "email_alerts": True,
    "push_alerts": False,
    "weekly_digest": True,
    "topics": ["orders", "refunds", "stock"],
    "density": "comfortable",
    "default_range": "30",
    "low_stock": 25,
}
TOPICS = {
    "orders": "New orders",
    "refunds": "Refund requests",
    "stock": "Low stock",
    "customers": "New customers",
}


class SettingsState(rx.State):
    """Settings form state: a draft and the saved values."""

    full_name: str = SETTINGS_DEFAULTS["full_name"]
    email: str = SETTINGS_DEFAULTS["email"]
    company: str = SETTINGS_DEFAULTS["company"]
    bio: str = SETTINGS_DEFAULTS["bio"]
    timezone: str = SETTINGS_DEFAULTS["timezone"]
    email_alerts: bool = SETTINGS_DEFAULTS["email_alerts"]
    push_alerts: bool = SETTINGS_DEFAULTS["push_alerts"]
    weekly_digest: bool = SETTINGS_DEFAULTS["weekly_digest"]
    topics: list[str] = SETTINGS_DEFAULTS["topics"]
    density: str = SETTINGS_DEFAULTS["density"]
    default_range: str = SETTINGS_DEFAULTS["default_range"]
    low_stock: int = SETTINGS_DEFAULTS["low_stock"]
    saved: dict[str, Any] = SETTINGS_DEFAULTS
    saved_at: str = ""
    table_size: str = "2"

    def _draft(self) -> dict[str, Any]:
        return {key: getattr(self, key) for key in SETTINGS_DEFAULTS}

    # _draft reads fields by name, which dependency tracking can't see.
    @rx.var(deps=[*SETTINGS_DEFAULTS, "saved"], auto_deps=False)
    def dirty(self) -> bool:
        """Whether the draft differs from the saved values.

        Returns:
            True when there are unsaved changes.
        """
        return self._draft() != self.saved

    @rx.event
    def update(self, field: str, value: Any):
        """Set one draft field.

        Args:
            field: The field name.
            value: The new value.
        """
        if field in SETTINGS_DEFAULTS:
            setattr(self, field, value)

    @rx.event
    def set_low_stock(self, value: list[int | float]):
        """Set the low-stock threshold from the slider.

        Args:
            value: The slider values.
        """
        self.low_stock = int(value[0])

    @rx.event
    def toggle_topic(self, topic: str, checked: bool):
        """Add or remove a notification topic.

        Args:
            topic: The topic key.
            checked: Whether it is selected.
        """
        topics = [t for t in self.topics if t != topic]
        self.topics = [*topics, topic] if checked else topics

    @rx.event
    def save(self):
        """Save the draft.

        Returns:
            A toast, or an error toast when the profile is invalid.
        """
        if not self.full_name.strip() or "@" not in self.email:
            return rx.toast.error("Add your name and a valid email before saving.")
        self.saved = self._draft()
        self.table_size = "1" if self.density == "compact" else "2"
        self.saved_at = datetime.datetime.now().strftime("%H:%M")
        return rx.toast.success("Settings saved")

    @rx.event
    def cancel(self):
        """Discard the draft.

        Returns:
            A toast.
        """
        for key, value in self.saved.items():
            setattr(self, key, value)
        return rx.toast.info("Changes discarded")
