"""The overview page: KPIs, revenue, channels and the latest orders."""

import reflex as rx
from dashboard import data
from dashboard.layout import page
from dashboard.state import OrdersState, OverviewState

tokens = rx.ui.tokens

KPIS = [
    ("Revenue", "$148,920", "+12.4%", True, True, 1),
    ("Orders", "2,849", "+8.1%", True, True, 2),
    ("Average order value", "$52.27", "+3.9%", True, True, 3),
    ("Refund rate", "2.3%", "+0.4 pt", True, False, 4),
]

CHART_TOOLTIP = {
    "background_color": tokens.color.panel_solid,
    "border": f"1px solid {tokens.gray.a[6]}",
    "border_radius": tokens.radius[3],
    "box_shadow": tokens.shadow[3],
    "font_size": "13px",
}


def status_badge(status: rx.Var | str) -> rx.Component:
    """A badge colored by the status of an order.

    Args:
        status: The status.

    Returns:
        The badge.
    """
    return rx.ui.badge(
        status,
        color_scheme=rx.match(
            status,
            *((name, color) for name, color in data.STATUS_COLORS.items()),
            "gray",
        ),
        variant="soft",
        radius="full",
    )


def kpi_card(
    label: str, value: str, change: str, up: bool, good: bool, seed: int
) -> rx.Component:
    """A card with one key figure, its change and its trend.

    Args:
        label: What the figure is.
        value: The figure.
        change: Its change versus the last period.
        up: Whether it went up.
        good: Whether the change is good news.
        seed: The seed of the trend.

    Returns:
        The card.
    """
    color = "grass" if good else "red"
    stroke = tokens.scale(color)[9]
    return rx.ui.card(
        rx.ui.flex(
            rx.ui.flex(
                rx.ui.text(label, size="2", color_scheme="gray", weight="medium"),
                rx.ui.badge(
                    rx.icon("trending-up" if up else "trending-down", size=12),
                    change,
                    color_scheme=color,
                    variant="soft",
                    aria_label=f"{'Up' if up else 'Down'} {change} versus last period",
                ),
                justify="between",
                align="center",
            ),
            rx.ui.flex(
                rx.ui.text(value, size="7", weight="bold", as_="div"),
                rx.ui.box(
                    rx.recharts.line_chart(
                        rx.recharts.line(
                            data_key="v",
                            stroke=stroke,
                            stroke_width=2,
                            dot=False,
                            is_animation_active=False,
                            type_="monotone",
                        ),
                        data=data.sparkline(seed, up),
                        width="100%",
                        height=40,
                        margin={"top": 4, "right": 0, "bottom": 4, "left": 0},
                    ),
                    aria_hidden="true",
                    style={"width": "96px", "flex_shrink": "0"},
                ),
                justify="between",
                align="end",
                spacing="3",
            ),
            rx.ui.text("vs. previous 30 days", size="1", color_scheme="gray"),
            direction="column",
            spacing="2",
        ),
        size="2",
    )


def card_header(title: str, subtitle: rx.Var | str, *extra: rx.Component):
    """The heading row of a card.

    Args:
        title: The heading.
        subtitle: The line under it.
        *extra: Controls on the right.

    Returns:
        The header row.
    """
    return rx.ui.flex(
        rx.ui.box(
            rx.ui.heading(title, size="3", as_="h2"),
            rx.ui.text(subtitle, size="2", color_scheme="gray", as_="p"),
        ),
        *extra,
        justify="between",
        align="start",
        wrap="wrap",
        spacing="3",
    )


def revenue_card() -> rx.Component:
    """The revenue chart and its range control.

    Returns:
        The card.
    """
    return rx.ui.card(
        rx.ui.flex(
            card_header(
                "Revenue",
                rx.Var.create("Total ") + OverviewState.range_total,
                rx.ui.segmented_control.root(
                    rx.ui.segmented_control.item("7 days", value="7"),
                    rx.ui.segmented_control.item("30 days", value="30"),
                    rx.ui.segmented_control.item("90 days", value="90"),
                    value=OverviewState.days,
                    on_change=OverviewState.set_range,
                    size="1",
                    aria_label="Revenue range",
                ),
            ),
            rx.recharts.area_chart(
                rx.el.defs(
                    rx.el.linear_gradient(
                        rx.el.stop(
                            offset="0%", stop_color=tokens.accent[9], stop_opacity=0.35
                        ),
                        rx.el.stop(
                            offset="100%", stop_color=tokens.accent[9], stop_opacity=0
                        ),
                        id="revenueFill",
                        x1="0",
                        y1="0",
                        x2="0",
                        y2="1",
                    ),
                ),
                rx.recharts.cartesian_grid(
                    vertical=False, stroke=tokens.gray.a[5], stroke_dasharray="3 3"
                ),
                rx.recharts.x_axis(
                    data_key="date",
                    tick_line=False,
                    axis_line=False,
                    min_tick_gap=24,
                    tick={"fill": tokens.gray[11], "fontSize": 12},
                ),
                rx.recharts.y_axis(
                    tick_line=False,
                    axis_line=False,
                    width=48,
                    tick_formatter="(v) => '$' + v / 1000 + 'k'",
                    tick={"fill": tokens.gray[11], "fontSize": 12},
                ),
                rx.recharts.graphing_tooltip(
                    content_style=CHART_TOOLTIP,
                    label_style={"color": tokens.gray[12]},
                    item_style={"color": tokens.gray[12]},
                    cursor={"stroke": tokens.gray.a[7]},
                ),
                rx.recharts.area(
                    data_key="revenue",
                    name="Revenue ($)",
                    type_="monotone",
                    stroke=tokens.accent[9],
                    stroke_width=2,
                    fill="url(#revenueFill)",
                    is_animation_active=False,
                ),
                data=OverviewState.revenue_points,
                width="100%",
                height=280,
                margin={"top": 8, "right": 8, "bottom": 0, "left": 0},
            ),
            direction="column",
            spacing="4",
        ),
        size="2",
        style={"min_width": "0"},
    )


