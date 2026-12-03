"""Seeded sample data for the Northwind Ops dashboard."""

import dataclasses
import datetime
import random

TODAY = datetime.date(2026, 12, 3)
CHANNELS = ["Web", "Mobile", "Marketplace", "Retail"]
STATUSES = ["Paid", "Pending", "Refunded", "Failed"]
TIERS = ["Platinum", "Gold", "Silver", "Bronze"]

FIRST = [
    "Ava", "Liam", "Maya", "Noah", "Zara", "Omar", "Ines", "Kenji", "Priya",
    "Lucas", "Amara", "Felix", "Sofia", "Mateo", "Hana", "Elias", "Nora", "Yusuf",
]  # fmt: skip
LAST = [
    "Chen", "Okafor", "Lindqvist", "Patel", "Moreau", "Haddad", "Silva",
    "Tanaka", "Novak", "Brennan", "Adeyemi", "Kowalski", "Rossi", "Larsen",
]  # fmt: skip


@dataclasses.dataclass
class Order:
    """One order row."""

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
    """One customer card."""

    name: str
    initials: str
    email: str
    tier: str
    ltv: float
    ltv_label: str
    orders: int


def money(value: float) -> str:
    """Format a number as dollars.

    Args:
        value: The amount.

    Returns:
        The formatted amount.
    """
    return f"${value:,.2f}"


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
        date_label=day.strftime("%b %-d, %Y"),
        channel=channel,
        status=status,
        total=round(total, 2),
        total_label=money(total),
    )


def seed() -> tuple[list[Order], list[Customer], list[dict]]:
    """Generate the seeded orders, customers and daily metrics.

    Returns:
        The orders (newest first), the customers and 180 days of metrics.
    """
    rng = random.Random(42)
    names = sorted({f"{rng.choice(FIRST)} {rng.choice(LAST)}" for _ in range(40)})[:18]
    orders = [
        make_order(
            1052 - i,
            rng.choice(names),
            TODAY - datetime.timedelta(days=i // 2 + rng.randint(0, 1)),
            rng.choices(CHANNELS, weights=[5, 3, 2, 1])[0],
            rng.choices(STATUSES, weights=[12, 3, 1, 1])[0],
            rng.uniform(24, 980),
        )
        for i in range(52)
    ]
    orders.sort(key=lambda o: (o.date, o.id), reverse=True)

    customers = []
    for name in names:
        theirs = [o for o in orders if o.customer == name]
        ltv = sum(o.total for o in theirs) + rng.uniform(400, 9000)
        tier = (
            "Platinum"
            if ltv > 7000
            else "Gold"
            if ltv > 4500
            else "Silver"
            if ltv > 2500
            else "Bronze"
        )
        first, last = name.split(" ")
        customers.append(
            Customer(
                name=name,
                initials=first[0] + last[0],
                email=f"{first.lower()}.{last.lower()}@example.com",
                tier=tier,
                ltv=round(ltv, 2),
                ltv_label=money(ltv),
                orders=len(theirs) + rng.randint(2, 30),
            )
        )
    customers.sort(key=lambda c: c.ltv, reverse=True)

    days = []
    for i in range(180):
        day = TODAY - datetime.timedelta(days=179 - i)
        trend = 1 + i / 260
        weekly = 1.12 if day.weekday() >= 5 else 1.0
        count = int(rng.gauss(64, 7) * trend * weekly)
        aov = rng.gauss(118, 6) + i * 0.03
        days.append({
            "date": day.strftime("%b %-d"),
            "orders": count,
            "revenue": round(count * aov, 2),
            "refunds": max(0, int(rng.gauss(count * (0.034 - i * 0.00004), 1))),
        })
    return orders, customers, days
