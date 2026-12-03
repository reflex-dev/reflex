"""The overview page: KPIs, revenue, channels and recent orders."""

import reflex as rx

from .. import data
from ..shell import page
from ..state import OrdersState, OverviewState
from ..theme import KPI_VALUE, ld
from ..widgets import eyebrow, panel, status_badge

GRID = "var(--gray-5)"
AXIS = {
    "tick": {"fill": "var(--muted)", "fontSize": 11},
    "tick_line": False,
    "axis_line": False,
}
TOOLTIP = {
    "content_style": {
        "background_color": "var(--color-panel-solid)",
        "border": "1px solid var(--line)",
        "border_radius": "2px",
        "box_shadow": "none",
        "font_size": "12px",
        "color": "var(--ink)",
    },
    "item_style": {"color": "var(--ink)"},
    "label_style": {"color": "var(--muted)"},
    "cursor": {"stroke": "var(--gray-7)", "stroke_width": 1},
}


def kpi_card(kpi: dict) -> rx.Component:
    """One KPI with its change badge and sparkline.

    Args:
        kpi: The KPI from the sample data.

    Returns:
        The card.
    """
    good_color = ld("#2F6B3F", "#86C596")
    color = good_color if kpi["good"] else ld("#A3271F", "#F08A80")
    line = ld("#A9CCB1", "#2F5A3A") if kpi["good"] else ld("#E6AAA3", "#5E2620")
    return rx.ui.card(
        rx.ui.flex(
            eyebrow(kpi["label"]),
            rx.ui.badge(
                ("▲ " if kpi["up"] else "▼ ") + kpi["change"],
                variant="outline",
                size="1",
                aria_label=f"{'Up' if kpi['up'] else 'Down'} {kpi['change']} versus last period",
                style={
                    "color": color,
                    "box_shadow": "none",
                    "border": f"1px solid {line}",
                    "background_color": "transparent",
                    "font_variant_numeric": "tabular-nums",
                },
            ),
            justify="between",
            align="center",
            spacing="2",
        ),
        rx.ui.text(kpi["value"], style={**KPI_VALUE, "margin_top": "12px"}),
        rx.ui.flex(
            rx.ui.text(
                "vs. previous 30 days", size="1", style={"color": "var(--muted)"}
            ),
            rx.ui.box(
                rx.recharts.line_chart(
                    rx.recharts.line(
                        data_key="v",
                        stroke="var(--accent-9)",
                        stroke_width=1.5,
                        dot=False,
                        is_animation_active=False,
                    ),
                    data=kpi["trend"],
                    margin={"top": 4, "right": 0, "bottom": 4, "left": 0},
                    width="100%",
                    height=32,
                ),
                custom_attrs={"aria-hidden": "true"},
                style={"width": "96px", "height": "32px"},
            ),
            justify="between",
            align="end",
            style={"margin_top": "8px"},
        ),
        size="2",
    )


def revenue_card() -> rx.Component:
    """The revenue chart with its range control.

    Returns:
        The card.
    """
    return panel(
        "Revenue",
        rx.ui.flex(
            rx.ui.text(
                OverviewState.revenue_total, style={**KPI_VALUE, "font_size": "22px"}
            ),
            rx.ui.flex(
                legend_swatch("var(--accent-9)", "This period"),
                legend_swatch("var(--gray-8)", "Previous period"),
                spacing="4",
            ),
            justify="between",
            align="center",
            wrap="wrap",
            spacing="2",
            style={"margin_bottom": "12px"},
        ),
        rx.ui.box(
            rx.recharts.area_chart(
                rx.recharts.cartesian_grid(
                    stroke=GRID, stroke_dasharray="0", vertical=False
                ),
                rx.recharts.x_axis(data_key="date", min_tick_gap=24, **AXIS),
                rx.recharts.y_axis(
                    width=44,
                    tick_formatter="(v) => '$' + Math.round(v / 1000) + 'k'",
                    **AXIS,
                ),
                rx.recharts.graphing_tooltip(**TOOLTIP),
                rx.recharts.area(
                    data_key="previous",
                    name="Previous period",
                    stroke="var(--gray-8)",
                    stroke_width=1.25,
                    stroke_dasharray="4 3",
                    fill="transparent",
                    dot=False,
                    is_animation_active=False,
                    type_="monotone",
                ),
                rx.recharts.area(
                    data_key="revenue",
                    name="This period",
                    stroke="var(--accent-9)",
                    stroke_width=2,
                    fill="var(--accent-3)",
                    fill_opacity=0.6,
                    dot=False,
                    is_animation_active=False,
                    type_="monotone",
                ),
                data=OverviewState.revenue,
                margin={"top": 8, "right": 8, "bottom": 0, "left": 0},
                width="100%",
                height=260,
            ),
            role="img",
            aria_label="Revenue over the selected range",
            style={"height": "260px"},
        ),
        action=rx.ui.segmented_control.root(
            rx.ui.segmented_control.item("7 days", value="7d"),
            rx.ui.segmented_control.item("30 days", value="30d"),
            rx.ui.segmented_control.item("90 days", value="90d"),
            value=OverviewState.range,
            on_change=OverviewState.set_range,
            size="2",
            aria_label="Revenue range",
        ),
    )


