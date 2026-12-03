"""The overview page."""

import reflex as rx

from ..shell import layout
from ..state import OrdersState, OverviewState
from ..ui import (
    ACCENT,
    BORDER,
    MUTED,
    PANEL,
    SERIF,
    label,
    page_header,
    panel,
    panel_header,
    segment,
    status_badge,
)

KPIS = [
    ("revenue", "Revenue", "$415,250", "+12.4%", True, True),
    ("orders", "Orders", "1,938", "+6.1%", True, True),
    ("aov", "Average order value", "$214.27", "+5.9%", True, True),
    ("refund", "Refund rate", "2.9%", "−0.7 pts", False, True),
]
AXIS_TICK = {"fill": "var(--gray-11)", "fontSize": 11}
TOOLTIP_STYLE = {
    "content_style": {
        "background": PANEL,
        "border": f"1px solid {BORDER}",
        "borderRadius": "2px",
        "boxShadow": "none",
        "fontSize": "12px",
        "padding": "6px 10px",
    },
    "label_style": {"color": "var(--gray-12)", "fontWeight": 600},
    "item_style": {"color": "var(--gray-12)", "padding": "0"},
    "cursor": {"stroke": BORDER, "fill": "var(--gray-a3)"},
    "separator": " ",
}


def change_badge(text: str, up: bool, good: bool) -> rx.Component:
    """The change versus last period.

    Args:
        text: The change, for example +12.4%.
        up: Whether the value went up.
        good: Whether the change is good news.

    Returns:
        An outlined badge, green for good news and red for bad.
    """
    color = "grass" if good else "red"
    return rx.badge(
        rx.icon("arrow-up-right" if up else "arrow-down-right", size=12),
        text,
        color_scheme=color,
        variant="outline",
        style={"box_shadow": f"inset 0 0 0 1px {rx.color(color, 7)}"},
    )


def kpi_card(key: str, title: str, value: str, change: str, up: bool, good: bool):
    """One KPI card.

    Args:
        key: The key of its trend.
        title: Its label.
        value: The current value.
        change: The change versus last period.
        up: Whether the value went up.
        good: Whether the change is good news.

    Returns:
        The card.
    """
    return panel(
        rx.flex(
            label(title),
            change_badge(change, up, good),
            justify="between",
            align="center",
            spacing="2",
        ),
        rx.text(
            value,
            as_="div",
            style={
                "font_family": SERIF,
                "font_size": "32px",
                "line_height": "40px",
                "font_weight": "400",
                "font_variant_numeric": "tabular-nums lining-nums",
                "letter_spacing": "-0.01em",
                "margin_top": "10px",
            },
        ),
        rx.flex(
            rx.text("vs. previous 30 days", size="1", color=MUTED),
            justify="between",
        ),
        rx.box(
            rx.recharts.line_chart(
                rx.recharts.line(
                    data_key="v",
                    stroke=ACCENT,
                    stroke_width=1.5,
                    dot=False,
                    is_animation_active=False,
                    type_="linear",
                ),
                rx.recharts.y_axis(hide=True, domain=["dataMin", "dataMax"]),
                data=OverviewState.trends[key],
                width="100%",
                height=40,
                margin={"top": 4, "right": 0, "bottom": 2, "left": 0},
            ),
            margin_top="8px",
            aria_hidden="true",
        ),
    )


def revenue_chart() -> rx.Component:
    """Revenue over time, with a range switch.

    Returns:
        The chart's panel.
    """
    return panel(
        panel_header(
            "Revenue",
            rx.segmented_control.root(
                segment("7 days", "7d"),
                segment("30 days", "30d"),
                segment("90 days", "90d"),
                value=OverviewState.range,
                on_change=OverviewState.set_range,
                size="1",
                aria_label="Revenue range",
            ),
            subtitle=rx.fragment(
                rx.text.strong(OverviewState.range_total, color="var(--gray-12)"),
                " in the selected range",
            ),
        ),
        rx.recharts.area_chart(
            rx.recharts.cartesian_grid(
                stroke=BORDER, vertical=False, stroke_dasharray=""
            ),
            rx.recharts.x_axis(
                data_key="date",
                tick=AXIS_TICK,
                tick_line=False,
                axis_line=True,
                stroke=BORDER,
                min_tick_gap=24,
            ),
            rx.recharts.y_axis(
                tick=AXIS_TICK,
                tick_line=False,
                axis_line=False,
                width=44,
                tick_formatter=rx.vars.FunctionStringVar.create(
                    "(v) => `$${Math.round(v / 1000)}k`"
                ),
            ),
            rx.recharts.graphing_tooltip(**TOOLTIP_STYLE),
            rx.recharts.area(
                data_key="previous",
                name="Previous period",
                stroke="var(--gray-8)",
                stroke_width=1.25,
                stroke_dasharray="3 3",
                fill="transparent",
                dot=False,
                is_animation_active=False,
                type_="monotone",
            ),
            rx.recharts.area(
                data_key="revenue",
                name="Revenue",
                stroke=ACCENT,
                stroke_width=2,
                fill="var(--accent-a3)",
                dot=False,
                active_dot={"r": 3, "fill": ACCENT, "stroke": PANEL},
                is_animation_active=False,
                type_="monotone",
            ),
            data=OverviewState.revenue_points,
            width="100%",
            height=280,
            margin={"top": 8, "right": 8, "bottom": 0, "left": 0},
        ),
        rx.flex(
            legend_key(ACCENT, "Revenue"),
            legend_key("var(--gray-8)", "Previous period", dashed=True),
            spacing="4",
            margin_top="8px",
        ),
        grid_column=["auto", "auto", "auto", "span 2"],
    )


