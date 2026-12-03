"""Seed data for Northwind Ops: deterministic, generated once at import."""

import dataclasses
import datetime
import math
import random

TODAY = datetime.date(2026, 12, 3)
CHANNELS = ["Online store", "Marketplace", "Retail", "Wholesale"]
STATUSES = ["Paid", "Pending", "Refunded", "Failed"]
TIERS = ["Platinum", "Gold", "Silver", "Bronze"]


@dataclasses.dataclass
class Order:
    """One order as the table shows it."""

    id: str
    customer: str
    initials: str
    email: str
    date: str
    channel: str
    status: str
    total: float


@dataclasses.dataclass
class Customer:
    """One customer card."""

    name: str
    email: str
    initials: str
    location: str
    orders: int
    lifetime_value: float
    tier: str


CUSTOMER_SEED = [
    ("Ava Thompson", "Portland, OR"),
    ("Liam Chen", "Austin, TX"),
    ("Sofia Garcia", "Miami, FL"),
    ("Noah Patel", "Chicago, IL"),
    ("Mia Johansson", "Seattle, WA"),
    ("Ethan Brooks", "Denver, CO"),
    ("Isabella Rossi", "Boston, MA"),
    ("Lucas Martin", "Atlanta, GA"),
    ("Amara Okafor", "Brooklyn, NY"),
    ("Kenji Watanabe", "San Jose, CA"),
    ("Chloe Dubois", "New Orleans, LA"),
    ("Mateo Silva", "Phoenix, AZ"),
    ("Priya Nair", "Raleigh, NC"),
    ("Oliver Wright", "Minneapolis, MN"),
    ("Zara Ahmed", "Columbus, OH"),
    ("Henry Kim", "San Diego, CA"),
]


def _email(name: str) -> str:
    first, last = name.lower().split()
    return f"{first}.{last}@example.com"


def initials_of(name: str) -> str:
    parts = name.split()
    return (parts[0][0] + parts[-1][0]).upper() if len(parts) > 1 else name[:2].upper()


def _orders() -> list[Order]:
    rng = random.Random(7)
    orders = []
    for i in range(52):
        name, _ = rng.choice(CUSTOMER_SEED)
        day = TODAY - datetime.timedelta(days=i // 2, hours=0)
        status = rng.choices(STATUSES, weights=[70, 15, 8, 7])[0]
        orders.append(
            Order(
                id=f"NW-{2400 - i}",
                customer=name,
                initials=initials_of(name),
                email=_email(name),
                date=day.isoformat(),
                channel=rng.choices(CHANNELS, weights=[45, 25, 20, 10])[0],
                status=status,
                total=round(rng.uniform(24, 980), 2),
            )
        )
    return orders


def _customers(orders: list[Order]) -> list[Customer]:
    rng = random.Random(11)
    customers = []
    for name, location in CUSTOMER_SEED:
        mine = [o for o in orders if o.customer == name]
        value = round(sum(o.total for o in mine) + rng.uniform(400, 9000), 2)
        tier = (
            "Platinum"
            if value > 8000
            else "Gold"
            if value > 5000
            else "Silver"
            if value > 2500
            else "Bronze"
        )
        customers.append(
            Customer(
                name=name,
                email=_email(name),
                initials=initials_of(name),
                location=location,
                orders=len(mine) + rng.randint(2, 30),
                lifetime_value=value,
                tier=tier,
            )
        )
    return sorted(customers, key=lambda c: -c.lifetime_value)


def _revenue(days: int = 180) -> list[dict]:
    """Daily revenue with a weekly rhythm and a gentle upward trend.

    Args:
        days: How many days of history to generate.

    Returns:
        A row per day, oldest first, with ``date``, ``label``, ``revenue`` and ``orders``.
    """
    rng = random.Random(3)
    rows = []
    for i in range(days):
        day = TODAY - datetime.timedelta(days=days - 1 - i)
        base = (
            9000
            + i * 28
            + 1800 * math.sin(i / 6.5)
            + (1400 if day.weekday() >= 5 else 0)
        )
        revenue = round(base * rng.uniform(0.85, 1.15))
        rows.append({
            "date": day.isoformat(),
            "label": day.strftime("%b %-d"),
            "revenue": revenue,
            "orders": round(revenue / rng.uniform(70, 82)),
            "refunds": round(rng.uniform(0.8, 3.4), 2),
        })
    return rows


ORDERS = _orders()
CUSTOMERS = _customers(ORDERS)
REVENUE = _revenue()
CHANNEL_COLORS = {
    "Online store": "indigo",
    "Marketplace": "cyan",
    "Retail": "amber",
    "Wholesale": "pink",
}
CHANNEL_MIX = [
    {"channel": "Online store", "orders": 1284},
    {"channel": "Marketplace", "orders": 742},
    {"channel": "Retail", "orders": 516},
    {"channel": "Wholesale", "orders": 198},
]