def legend_swatch(color: str, label: str) -> rx.Component:
    """A legend entry.

    Args:
        color: The series color.
        label: The series name.

    Returns:
        The entry.
    """
    return rx.ui.flex(
        rx.ui.box(style={"width": "10px", "height": "2px", "background_color": color}),
        rx.ui.text(label, size="1", style={"color": "var(--muted)"}),
        align="center",
        spacing="2",
    )


def channel_card() -> rx.Component:
    """Orders by channel, as horizontal bars.

    Returns:
        The card.
    """
    total = sum(c["orders"] for c in data.CHANNEL_SPLIT)
    return panel(
        "Orders by channel",
        rx.ui.box(
            rx.recharts.bar_chart(
                rx.recharts.cartesian_grid(stroke=GRID, horizontal=False),
                rx.recharts.x_axis(type_="number", **AXIS),
                rx.recharts.y_axis(
                    data_key="channel", type_="category", width=76, **AXIS
                ),
                rx.recharts.graphing_tooltip(**{
                    **TOOLTIP,
                    "cursor": {"fill": "var(--gray-3)"},
                }),
                rx.recharts.bar(
                    *[
                        rx.recharts.cell(
                            fill="var(--accent-9)" if i == 0 else "var(--gray-8)"
                        )
                        for i in range(len(data.CHANNEL_SPLIT))
                    ],
                    data_key="orders",
                    name="Orders",
                    bar_size=18,
                    radius=0,
                    is_animation_active=False,
                ),
                data=data.CHANNEL_SPLIT,
                layout="vertical",
                margin={"top": 0, "right": 8, "bottom": 0, "left": 0},
                width="100%",
                height=200,
            ),
            role="img",
            aria_label="Orders by channel: "
            + ", ".join(f"{c['channel']} {c['orders']}" for c in data.CHANNEL_SPLIT),
            style={"height": "200px"},
        ),
        rx.ui.grid(
            *[
                rx.ui.box(
                    eyebrow(c["channel"]),
                    rx.ui.text(
                        f"{c['orders'] / total:.0%}",
                        style={**KPI_VALUE, "font_size": "18px", "margin_top": "2px"},
                    ),
                )
                for c in data.CHANNEL_SPLIT
            ],
            columns=rx.breakpoints(initial="2", xs="4"),
            spacing="2",
            style={
                "margin_top": "12px",
                "padding_top": "12px",
                "border_top": "1px solid var(--line)",
            },
        ),
    )


def recent_orders() -> rx.Component:
    """The five latest orders.

    Returns:
        The card.
    """
    return panel(
        "Recent orders",
        rx.el.ul(
            rx.foreach(
                OrdersState.recent,
                lambda o: rx.el.li(
                    rx.ui.box(
                        rx.ui.text(o["customer"], size="2", weight="medium"),
                        rx.ui.text(
                            o["id"],
                            " · ",
                            o["channel"],
                            " · ",
                            o["date"],
                            size="1",
                            style={
                                "color": "var(--muted)",
                                "font_variant_numeric": "tabular-nums",
                            },
                        ),
                        style={"min_width": "0"},
                    ),
                    rx.ui.flex(
                        rx.ui.text(
                            o["total_label"],
                            size="2",
                            weight="medium",
                            style={"font_variant_numeric": "tabular-nums"},
                        ),
                        status_badge(o["status"]),
                        align="center",
                        spacing="3",
                    ),
                    style={
                        "display": "flex",
                        "justify_content": "space-between",
                        "align_items": "center",
                        "gap": "12px",
                        "padding": "10px 0",
                        "border_top": "1px solid var(--line)",
                    },
                ),
            ),
            style={"list_style": "none", "margin": "0", "padding": "0"},
        ),
        action=rx.ui.link("View all", href="/orders", size="2", weight="medium"),
    )


def overview() -> rx.Component:
    """The overview page.

    Returns:
        The page.
    """
    return page(
        "Overview",
        "Trading performance for Northwind's stores, updated hourly.",
        rx.ui.grid(
            *[kpi_card(k) for k in data.KPIS],
            columns=rx.breakpoints(initial="1", xs="2", lg="4"),
            spacing="4",
        ),
        rx.ui.grid(
            revenue_card(),
            channel_card(),
            spacing="4",
            style={
                "margin_top": "16px",
                "grid_template_columns": rx.breakpoints(
                    initial="minmax(0, 1fr)", lg="minmax(0, 2fr) minmax(0, 1fr)"
                ),
            },
        ),
        rx.ui.box(recent_orders(), style={"margin_top": "16px"}),
    )
