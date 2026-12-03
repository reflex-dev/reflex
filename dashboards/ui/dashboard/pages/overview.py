"""The overview page: KPIs, revenue, channels and recent orders."""

import reflex as rx
from dashboard.components import card_header, status_badge
from dashboard.data import CHANNEL_COLORS, CHANNEL_MIX, REVENUE
from dashboard.layout import CARD_SIZE, layout, page_header
from dashboard.state import OrdersState, OverviewState

tokens = rx.ui.tokens
TRUNCATE = {"overflow": "hidden", "text_overflow": "ellipsis", "white_space": "nowrap"}


def _kpis() -> list[dict]:
    """The four KPIs: the last 30 days against the 30 before.

    Returns:
        A dict per KPI with its label, value, change, trend and whether up is good.
    """
    now, before = REVENUE[-30:], REVENUE[-60:-30]

    def totals(rows: list[dict]) -> dict[str, float]:
        revenue = sum(r["revenue"] for r in rows)
        orders = sum(r["orders"] for r in rows)
        refunds = sum(r["refunds"] for r in rows) / len(rows)
        return {
            "revenue": revenue,
            "orders": orders,
            "aov": revenue / orders,
            "refunds": refunds,
        }

    a, b = totals(now), totals(before)
    trend = REVENUE[-14:]
    spec = [
        ("Revenue", "revenue", f"${a['revenue'] / 1000:,.1f}k", "dollar-sign", True,
         [r["revenue"] for r in trend]),
        ("Orders", "orders", f"{a['orders']:,}", "shopping-bag", True,
         [r["orders"] for r in trend]),
        ("Average order value", "aov", f"${a['aov']:,.2f}", "receipt", True,
         [r["revenue"] / r["orders"] for r in trend]),
        ("Refund rate", "refunds", f"{a['refunds']:.2f}%", "rotate-ccw", False,
         [r["refunds"] for r in trend]),
    ]  # fmt: skip
    return [
        {
            "label": label,
            "value": value,
            "icon": icon,
            "change": (a[key] - b[key]) / b[key] * 100,
            "up_is_good": up_is_good,
            "trend": [{"i": i, "v": round(v, 2)} for i, v in enumerate(series)],
        }
        for label, key, value, icon, up_is_good, series in spec
    ]


def kpi_card(kpi: dict) -> rx.Component:
    """One KPI card.

    Args:
        kpi: The KPI, from ``_kpis``.

    Returns:
        The card.
    """
    up = kpi["change"] >= 0
    good = up == kpi["up_is_good"]
    color = "green" if good else "red"
    return rx.ui.card(
        rx.ui.flex(
            rx.ui.flex(
                rx.ui.text(
                    kpi["label"], size="2", weight="medium", color_scheme="gray"
                ),
                rx.ui.center(
                    rx.icon(kpi["icon"], size=16),
                    style={
                        "width": "28px",
                        "height": "28px",
                        "border_radius": tokens.radius[2],
                        "background_color": tokens.accent.a[3],
                        "color": tokens.accent[11],
                    },
                ),
                justify="between",
                align="center",
            ),
            rx.ui.flex(
                rx.ui.text(
                    kpi["value"],
                    size="7",
                    weight="bold",
                    style={"letter_spacing": "-0.02em"},
                ),
                rx.ui.badge(
                    rx.icon("trending-up" if up else "trending-down", size=12),
                    f"{kpi['change']:+.1f}%",
                    color_scheme=color,
                    variant="soft",
                    radius="full",
                    aria_label=f"{'Up' if up else 'Down'} {abs(kpi['change']):.1f}% versus last period",
                ),
                align="center",
                spacing="2",
                wrap="wrap",
            ),
            rx.ui.flex(
                rx.ui.text("vs. previous 30 days", size="1", color_scheme="gray"),
                rx.el.div(
                    rx.recharts.area_chart(
                        rx.recharts.area(
                            data_key="v",
                            stroke=rx.color(color, 9),
                            fill=rx.color(color, 9),
                            custom_attrs={"fillOpacity": 0.15},
                            stroke_width=2,
                            dot=False,
                            is_animation_active=False,
                        ),
                        data=kpi["trend"],
                        margin={"top": 2, "right": 0, "bottom": 2, "left": 0},
                        width="100%",
                        height=36,
                    ),
                    aria_hidden="true",
                    style={"width": "96px", "flex_shrink": "0"},
                ),
                justify="between",
                align="end",
                spacing="3",
            ),
            direction="column",
            spacing="3",
        ),
        size="2",
    )