def channel_card() -> rx.Component:
    """The orders of each channel as bars.

    Returns:
        The card.
    """
    return rx.ui.card(
        rx.ui.flex(
            card_header("Orders by channel", "Last 30 days"),
            rx.recharts.bar_chart(
                rx.recharts.cartesian_grid(
                    horizontal=False, stroke=tokens.gray.a[5], stroke_dasharray="3 3"
                ),
                rx.recharts.x_axis(
                    type_="number",
                    tick_line=False,
                    axis_line=False,
                    tick={"fill": tokens.gray[11], "fontSize": 12},
                ),
                rx.recharts.y_axis(
                    data_key="channel",
                    type_="category",
                    tick_line=False,
                    axis_line=False,
                    width=88,
                    tick={"fill": tokens.gray[11], "fontSize": 12},
                ),
                rx.recharts.graphing_tooltip(
                    content_style=CHART_TOOLTIP,
                    label_style={"color": tokens.gray[12]},
                    item_style={"color": tokens.gray[12]},
                    cursor={"fill": tokens.gray.a[3]},
                ),
                rx.recharts.bar(
                    data_key="orders",
                    name="Orders",
                    fill=tokens.accent[9],
                    radius=[0, 4, 4, 0],
                    bar_size=22,
                    is_animation_active=False,
                ),
                data=data.CHANNEL_SPLIT,
                layout="vertical",
                width="100%",
                height=280,
                margin={"top": 0, "right": 12, "bottom": 0, "left": 0},
            ),
            direction="column",
            spacing="4",
        ),
        size="2",
        style={"min_width": "0"},
    )


def recent_orders() -> rx.Component:
    """The five latest orders.

    Returns:
        The card.
    """
    return rx.ui.card(
        rx.ui.flex(
            card_header(
                "Recent orders",
                "The five latest orders",
                rx.ui.link(
                    "View all",
                    rx.icon("arrow-right", size=14),
                    href="/orders",
                    size="2",
                    weight="medium",
                    style={
                        "display": "inline-flex",
                        "align_items": "center",
                        "gap": "4px",
                    },
                ),
            ),
            rx.ui.flex(
                rx.foreach(
                    OrdersState.recent,
                    lambda order: rx.ui.flex(
                        rx.ui.avatar(
                            fallback=order.initials,
                            size="2",
                            radius="full",
                            variant="soft",
                        ),
                        rx.ui.box(
                            rx.ui.text(
                                order.customer, size="2", weight="medium", as_="div"
                            ),
                            rx.ui.text(
                                order.id + " · " + order.channel,
                                size="1",
                                color_scheme="gray",
                                as_="div",
                            ),
                            style={"flex": "1", "min_width": "0"},
                        ),
                        rx.ui.flex(
                            rx.ui.text(
                                order.total_label,
                                size="2",
                                weight="medium",
                                style={"font_variant_numeric": "tabular-nums"},
                            ),
                            status_badge(order.status),
                            direction="column",
                            align="end",
                            spacing="1",
                        ),
                        align="center",
                        spacing="3",
                        style={
                            "padding": f"{tokens.space[3]} 0",
                            "border_top": f"1px solid {tokens.gray.a[4]}",
                        },
                    ),
                ),
                direction="column",
            ),
            direction="column",
            spacing="3",
        ),
        size="2",
    )


def top_customers() -> rx.Component:
    """A short list of goals for the month.

    Returns:
        The card.
    """
    goals = [
        ("Monthly revenue target", 74, "$148.9k of $200k"),
        ("Orders shipped on time", 93, "2,650 of 2,849"),
        ("Support tickets resolved", 61, "122 of 200"),
    ]
    return rx.ui.card(
        rx.ui.flex(
            card_header("Monthly goals", "December progress"),
            *(
                rx.ui.flex(
                    rx.ui.flex(
                        rx.ui.text(name, size="2", weight="medium"),
                        rx.ui.text(f"{pct}%", size="2", color_scheme="gray"),
                        justify="between",
                    ),
                    rx.ui.progress(value=pct, aria_label=name),
                    rx.ui.text(detail, size="1", color_scheme="gray"),
                    direction="column",
                    spacing="2",
                )
                for name, pct, detail in goals
            ),
            direction="column",
            spacing="4",
        ),
        size="2",
    )


@page("Overview", "How the store is doing over the last 30 days.")
def overview() -> rx.Component:
    """The overview page.

    Returns:
        The body of the page.
    """
    return rx.ui.flex(
        rx.ui.grid(
            *(kpi_card(*kpi) for kpi in KPIS),
            columns=rx.breakpoints(initial="1", sm="2", lg="4"),
            spacing="4",
        ),
        rx.ui.grid(
            revenue_card(),
            channel_card(),
            columns=rx.breakpoints(initial="1", lg="5fr 3fr"),
            spacing="4",
        ),
        rx.ui.grid(
            recent_orders(),
            top_customers(),
            columns=rx.breakpoints(initial="1", lg="5fr 3fr"),
            spacing="4",
        ),
        direction="column",
        spacing="4",
    )
