"""Seeded sample data: orders, customers and the daily revenue series."""

import dataclasses
import datetime
import random

TODAY = datetime.date(2026, 12, 3)
STATUSES = ["Paid", "Pending", "Refunded", "Failed"]
CHANNELS = ["Online store", "Marketplace", "Retail", "Wholesale"]
TIERS = ["Gold", "Silver", "Bronze"]

STATUS_COLORS = {
    "Paid": "grass",
    "Pending": "amber",
    "Refunded": "gray",
    "Failed": "red",
}
TIER_COLORS = {"Gold": "amber", "Silver": "gray", "Bronze": "orange"}

_NAMES = [
    "Ava Thompson",
    "Liam Carter",
    "Noah Patel",
    "Mia Rossi",
    "Ethan Nguyen",
    "Sofia Garcia",
    "Lucas Müller",
    "Isla Bennett",
    "Mateo Silva",
    "Zara Ahmed",
    "Oliver Kim",
    "Chloe Dubois",
    "Henry Walsh",
    "Amara Okafor",
    "Leo Novak",
    "Grace Lin",
    "Jonas Berg",
    "Nina Kowalski",
    "Samuel Reyes",
    "Hana Sato",
]


# The statuses of the newest orders, so the overview shows each of them.
_LATEST_STATUSES = ["Paid", "Pending", "Paid", "Refunded", "Failed"]


@dataclasses.dataclass
class Order:
    """One order of the store."""

    id: str
    customer: str
    date: str
    channel: str
    status: str
    total: float
    initials: str = ""
    total_label: str = ""

    def __post_init__(self):
        """Derive the initials of the customer and the formatted total."""
        self.initials = _initials(self.customer)
        self.total_label = f"${self.total:,.2f}"


@dataclasses.dataclass
class Customer:
    """One customer and what they have spent."""

    name: str
    email: str
    initials: str
    lifetime_value: float
    orders: int
    tier: str
    city: str
    value_label: str = ""

    def __post_init__(self):
        """Format the lifetime value."""
        self.value_label = f"${self.lifetime_value:,.0f}"


def _initials(name: str) -> str:
    """Return the initials of a name.

    Args:
        name: The full name.

    Returns:
        Its first two initials.
    """
    return "".join(part[0] for part in name.split()[:2]).upper()


def seed_orders(count: int = 50) -> list[Order]:
    """Create the sample orders, newest first.

    Args:
        count: How many orders to create.

    Returns:
        The orders.
    """
    rng = random.Random(7)
    orders = []
    for i in range(count):
        day = TODAY - datetime.timedelta(days=i // 2, hours=rng.randint(0, 11))
        orders.append(
            Order(
                id=f"NW-{1050 - i}",
                customer=rng.choice(_NAMES),
                date=day.isoformat(),
                channel=rng.choice(CHANNELS),
                status=_LATEST_STATUSES[i]
                if i < len(_LATEST_STATUSES)
                else rng.choices(STATUSES, weights=[70, 15, 8, 7])[0],
                total=round(rng.uniform(24, 890), 2),
            )
        )
    return orders


def seed_customers() -> list[Customer]:
    """Create the sample customers.

    Returns:
        The customers, highest lifetime value first.
    """
    rng = random.Random(11)
    cities = ["Berlin", "Lisbon", "Austin", "Toronto", "Osaka", "Lagos", "Oslo", "Lima"]
    customers = []
    for name in _NAMES:
        value = round(rng.uniform(300, 24000), 2)
        tier = "Gold" if value > 12000 else "Silver" if value > 4000 else "Bronze"
        customers.append(
            Customer(
                name=name,
                email=name.lower().replace(" ", ".").replace("ü", "u") + "@example.com",
                initials=_initials(name),
                lifetime_value=value,
                orders=rng.randint(2, 60),
                tier=tier,
                city=rng.choice(cities),
            )
        )
    return sorted(customers, key=lambda c: -c.lifetime_value)


def seed_revenue(days: int = 90) -> list[dict[str, str | int]]:
    """Create the daily revenue of the last days, oldest first.

    Args:
        days: How many days of revenue.

    Returns:
        One point per day, with its label and its revenue.
    """
    rng = random.Random(3)
    points = []
    for i in range(days):
        day = TODAY - datetime.timedelta(days=days - 1 - i)
        trend = 3800 + i * 22
        weekly = 650 if day.weekday() >= 5 else 0
        points.append({
            "date": day.strftime("%b %d"),
            "revenue": int(trend + weekly + rng.uniform(-700, 700)),
        })
    return points


CHANNEL_SPLIT = [
    {"channel": "Online", "orders": 1284},
    {"channel": "Marketplace", "orders": 846},
    {"channel": "Retail", "orders": 512},
    {"channel": "Wholesale", "orders": 207},
]


def sparkline(seed: int, rising: bool) -> list[dict[str, int]]:
    """Create a short trend for a KPI card.

    Args:
        seed: The seed of its noise.
        rising: Whether it trends up.

    Returns:
        Twelve points.
    """
    rng = random.Random(seed)
    step = 4 if rising else -4
    return [{"v": 50 + i * step + rng.randint(-8, 8)} for i in range(12)]
