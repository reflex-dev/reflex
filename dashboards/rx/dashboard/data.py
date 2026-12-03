"""Seeded sample data for Northwind Ops."""

import dataclasses
import datetime
import math
import random

TODAY = datetime.date(2026, 11, 30)
CHANNELS = ["Online store", "Marketplace", "Retail", "Wholesale"]
STATUSES = ["Paid", "Pending", "Refunded", "Failed"]
TIERS = ["Platinum", "Gold", "Silver", "Bronze"]

_FIRST = [
    "Ava",
    "Liam",
    "Maya",
    "Noah",
    "Zoe",
    "Ethan",
    "Priya",
    "Lucas",
    "Amara",
    "Diego",
    "Hana",
    "Omar",
    "Sofia",
    "Kenji",
    "Leah",
    "Mateo",
    "Nia",
    "Felix",
    "Isla",
    "Ravi",
    "Chloe",
    "Tomás",
    "Yara",
    "Jonah",
]
_LAST = [
    "Patel",
    "Nguyen",
    "Okafor",
    "Schmidt",
    "Rossi",
    "Kim",
    "Larsen",
    "Haddad",
    "Moreno",
    "Tanaka",
    "Dubois",
    "Mensah",
    "Novak",
    "Silva",
    "Cohen",
    "Ivanova",
    "Walsh",
    "Costa",
    "Fischer",
    "Iyer",
    "Brooks",
    "Reyes",
    "Sato",
    "Ahmed",
]


@dataclasses.dataclass
class Order:
    """An order row."""

    id: str
    customer: str
    date: str
    date_label: str
    channel: str
    status: str
    total: float
    total_label: str


@dataclasses.dataclass
class Customer:
    """A customer card."""

    id: str
    name: str
    initials: str
    email: str
    tier: str
    orders: int
    ltv_label: str
    since: str


def money(value: float, cents: bool = True) -> str:
    """Format a dollar amount.

    Args:
        value: The amount.
        cents: Whether to include cents.

    Returns:
        The formatted amount.
    """
    return f"${value:,.2f}" if cents else f"${value:,.0f}"


def date_label(day: datetime.date) -> str:
    """Format a date for display.

    Args:
        day: The date.

    Returns:
        The label, like "Nov 30, 2026".
    """
    return f"{day:%b} {day.day}, {day.year}"


def make_order(
    number: int,
    customer: str,
    day: datetime.date,
    channel: str,
    status: str,
    total: float,
) -> Order:
    """Build an order with its display labels.

    Args:
        number: The order number.
        customer: The customer name.
        day: The order date.
        channel: The sales channel.
        status: The payment status.
        total: The order total.

    Returns:
        The order.
    """
    return Order(
        id=f"NW-{number}",
        customer=customer,
        date=day.isoformat(),
        date_label=date_label(day),
        channel=channel,
        status=status,
        total=round(total, 2),
        total_label=money(total),
    )


def _names(rng: random.Random) -> list[str]:
    pairs = list(zip(_FIRST, rng.sample(_LAST, len(_LAST)), strict=True))
    return [f"{first} {last}" for first, last in pairs]


def seed_customers() -> list[Customer]:
    """Generate the customer list.

    Returns:
        24 customers, highest lifetime value first.
    """
    rng = random.Random(7)
    customers = []
    for i, name in enumerate(_names(rng)):
        first, last = name.split(" ")
        ltv = rng.lognormvariate(8.2, 0.8)
        tier = (
            "Platinum"
            if ltv > 9000
            else "Gold"
            if ltv > 4500
            else "Silver"
            if ltv > 2000
            else "Bronze"
        )
        since = TODAY - datetime.timedelta(days=rng.randint(60, 1400))
        customers.append(
            Customer(
                id=f"C-{100 + i}",
                name=name,
                initials=f"{first[0]}{last[0]}",
                email=f"{first.lower()}.{last.lower()}@example.com".replace("á", "a"),
                tier=tier,
                orders=max(1, int(ltv / rng.uniform(140, 260))),
                ltv_label=money(ltv, cents=False),
                since=f"{since:%b} {since.year}",
            )
        )
    customers.sort(key=lambda c: -float(c.ltv_label[1:].replace(",", "")))
    return customers


def seed_orders(customers: list[Customer]) -> list[Order]:
    """Generate 50 orders, newest first.

    Args:
        customers: Customers to attribute orders to.

    Returns:
        The orders.
    """
    rng = random.Random(11)
    orders = []
    day = TODAY
    for i in range(50):
        status = rng.choices(STATUSES, weights=[70, 15, 8, 7])[0]
        channel = rng.choices(CHANNELS, weights=[45, 25, 18, 12])[0]
        total = rng.lognormvariate(4.9, 0.6) * (3 if channel == "Wholesale" else 1)
        orders.append(
            make_order(
                1250 - i, rng.choice(customers).name, day, channel, status, total
            )
        )
        if rng.random() < 0.6:
            day -= datetime.timedelta(days=1)
    return orders


def seed_daily(days: int = 180) -> list[dict]:
    """Generate daily store metrics, oldest first.

    Args:
        days: How many days to generate.

    Returns:
        One dict per day with date, label, revenue, orders and refunds.
    """
    rng = random.Random(3)
    rows = []
    for i in range(days):
        day = TODAY - datetime.timedelta(days=days - 1 - i)
        trend = 1 + i / days * 0.35
        weekly = 1 + 0.18 * math.sin(2 * math.pi * day.weekday() / 7)
        orders = max(20, int(rng.gauss(64, 8) * trend * weekly))
        aov = rng.gauss(132, 9) + i * 0.04
        refunds = sum(rng.random() < 0.034 - i * 0.00006 for _ in range(orders))
        rows.append({
            "date": day.isoformat(),
            "label": f"{day:%b} {day.day}",
            "revenue": round(orders * aov, 2),
            "orders": orders,
            "refunds": refunds,
        })
    return rows
