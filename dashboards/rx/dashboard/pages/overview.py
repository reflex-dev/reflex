"""Overview page."""

import reflex as rx

from dashboard.components import page_header, shell, status_badge
from dashboard.state import Kpi, OrdersState, OverviewState

TOOLTIP = {
    "content_style": {
        "background": "var(--color-panel-solid)",
        "border": "1px solid var(--gray-a5)",
        "borderRadius": "var(--radius-3)",
        "boxShadow": "var(--shadow-3)",
        "fontSize": "13px",
    },
    "label_style": {"color": "var(--gray-12)", "fontWeight": 500},
    "item_style": {"color": "var(--gray-11)"},
}
AXIS = {
    "tick": {"fill": "var(--gray-10)", "fontSize": 12},
    "axis_line": False,
    "tick_line": False,
}


def _kpi_card(kpi: Kpi) -> rx.Component:
    color = rx.cond(kpi.good, "green", "red")
    return rx.card(
        rx.flex(
            rx.text(kpi.label, size="2", color_scheme="gray", weight="medium"),
            rx.flex(
                rx.text(kpi.value, size="7", weight="bold", trim="both"),
                rx.badge(
                    rx.cond(
                        kpi.up,
                        rx.icon("trending-up", size=14),
                        rx.icon("trending-down", size=14),
                    ),
                    kpi.change,
                    color_scheme=color,
                    variant="soft",
                    radius="full",
                    aria_label=rx.cond(kpi.up, "Up ", "Down ")
                    + kpi.change
                    + " versus previous period",
                ),
                align="center",
                justify="between",
                spacing="2",
                wrap="wrap",
            ),
            rx.box(
                rx.recharts.line_chart(
                    rx.recharts.line(
                        data_key="v",
                        stroke=rx.cond(kpi.good, "var(--green-9)", "var(--red-9)"),
                        stroke_width=2,
                        dot=False,
                        type_="monotone",
                        is_animation_active=False,
                    ),
                    rx.recharts.y_axis(hide=True, domain=["dataMin", "dataMax"]),
                    data=kpi.spark,
                    margin={"top": 4, "right": 2, "bottom": 4, "left": 2},
                    width="100%",
                    height=44,
                ),
                aria_hidden="true",
            ),
            rx.text("vs previous period", size="1", color_scheme="gray"),
            direction="column",
            spacing="3",
        ),
        size="2",
    )


def _revenue_chart() -> rx.Component:
    return rx.card(
        rx.flex(
            rx.flex(
                rx.box(
                    rx.heading("Revenue", size="4", as_="h2"),
                    rx.text(
                        OverviewState.revenue_total,
                        " in the last ",
                        OverviewState.range,
                        " days",
                        size="2",
                        color_scheme="gray",
                    ),
                ),
                rx.segmented_control.root(
                    rx.segmented_control.item("7 days", value="7"),
                    rx.segmented_control.item("30 days", value="30"),
                    rx.segmented_control.item("90 days", value="90"),
                    value=OverviewState.range,
                    on_change=OverviewState.set_range,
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
                            offset="0%", stop_color="var(--accent-9)", stop_opacity=0.35
                        ),
                        rx.el.svg.stop(
                            offset="100%", stop_color="var(--accent-9)", stop_opacity=0
                        ),
                        id="revenue-fill",
                        x1=0,
                        x2=0,
                        y1=0,
                        y2=1,
                    )
                ),
                rx.recharts.cartesian_grid(
                    vertical=False, stroke="var(--gray-a4)", stroke_dasharray="3 3"
                ),
                rx.recharts.area(
                    data_key="revenue",
                    name="Revenue",
                    stroke="var(--accent-9)",
                    stroke_width=2,
                    fill="url(#revenue-fill)",
                    type_="monotone",
                    unit=" USD",
                ),
                rx.recharts.x_axis(data_key="label", min_tick_gap=24, **AXIS),
                rx.recharts.y_axis(
                    width=48,
                    tick_formatter="(v) => `$${Math.round(v / 1000)}k`",
                    **AXIS,
                ),
                rx.recharts.graphing_tooltip(**TOOLTIP),
                data=OverviewState.revenue_series,
                margin={"top": 8, "right": 8, "bottom": 0, "left": 0},
                width="100%",
                height=280,
            ),
            direction="column",
            spacing="4",
        ),
        grid_column=rx.breakpoints(initial="auto", md="span 2"),
    )


