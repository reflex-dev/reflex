"""The overview page: KPIs, revenue, channels and recent orders."""

import reflex as rx
from reflex.vars import ObjectVar

from dashboard.components import layout, page_header, section_title, status_badge
from dashboard.state import OrdersState, OverviewState

t = rx.ui.tokens

CARD = {"padding": t.space[5]}
TOOLTIP_STYLE = {
    "background_color": t.color.panel_solid,
    "border": f"1px solid {t.gray.a[5]}",
    "border_radius": "8px",
    "box_shadow": t.shadow[3],
    "font_size": "12px",
}
AXIS = {
    "stroke": t.gray[9],
    "tick": {"fontSize": 12},
    "tick_line": False,
    "axis_line": False,
}


def change_badge(kpi: ObjectVar[dict]) -> rx.Component:
    """The change of a KPI, green when it is good news.

    Args:
        kpi: The KPI.

    Returns:
        The badge with an arrow.
    """
    arrow = rx.cond(
        kpi["up"],
        rx.icon("trending-up", size=12, aria_hidden="true"),
        rx.icon("trending-down", size=12, aria_hidden="true"),
    )
    label = rx.el.span(
        rx.cond(kpi["up"], "Up ", "Down "),
        style={
            "position": "absolute",
            "width": "1px",
            "height": "1px",
            "overflow": "hidden",
            "clip": "rect(0 0 0 0)",
        },
    )
    return rx.cond(
        kpi["good"],
        rx.ui.badge(arrow, label, kpi["change"], color_scheme="grass", variant="soft"),
        rx.ui.badge(arrow, label, kpi["change"], color_scheme="red", variant="soft"),
    )


def sparkline(kpi: ObjectVar[dict]) -> rx.Component:
    """The small trend line of a KPI.

    Args:
        kpi: The KPI.

    Returns:
        The chart.
    """
    color = rx.cond(kpi["good"], rx.color("grass", 9), rx.color("red", 9))
    return rx.recharts.line_chart(
        rx.recharts.line(
            data_key="v",
            stroke=color,
            stroke_width=2,
            dot=False,
            is_animation_active=False,
            type_="monotone",
        ),
        rx.recharts.y_axis(hide=True, domain=["dataMin", "dataMax"]),
        data=kpi["spark"],
        width="100%",
        height=40,
        margin={"top": 4, "bottom": 4, "left": 0, "right": 0},
        # Decorative: the value and badge carry the information.
        custom_attrs={"accessibilityLayer": False, "aria-hidden": "true"},
    )


def kpi_card(kpi: ObjectVar[dict]) -> rx.Component:
    """One KPI card.

    Args:
        kpi: The KPI.

    Returns:
        The card.
    """
    return rx.ui.card(
        rx.ui.flex(
            rx.ui.flex(
                rx.ui.text(
                    kpi["label"], size="2", color_scheme="gray", weight="medium"
                ),
                change_badge(kpi),
                justify="between",
                align="center",
            ),
            rx.ui.text(
                kpi["value"],
                size="7",
                weight="bold",
                style={"letter_spacing": "-0.02em"},
            ),
            sparkline(kpi),
            rx.ui.text("vs previous 30 days", size="1", color_scheme="gray"),
            direction="column",
            spacing="2",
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
                    rx.ui.heading("Revenue", as_="h2", size="3", weight="medium"),
                    rx.ui.text(OverviewState.range_total, size="6", weight="bold"),
                    rx.ui.text(
                        OverviewState.range_change, size="1", color_scheme="gray"
                    ),
                    direction="column",
                    spacing="1",
                ),
                rx.ui.segmented_control.root(
                    rx.ui.segmented_control.item("7 days", value="7d"),
                    rx.ui.segmented_control.item("30 days", value="30d"),
                    rx.ui.segmented_control.item("90 days", value="90d"),
                    value=OverviewState.range,
                    on_change=OverviewState.set_range,
                    size="1",
                    aria_label="Revenue range",
                ),
                justify="between",
                align="start",
                wrap="wrap",
                spacing="3",
            ),
            rx.recharts.area_chart(
                rx.el.defs(
                    rx.el.linear_gradient(
                        rx.el.stop(
                            offset="0%",
                            stop_color=rx.color("indigo", 9),
                            stop_opacity=0.35,
                        ),
                        rx.el.stop(
                            offset="100%",
                            stop_color=rx.color("indigo", 9),
                            stop_opacity=0,
                        ),
                        id="revFill",
                        x1="0",
                        y1="0",
                        x2="0",
                        y2="1",
                    ),
                ),
                rx.recharts.cartesian_grid(vertical=False, stroke=t.gray.a[4]),
                rx.recharts.x_axis(data_key="date", min_tick_gap=24, **AXIS),
                rx.recharts.y_axis(
                    width=48,
                    tick_formatter=rx.vars.FunctionStringVar.create(
                        "(v) => '$' + (v / 1000).toFixed(0) + 'k'"
                    ),
                    **AXIS,
                ),
                rx.recharts.graphing_tooltip(content_style=TOOLTIP_STYLE),
                rx.recharts.area(
                    data_key="previous",
                    name="Previous period",
                    stroke=t.gray[8],
                    stroke_dasharray="4 4",
                    fill="transparent",
                    type_="monotone",
                    dot=False,
                ),
                rx.recharts.area(
                    data_key="revenue",
                    name="Revenue",
                    stroke=rx.color("indigo", 9),
                    stroke_width=2,
                    fill="url(#revFill)",
                    type_="monotone",
                    dot=False,
                ),
                data=OverviewState.revenue_series,
                width="100%",
                height=280,
                margin={"top": 8, "right": 8, "left": 0, "bottom": 0},
            ),
            direction="column",
            spacing="4",
        ),
        size="2",
        style={"grid_column": rx.breakpoints(initial="auto", md="span 2")},
    )