def legend_key(color: str, text: str, dashed: bool = False) -> rx.Component:
    """A legend entry.

    Args:
        color: The series' color.
        text: The series' name.
        dashed: Whether the series is dashed.

    Returns:
        The entry.
    """
    return rx.flex(
        rx.box(
            width="14px",
            height="0",
            border_top=f"2px {'dashed' if dashed else 'solid'} {color}",
        ),
        rx.text(text, size="1", color=MUTED),
        spacing="2",
        align="center",
    )


def channel_chart() -> rx.Component:
    """Orders by channel.

    Returns:
        The chart's panel.
    """
    return panel(
        panel_header("Orders by channel", subtitle="Revenue, last 30 days"),
        rx.recharts.bar_chart(
            rx.recharts.cartesian_grid(
                stroke=BORDER, horizontal=False, stroke_dasharray=""
            ),
            rx.recharts.x_axis(
                type_="number",
                tick=AXIS_TICK,
                tick_line=False,
                axis_line=False,
                tick_formatter=rx.vars.FunctionStringVar.create(
                    "(v) => `$${Math.round(v / 1000)}k`"
                ),
            ),
            rx.recharts.y_axis(
                data_key="channel",
                type_="category",
                tick=AXIS_TICK,
                tick_line=False,
                axis_line=True,
                stroke=BORDER,
                width=84,
            ),
            rx.recharts.graphing_tooltip(**TOOLTIP_STYLE),
            rx.recharts.bar(
                data_key="current",
                name="This period",
                fill=ACCENT,
                bar_size=10,
                is_animation_active=False,
            ),
            rx.recharts.bar(
                data_key="previous",
                name="Last period",
                fill="var(--gray-7)",
                bar_size=10,
                is_animation_active=False,
            ),
            data=OverviewState.channels,
            layout="vertical",
            width="100%",
            height=280,
            bar_gap=2,
            margin={"top": 0, "right": 8, "bottom": 0, "left": 0},
        ),
        rx.flex(
            legend_key(ACCENT, "This period"),
            legend_key("var(--gray-7)", "Last period"),
            spacing="4",
            margin_top="8px",
        ),
    )


def recent_orders() -> rx.Component:
    """The five latest orders.

    Returns:
        The panel.
    """
    return panel(
        panel_header(
            "Recent orders",
            rx.link(
                rx.flex(
                    "View all",
                    rx.icon("arrow-right", size=14),
                    align="center",
                    spacing="1",
                ),
                href="/orders",
                size="2",
                underline="none",
            ),
        ),
        rx.flex(
            rx.foreach(
                OrdersState.recent,
                lambda o: rx.grid(
                    rx.box(
                        rx.text(o.customer, size="2", weight="medium", truncate=True),
                        rx.text(
                            o.id,
                            " · ",
                            o.channel,
                            " · ",
                            o.date,
                            size="1",
                            color=MUTED,
                            truncate=True,
                        ),
                        min_width="0",
                    ),
                    rx.box(status_badge(o.status), justify_self="start"),
                    rx.text(
                        o.total_label,
                        size="2",
                        align="right",
                        style={"font_variant_numeric": "tabular-nums"},
                    ),
                    grid_template_columns="minmax(0, 1fr) 96px 88px",
                    align_items="center",
                    gap="12px",
                    padding="10px 0",
                    border_top=f"1px solid {BORDER}",
                ),
            ),
            direction="column",
            margin_top="-10px",
            style={"& > div:first-of-type": {"border_top": "none"}},
        ),
    )


def overview() -> rx.Component:
    """The overview page.

    Returns:
        The page.
    """
    return layout(
        rx.box(
            page_header(
                "Overview",
                "Thursday, December 3 · All stores",
                rx.button(
                    rx.icon("download", size=14),
                    "Export",
                    variant="outline",
                    color_scheme="gray",
                    on_click=rx.toast.info("Export queued (demo)"),
                ),
                rx.button(
                    rx.icon("plus", size=14),
                    "New order",
                    on_click=[rx.redirect("/orders"), OrdersState.set_new_open(True)],
                ),
            ),
            rx.grid(
                *[kpi_card(*kpi) for kpi in KPIS],
                columns=rx.breakpoints(initial="1", xs="2", lg="4"),
                gap="16px",
            ),
            rx.grid(
                revenue_chart(),
                channel_chart(),
                columns=rx.breakpoints(initial="1", lg="3"),
                gap="16px",
                margin_top="16px",
            ),
            rx.box(recent_orders(), margin_top="16px"),
        ),
        active="/",
    )