def _channel_chart() -> rx.Component:
    return rx.card(
        rx.flex(
            rx.box(
                rx.heading("Orders by channel", size="4", as_="h2"),
                rx.text("All orders on record", size="2", color_scheme="gray"),
            ),
            rx.recharts.bar_chart(
                rx.recharts.cartesian_grid(
                    horizontal=False, stroke="var(--gray-a4)", stroke_dasharray="3 3"
                ),
                rx.recharts.bar(
                    data_key="orders",
                    name="Orders",
                    fill="var(--accent-9)",
                    radius=[0, 4, 4, 0],
                    bar_size=22,
                ),
                rx.recharts.x_axis(type_="number", allow_decimals=False, **AXIS),
                rx.recharts.y_axis(
                    data_key="channel", type_="category", width=96, **AXIS
                ),
                rx.recharts.graphing_tooltip(
                    cursor={"fill": "var(--gray-a3)"}, **TOOLTIP
                ),
                data=OrdersState.by_channel,
                layout="vertical",
                margin={"top": 0, "right": 12, "bottom": 0, "left": 0},
                width="100%",
                height=280,
            ),
            direction="column",
            spacing="4",
        ),
    )


def _recent_orders() -> rx.Component:
    return rx.card(
        rx.flex(
            rx.flex(
                rx.box(
                    rx.heading("Recent orders", size="4", as_="h2"),
                    rx.text("The 5 latest orders", size="2", color_scheme="gray"),
                ),
                rx.link(
                    rx.button(
                        "View all",
                        rx.icon("arrow-right", size=14),
                        variant="soft",
                        size="2",
                    ),
                    href="/orders",
                    tab_index=-1,
                ),
                justify="between",
                align="center",
            ),
            rx.flex(
                rx.foreach(
                    OrdersState.recent,
                    lambda o: rx.flex(
                        rx.avatar(
                            fallback=o.customer.split(" ")[0][0]
                            + o.customer.split(" ")[-1][0],
                            size="2",
                            radius="full",
                            color_scheme="gray",
                        ),
                        rx.box(
                            rx.text(o.customer, size="2", weight="medium", as_="div"),
                            rx.text(
                                o.id,
                                " · ",
                                o.channel,
                                " · ",
                                o.date_label,
                                size="1",
                                color_scheme="gray",
                                as_="div",
                            ),
                            flex="1",
                            min_width="0",
                        ),
                        rx.flex(
                            rx.text(o.total_label, size="2", weight="medium"),
                            status_badge(o.status),
                            direction="column",
                            align="end",
                            spacing="1",
                        ),
                        align="center",
                        spacing="3",
                        padding_y="10px",
                        border_top=f"1px solid {rx.color('gray', 4)}",
                    ),
                ),
                direction="column",
            ),
            direction="column",
            spacing="3",
        ),
        grid_column=rx.breakpoints(initial="auto", md="span 2"),
    )


def _range_note() -> rx.Component:
    return rx.card(
        rx.flex(
            rx.heading("Inventory", size="4", as_="h2"),
            *[
                rx.flex(
                    rx.flex(
                        rx.text(name, size="2"),
                        rx.text(f"{pct}%", size="2", color_scheme="gray"),
                        justify="between",
                    ),
                    rx.progress(
                        value=pct, color_scheme=color, aria_label=f"{name} stock level"
                    ),
                    direction="column",
                    spacing="2",
                )
                for name, pct, color in [
                    ("Coffee beans", 82, "green"),
                    ("Paper filters", 46, "amber"),
                    ("Ceramic mugs", 18, "red"),
                    ("Gift cards", 64, "green"),
                ]
            ],
            rx.callout(
                "Ceramic mugs are below the low-stock threshold.",
                icon="triangle-alert",
                color_scheme="amber",
                size="1",
            ),
            direction="column",
            spacing="4",
        )
    )


@shell
def overview() -> rx.Component:
    """The overview page body.

    Returns:
        The page.
    """
    return rx.fragment(
        page_header(
            "Overview",
            "How the store is doing at a glance.",
            rx.badge(
                rx.icon("calendar", size=14),
                "Updated Nov 30, 2026",
                size="2",
                variant="surface",
                color_scheme="gray",
            ),
        ),
        rx.grid(
            rx.foreach(OverviewState.kpis, _kpi_card),
            columns=rx.breakpoints(initial="1", xs="2", lg="4"),
            spacing="4",
            width="100%",
        ),
        rx.grid(
            _revenue_chart(),
            _channel_chart(),
            _recent_orders(),
            _range_note(),
            columns=rx.breakpoints(initial="1", md="3"),
            spacing="4",
            width="100%",
        ),
    )
