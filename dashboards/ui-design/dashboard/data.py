"""Seeded sample data for Northwind Ops."""

import datetime
import math
import random

TODAY = datetime.date(2026, 12, 3)
CHANNELS = ["Web", "Mobile", "Retail", "Wholesale"]
STATUSES = ["Paid", "Pending", "Refunded", "Failed"]
TIERS = ["Gold", "Silver", "Bronze"]

_FIRST = [
    "Ada",
    "Bram",
    "Chiara",
    "Dmitri",
    "Elif",
    "Farah",
    "Gustav",
    "Hana",
    "Ines",
    "Jonas",
    "Kaito",
    "Lena",
    "Mateo",
    "Nadia",
    "Oskar",
    "Priya",
    "Quinn",
    "Rosa",
    "Sven",
    "Tomas",
    "Uma",
    "Viktor",
    "Wen",
    "Yara",
]
_LAST = [
    "Albers",
    "Brandt",
    "Costa",
    "Dahl",
    "Eriksen",
    "Ferreira",
    "Gallo",
    "Hart",
    "Ivanova",
    "Jensen",
    "Kowalski",
    "Lund",
    "Moreau",
    "Novak",
    "Okafor",
    "Petrov",
    "Quist",
    "Romano",
    "Sato",
    "Tanaka",
    "Ueda",
    "Varga",
    "Weber",
    "Young",
]


def _customers(rng: random.Random) -> list[dict]:
    """Make the customer list.

    Args:
        rng: The seeded random generator.

    Returns:
        24 customers with a tier derived from their lifetime value.
    """
    customers = []
    for index, first in enumerate(_FIRST):
        last = _LAST[(index * 7 + 3) % len(_LAST)]
        ltv = round(rng.uniform(800, 42000), 2)
        tier = "Gold" if ltv > 24000 else "Silver" if ltv > 13000 else "Bronze"
        customers.append({
            "id": f"C-{1001 + index}",
            "name": f"{first} {last}",
            "initials": f"{first[0]}{last[0]}",
            "email": f"{first.lower()}.{last.lower()}@example.com",
            "ltv": ltv,
            "ltv_label": f"${ltv:,.0f}",
            "tier": tier,
            "orders": rng.randint(2, 60),
        })
    return customers


def _orders(rng: random.Random, customers: list[dict]) -> list[dict]:
    """Make 52 orders over the last 60 days, newest first.

    Args:
        rng: The seeded random generator.
        customers: The customers to place them for.

    Returns:
        The orders.
    """
    orders = []
    for index in range(52):
        date = TODAY - datetime.timedelta(days=index * 60 // 52)
        total = round(rng.uniform(24, 1800), 2)
        orders.append({
            "id": f"NW-{4852 - index}",
            "customer": rng.choice(customers)["name"],
            "date": date.isoformat(),
            "channel": rng.choice(CHANNELS),
            "status": rng.choices(STATUSES, weights=[58, 18, 12, 12])[0],
            "total": total,
        })
    return orders


def _revenue(rng: random.Random) -> list[dict]:
    """Make 90 days of daily revenue with a gentle trend and weekly rhythm.

    Args:
        rng: The seeded random generator.

    Returns:
        One point a day, oldest first.
    """
    points = []
    for offset in range(89, -1, -1):
        day = TODAY - datetime.timedelta(days=offset)
        base = 14000 + (89 - offset) * 55
        weekly = 2200 * math.sin(day.toordinal() / 7 * 2 * math.pi)
        value = round(base + weekly + rng.uniform(-1500, 1500))
        points.append({
            "date": day.strftime("%b %d"),
            "revenue": value,
            "previous": round(value * rng.uniform(0.78, 0.95)),
        })
    return points


_RNG = random.Random(7)
CUSTOMERS = _customers(_RNG)
ORDERS = _orders(_RNG, CUSTOMERS)
REVENUE = _revenue(_RNG)
CHANNEL_SPLIT = [
    {"channel": "Web", "orders": 1284},
    {"channel": "Mobile", "orders": 932},
    {"channel": "Retail", "orders": 511},
    {"channel": "Wholesale", "orders": 207},
]


def _trend(rng: random.Random, start: float, drift: float) -> list[dict]:
    """Make a 12-point sparkline.

    Args:
        rng: The seeded random generator.
        start: The first value.
        drift: The change per step.

    Returns:
        The points.
    """
    return [
        {
            "i": i,
            "v": round(start + drift * i + rng.uniform(-1, 1) * abs(start) * 0.04, 2),
        }
        for i in range(12)
    ]


KPIS = [
    {
        "label": "Revenue",
        "value": "$1.42M",
        "change": "+12.4%",
        "up": True,
        "good": True,
        "trend": _trend(_RNG, 100, 3),
    },
    {
        "label": "Orders",
        "value": "2,934",
        "change": "+8.1%",
        "up": True,
        "good": True,
        "trend": _trend(_RNG, 220, 4),
    },
    {
        "label": "Average order value",
        "value": "$484.10",
        "change": "+3.9%",
        "up": True,
        "good": True,
        "trend": _trend(_RNG, 460, 2),
    },
    {
        "label": "Refund rate",
        "value": "2.7%",
        "change": "-0.6 pts",
        "up": False,
        "good": True,
        "trend": _trend(_RNG, 3.4, -0.06),
    },
]