def revenue_card() -> rx.Component:
    """The revenue chart with its range control.

    Returns:
        The card.
    """
    return rx.ui.card(
        rx.ui.flex(
            rx.ui.flex(
                rx.ui.flex(
                    rx.ui.heading("Revenue", as_="h2", size="4"),
                    rx.ui.flex(
                        rx.ui.text(OverviewState.range_total, size="6", weight="bold"),
                        rx.ui.text(
                            OverviewState.range_change,
                            " vs. previous period",
                            size="2",
                            color_scheme="gray",
                        ),
                        align="baseline",
                        spacing="2",
                        wrap="wrap",
                    ),
                    direction="column",
                    spacing="1",
                ),
                rx.ui.segmented_control.root(
                    rx.ui.segmented_control.item("7 days", value="7"),
                    rx.ui.segmented_control.item("30 days", value="30"),
                    rx.ui.segmented_control.item("90 days", value="90"),
                    value=OverviewState.range,
                    on_change=OverviewState.set_range,
                    size="1",
                    aria_label="Revenue range",
                ),
                justify="between",
                align="start",
                spacing="3",
                wrap="wrap",
            ),
            rx.recharts.area_chart(
                rx.el.svg.defs(
                    rx.el.svg.linear_gradient(
                        rx.el.svg.stop(
                            stop_color=tokens.accent[9], offset="5%", stop_opacity=0.35
                        ),
                        rx.el.svg.stop(
                            stop_color=tokens.accent[9], offset="95%", stop_opacity=0
                        ),
                        x1=0,
                        x2=0,
                        y1=0,
                        y2=1,
                        id="revenueFill",
                    ),
                ),
                rx.recharts.cartesian_grid(vertical=False, stroke=tokens.gray.a[4]),
                rx.recharts.area(
                    data_key="revenue",
                    name="Revenue",
                    stroke=tokens.accent[9],
                    stroke_width=2,
                    fill="url(#revenueFill)",
                    type_="monotone",
                    unit=" USD",
                ),
                rx.recharts.x_axis(
                    data_key="label",
                    tick_line=False,
                    axis_line=False,
                    min_tick_gap=24,
                    tick={"fill": tokens.gray[10], "fontSize": 12},
                ),
                rx.recharts.y_axis(
                    tick_line=False,
                    axis_line=False,
                    width=44,
                    tick={"fill": tokens.gray[10], "fontSize": 12},
                    tick_formatter=rx.vars.FunctionStringVar.create(
                        "(v) => `$${Math.round(v / 1000)}k`"
                    ),
                ),
                rx.recharts.graphing_tooltip(
                    cursor={"stroke": tokens.gray.a[6]},
                    content_style={
                        "background": tokens.color.panel_solid,
                        "border": f"1px solid {tokens.gray.a[5]}",
                        "borderRadius": "8px",
                        "boxShadow": tokens.shadow[3],
                    },
                    label_style={"color": tokens.gray[12], "fontWeight": 600},
                    item_style={"color": tokens.gray[11]},
                ),
                data=OverviewState.revenue_series,
                margin={"top": 8, "right": 8, "bottom": 0, "left": 0},
                width="100%",
                height=280,
            ),
            direction="column",
            spacing="4",
        ),
        size=CARD_SIZE,
        style={"@media (min-width: 1024px)": {"grid_column": "span 2"}},
    )


