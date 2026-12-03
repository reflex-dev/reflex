"""Deterministic sample data for Northwind Ops."""

import dataclasses
import datetime
import random

TODAY = datetime.date(2026, 12, 3)
CHANNELS = ["Online", "Retail", "Wholesale", "Marketplace"]
STATUSES = ["Paid", "Pending", "Refunded", "Failed"]
TIERS = ["Platinum", "Gold", "Silver"]


@dataclasses.dataclass
class Order:
    """One order."""

    id: str
    customer: str
    date: str
    channel: str
    status: str
    total: float
    total_label: str = ""

    def __post_init__(self):
        """Format the total for display."""
        self.total_label = f"${self.total:,.2f}"


@dataclasses.dataclass
class Customer:
    """One customer."""

    name: str
    initials: str
    email: str
    company: str
    lifetime_value: float
    orders: int
    tier: str
    ltv_label: str = ""

    def __post_init__(self):
        """Format the lifetime value for display."""
        self.ltv_label = f"${self.lifetime_value:,.0f}"


CUSTOMER_NAMES = [
    ("Ava Lindqvist", "Fjord Supply"),
    ("Mateo Alvarez", "Alvarez & Sons"),
    ("Priya Raman", "Saffron Kitchens"),
    ("Jonas Weber", "Weber Handel"),
    ("Chloé Martin", "Maison Martin"),
    ("Kenji Watanabe", "Kitsune Goods"),
    ("Olivia Brooks", "Brookside Market"),
    ("Samuel Okafor", "Lagos Provisions"),
    ("Ingrid Holm", "Nordlys Deli"),
    ("Lucas Moreau", "Moreau Épicerie"),
    ("Hannah Kim", "Seoul Pantry"),
    ("Diego Santos", "Santos Wholesale"),
    ("Freya Nielsen", "Harbor Grocers"),
    ("Omar Haddad", "Cedar Trading"),
    ("Grace Liu", "Jade Garden Co."),
    ("Tomás Ruiz", "Ruiz Mercado"),
]


def _initials(name: str) -> str:
    """Two-letter initials of a name.

    Args:
        name: A full name.

    Returns:
        The first letter of the first and last word.
    """
    parts = name.split()
    return (parts[0][0] + parts[-1][0]).upper()


def _email(name: str, company: str) -> str:
    """A plausible email for a contact.

    Args:
        name: The contact's full name.
        company: The contact's company.

    Returns:
        firstname@company-domain.
    """
    first = name.split()[0].lower().replace("é", "e").replace("á", "a")
    domain = "".join(c for c in company.lower() if c.isalnum() and c.isascii())
    return f"{first}@{domain[:14]}.com"


def seed_orders() -> list[Order]:
    """Fifty orders, newest first.

    Returns:
        The orders.
    """
    rng = random.Random(42)
    orders = []
    for i in range(50):
        day = TODAY - datetime.timedelta(days=i * 11 // 10 + rng.randint(0, 1))
        name = rng.choice(CUSTOMER_NAMES)[0]
        status = rng.choices(STATUSES, weights=[70, 15, 8, 7])[0]
        orders.append(
            Order(
                id=f"NW-{1250 - i}",
                customer=name,
                date=day.isoformat(),
                channel=rng.choices(CHANNELS, weights=[45, 25, 18, 12])[0],
                status=status,
                total=round(rng.uniform(42, 1850), 2),
            )
        )
    return orders


def seed_customers() -> list[Customer]:
    """The customers.

    Returns:
        One customer per contact, with a tier from their lifetime value.
    """
    rng = random.Random(7)
    customers = []
    for name, company in CUSTOMER_NAMES:
        ltv = round(rng.uniform(1_800, 64_000), 2)
        tier = "Platinum" if ltv > 40_000 else "Gold" if ltv > 15_000 else "Silver"
        customers.append(
            Customer(
                name=name,
                initials=_initials(name),
                email=_email(name, company),
                company=company,
                lifetime_value=ltv,
                orders=int(ltv // rng.uniform(380, 620)),
                tier=tier,
            )
        )
    return sorted(customers, key=lambda c: -c.lifetime_value)


def seed_revenue() -> list[dict[str, str | int]]:
    """Ninety days of daily revenue, with last period's for comparison.

    Returns:
        One point per day, oldest first.
    """
    rng = random.Random(3)
    points = []
    for i in range(90):
        day = TODAY - datetime.timedelta(days=89 - i)
        weekly = 1.18 if day.weekday() in (4, 5) else 0.94 if day.weekday() == 6 else 1
        base = 13_400 + i * 52
        points.append({
            "date": day.strftime("%b %d"),
            "revenue": int(base * weekly * rng.uniform(0.86, 1.14)),
            "previous": int((base - 2_300) * rng.uniform(0.85, 1.12)),
        })
    return points


def seed_kpi_trends() -> dict[str, list[dict[str, float]]]:
    """Twelve weekly points per KPI, for the sparklines.

    Returns:
        The points of each KPI, by key.
    """
    rng = random.Random(11)
    trends = {}
    for key, start, step, noise in (
        ("revenue", 88.0, 1.6, 4.0),
        ("orders", 410.0, 6.0, 18.0),
        ("aov", 214.0, 1.1, 5.0),
        ("refund", 3.6, -0.06, 0.25),
    ):
        trends[key] = [
            {"v": round(start + step * i + rng.uniform(-noise, noise), 2)}
            for i in range(12)
        ]
    return trends


CHANNEL_REVENUE = [
    {"channel": "Online", "current": 182_400, "previous": 161_900},
    {"channel": "Retail", "current": 104_250, "previous": 109_800},
    {"channel": "Wholesale", "current": 86_900, "previous": 71_300},
    {"channel": "Marketplace", "current": 41_700, "previous": 36_200},
]