def channel_card() -> rx.Component:
    """Orders by channel.

    Returns:
        The card with a bar chart.
    """
    return rx.ui.card(
        rx.ui.flex(
            section_title("Orders by channel", "All orders in the table"),
            rx.recharts.bar_chart(
                rx.recharts.cartesian_grid(horizontal=False, stroke=t.gray.a[4]),
                rx.recharts.x_axis(type_="number", allow_decimals=False, **AXIS),
                rx.recharts.y_axis(
                    data_key="channel", type_="category", width=96, **AXIS
                ),
                rx.recharts.graphing_tooltip(
                    content_style=TOOLTIP_STYLE, cursor={"fill": t.gray.a[3]}
                ),
                rx.recharts.bar(
                    data_key="orders",
                    name="Orders",
                    fill=rx.color("indigo", 9),
                    radius=[0, 4, 4, 0],
                    bar_size=22,
                ),
                data=OrdersState.by_channel,
                layout="vertical",
                width="100%",
                height=280,
                margin={"top": 8, "right": 16, "left": 0, "bottom": 0},
            ),
            direction="column",
            spacing="4",
        ),
        size="2",
    )


def recent_orders() -> rx.Component:
    """The five latest orders.

    Returns:
        The card with a compact table.
    """
    return rx.ui.card(
        rx.ui.flex(
            rx.ui.flex(
                section_title("Recent orders", "The five latest orders"),
                rx.ui.link(
                    "View all",
                    rx.icon("arrow-right", size=14, aria_hidden="true"),
                    href="/orders",
                    size="2",
                    weight="medium",
                    style={
                        "display": "inline-flex",
                        "align_items": "center",
                        "gap": t.space[1],
                    },
                ),
                justify="between",
                align="center",
            ),
            rx.ui.box(
                rx.ui.table.root(
                    rx.ui.table.header(
                        rx.ui.table.row(
                            rx.ui.table.column_header_cell("Order"),
                            rx.ui.table.column_header_cell("Customer"),
                            rx.ui.table.column_header_cell("Date"),
                            rx.ui.table.column_header_cell("Status"),
                            rx.ui.table.column_header_cell("Total", justify="end"),
                        ),
                    ),
                    rx.ui.table.body(
                        rx.foreach(
                            OrdersState.recent,
                            lambda o: rx.ui.table.row(
                                rx.ui.table.row_header_cell(
                                    rx.ui.code(o.id, variant="ghost", size="2"),
                                    style={"white_space": "nowrap"},
                                ),
                                rx.ui.table.cell(
                                    o.customer, style={"white_space": "nowrap"}
                                ),
                                rx.ui.table.cell(
                                    o.date_label, style={"white_space": "nowrap"}
                                ),
                                rx.ui.table.cell(status_badge(o.status)),
                                rx.ui.table.cell(
                                    o.total_label,
                                    justify="end",
                                    style={"font_variant_numeric": "tabular-nums"},
                                ),
                                align="center",
                            ),
                        ),
                    ),
                    size="2",
                ),
                style={"overflow_x": "auto"},
            ),
            direction="column",
            spacing="3",
        ),
        size="2",
        style={"grid_column": rx.breakpoints(initial="auto", md="span 3")},
    )


def overview() -> rx.Component:
    """The overview page.

    Returns:
        The page.
    """
    return layout(
        page_header(
            "Overview",
            "How Northwind is trading over the last 30 days.",
            rx.ui.button(
                rx.icon("download", size=16, aria_hidden="true"),
                "Export",
                variant="surface",
                color_scheme="gray",
                on_click=OrdersState.export_csv,
            ),
            rx.ui.button(
                rx.icon("plus", size=16, aria_hidden="true"),
                "New order",
                on_click=[rx.redirect("/orders"), OrdersState.set_dialog_open(True)],
            ),
        ),
        rx.ui.grid(
            rx.foreach(OverviewState.kpis, kpi_card),
            columns=rx.breakpoints(initial="1", sm="2", lg="4"),
            spacing="4",
        ),
        rx.ui.grid(
            revenue_card(),
            channel_card(),
            recent_orders(),
            # Columns as a style, so they switch at the same app breakpoint
            # (md, 992px) as the grid_column spans of the cards.
            style={
                "grid_template_columns": rx.breakpoints(
                    initial="minmax(0, 1fr)", md="repeat(3, minmax(0, 1fr))"
                )
            },
            spacing="4",
        ),
    )