def channel_card() -> rx.Component:
    """The orders by channel.

    Returns:
        The card.
    """
    total = sum(row["orders"] for row in CHANNEL_MIX)
    return rx.ui.card(
        rx.ui.flex(
            card_header("Orders by channel", "Last 30 days"),
            rx.recharts.bar_chart(
                rx.recharts.bar(
                    *[
                        rx.recharts.cell(
                            fill=tokens.scale(CHANNEL_COLORS[row["channel"]])[9]
                        )
                        for row in CHANNEL_MIX
                    ],
                    data_key="orders",
                    name="Orders",
                    radius=[0, 6, 6, 0],
                    bar_size=22,
                ),
                rx.recharts.x_axis(type_="number", hide=True),
                rx.recharts.y_axis(
                    data_key="channel",
                    type_="category",
                    width=96,
                    tick_line=False,
                    axis_line=False,
                    tick={"fill": tokens.gray[11], "fontSize": 12},
                ),
                rx.recharts.graphing_tooltip(
                    cursor={"fill": tokens.gray.a[3]},
                    content_style={
                        "background": tokens.color.panel_solid,
                        "border": f"1px solid {tokens.gray.a[5]}",
                        "borderRadius": "8px",
                    },
                    label_style={"color": tokens.gray[12], "fontWeight": 600},
                    item_style={"color": tokens.gray[11]},
                ),
                data=CHANNEL_MIX,
                layout="vertical",
                margin={"top": 0, "right": 8, "bottom": 0, "left": 0},
                width="100%",
                height=200,
            ),
            rx.ui.flex(
                *[
                    rx.ui.flex(
                        rx.ui.box(
                            style={
                                "width": "10px",
                                "height": "10px",
                                "border_radius": "3px",
                                "background_color": tokens.scale(
                                    CHANNEL_COLORS[row["channel"]]
                                )[9],
                            },
                        ),
                        rx.ui.text(row["channel"], size="2", style={"flex": "1"}),
                        rx.ui.text(
                            f"{row['orders'] / total:.0%}", size="2", weight="medium"
                        ),
                        align="center",
                        spacing="2",
                    )
                    for row in CHANNEL_MIX
                ],
                direction="column",
                spacing="2",
            ),
            direction="column",
            spacing="4",
        ),
        size=CARD_SIZE,
    )


def recent_orders_card() -> rx.Component:
    """The five latest orders.

    Returns:
        The card.
    """
    return rx.ui.card(
        rx.ui.flex(
            card_header(
                "Recent orders",
                "The five latest orders",
                rx.ui.link("View all", href="/orders", size="2", weight="medium"),
            ),
            rx.el.ul(
                rx.foreach(
                    OrdersState.recent,
                    lambda order: rx.el.li(
                        rx.ui.avatar(
                            fallback=order.initials,
                            size="2",
                            radius="full",
                            variant="soft",
                        ),
                        rx.ui.flex(
                            rx.ui.text(
                                order.customer,
                                size="2",
                                weight="medium",
                                style=TRUNCATE,
                            ),
                            rx.ui.text(
                                order.id,
                                " · ",
                                order.channel,
                                size="1",
                                color_scheme="gray",
                            ),
                            direction="column",
                            style={"flex": "1", "min_width": "0"},
                        ),
                        rx.ui.flex(
                            rx.ui.text(
                                f"${order.total:,.2f}",
                                size="2",
                                weight="medium",
                                style={"font_variant_numeric": "tabular-nums"},
                            ),
                            status_badge(order.status),
                            direction="column",
                            align="end",
                            spacing="1",
                        ),
                        style={
                            "display": "flex",
                            "align_items": "center",
                            "gap": tokens.space[3],
                            "padding": f"{tokens.space[3]} 0",
                            "border_top": f"1px solid {tokens.gray.a[4]}",
                        },
                    ),
                ),
                style={"list_style": "none", "margin": "0", "padding": "0"},
            ),
            direction="column",
            spacing="2",
        ),
        size=CARD_SIZE,
    )


@rx.page(route="/", title="Overview · Northwind Ops")
def overview() -> rx.Component:
    """The overview page.

    Returns:
        The page.
    """
    return layout(
        "/",
        page_header("Overview", "How the store is doing over the last 30 days."),
        rx.ui.grid(
            *[kpi_card(kpi) for kpi in _kpis()],
            columns=rx.breakpoints(initial="1", xs="2", md="4"),
            spacing="4",
        ),
        rx.ui.grid(
            revenue_card(),
            channel_card(),
            columns=rx.breakpoints(initial="1", md="3"),
            spacing="4",
        ),
        recent_orders_card(),
    )
