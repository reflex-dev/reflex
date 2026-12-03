"""The orders page."""

import reflex as rx
from reflex.vars import ObjectVar

from ..data import CHANNELS, STATUSES, Order
from ..shell import layout
from ..state import OrdersState
from ..ui import (
    BORDER,
    LABEL_STYLE,
    MUTED,
    SR_ONLY,
    field_label,
    label,
    page_header,
    panel,
    status_badge,
)

COLUMNS = [
    ("id", "Order", "left"),
    ("customer", "Customer", "left"),
    ("date", "Date", "left"),
    ("channel", "Channel", "left"),
    ("status", "Status", "left"),
    ("total", "Total", "right"),
]
NUMERIC = {"font_variant_numeric": "tabular-nums"}
ERROR_STYLE = {"color": "var(--red-11)", "font_size": "12px", "margin_top": "4px"}


def sort_header(key: str, title: str, align: str) -> rx.Component:
    """A column header that sorts the table when clicked.

    Args:
        key: The column.
        title: Its title.
        align: Its alignment.

    Returns:
        The header cell.
    """
    active = OrdersState.sort_key == key
    return rx.table.column_header_cell(
        rx.el.button(
            title,
            rx.cond(
                active,
                rx.cond(
                    OrdersState.sort_desc,
                    rx.icon("arrow-down", size=12),
                    rx.icon("arrow-up", size=12),
                ),
                rx.icon("chevrons-up-down", size=12, opacity="0.45"),
            ),
            on_click=OrdersState.sort_by(key),
            type="button",
            style={
                **LABEL_STYLE,
                "display": "inline-flex",
                "align_items": "center",
                "gap": "4px",
                "background": "none",
                "border": "none",
                "padding": "0",
                "cursor": "pointer",
                "color": rx.cond(active, "var(--gray-12)", MUTED),
                "flex_direction": "row-reverse" if align == "right" else "row",
                "border_radius": "2px",
                "_focus_visible": {
                    "outline": "2px solid var(--focus-8)",
                    "outline_offset": "2px",
                },
            },
        ),
        aria_sort=rx.cond(
            active, rx.cond(OrdersState.sort_desc, "descending", "ascending"), "none"
        ),
        justify="end" if align == "right" else "start",
        style={"text_align": align},
    )


def row_actions(order: ObjectVar[Order]) -> rx.Component:
    """The actions menu of a row.

    Args:
        order: The row's order.

    Returns:
        The menu.
    """
    return rx.menu.root(
        rx.menu.trigger(
            rx.icon_button(
                rx.icon("ellipsis", size=16),
                variant="ghost",
                color_scheme="gray",
                size="1",
                aria_label=f"Actions for order {order.id}",
            ),
        ),
        rx.menu.content(
            rx.menu.item(
                rx.icon("eye", size=14), "View", on_select=OrdersState.view(order.id)
            ),
            rx.menu.item(
                rx.icon("rotate-ccw", size=14),
                "Refund",
                on_select=OrdersState.refund(order.id),
                disabled=order.status != "Paid",
            ),
            rx.menu.separator(),
            rx.menu.item(
                rx.icon("trash-2", size=14),
                "Delete",
                color="red",
                on_select=OrdersState.ask_delete(order.id),
            ),
            align="end",
            variant="soft",
            size="1",
            min_width="160px",
        ),
    )


def order_row(order: ObjectVar[Order]) -> rx.Component:
    """One row of the table.

    Args:
        order: The order.

    Returns:
        The row.
    """
    return rx.table.row(
        rx.table.row_header_cell(
            rx.text(order.id, weight="medium", style=NUMERIC), white_space="nowrap"
        ),
        rx.table.cell(order.customer, white_space="nowrap"),
        rx.table.cell(order.date, white_space="nowrap", style=NUMERIC, color=MUTED),
        rx.table.cell(order.channel),
        rx.table.cell(status_badge(order.status)),
        rx.table.cell(
            order.total_label, style={**NUMERIC, "text_align": "right"}, justify="end"
        ),
        rx.table.cell(row_actions(order), width="40px"),
        align="center",
    )


def toolbar() -> rx.Component:
    """Search and the status filter.

    Returns:
        The toolbar.
    """
    return rx.flex(
        rx.input(
            rx.input.slot(rx.icon("search", size=14)),
            value=OrdersState.search,
            on_change=OrdersState.set_search.debounce(150),
            placeholder="Search by order, customer or channel",
            type="search",
            aria_label="Search orders",
            width=["100%", "100%", "320px"],
        ),
        rx.select.root(
            rx.select.trigger(aria_label="Filter by status", min_width="148px"),
            rx.select.content(
                rx.select.item("All statuses", value="all"),
                rx.select.separator(),
                *[rx.select.item(s, value=s) for s in STATUSES],
                position="popper",
                variant="soft",
            ),
            value=OrdersState.status_filter,
            on_change=OrdersState.set_status_filter,
        ),
        rx.spacer(display=["none", "none", "block"]),
        rx.text(OrdersState.range_label, size="1", color=MUTED, style=NUMERIC),
        spacing="2",
        align="center",
        wrap="wrap",
        margin_bottom="12px",
    )


def pagination() -> rx.Component:
    """Page buttons.

    Returns:
        The pagination row.
    """
    return rx.flex(
        rx.text(
            "Page ",
            OrdersState.page,
            " of ",
            OrdersState.total_pages,
            size="1",
            color=MUTED,
        ),
        rx.flex(
            rx.icon_button(
                rx.icon("chevron-left", size=14),
                variant="outline",
                color_scheme="gray",
                size="1",
                on_click=OrdersState.go_to(OrdersState.page - 1),
                disabled=OrdersState.page <= 1,
                aria_label="Previous page",
            ),
            rx.foreach(
                OrdersState.page_numbers,
                lambda n: rx.button(
                    n,
                    size="1",
                    variant=rx.cond(n == OrdersState.page, "solid", "ghost"),
                    color_scheme=rx.cond(n == OrdersState.page, "orange", "gray"),
                    on_click=OrdersState.go_to(n),
                    aria_label="Page " + n.to_string(),
                    aria_current=rx.cond(n == OrdersState.page, "page", None),
                    min_width="24px",
                    style=NUMERIC,
                ),
            ),
            rx.icon_button(
                rx.icon("chevron-right", size=14),
                variant="outline",
                color_scheme="gray",
                size="1",
                on_click=OrdersState.go_to(OrdersState.page + 1),
                disabled=OrdersState.page >= OrdersState.total_pages,
                aria_label="Next page",
            ),
            spacing="1",
            align="center",
        ),
        justify="between",
        align="center",
        spacing="3",
        wrap="wrap",
        margin_top="12px",
    )


def orders_table() -> rx.Component:
    """The orders table.

    Returns:
        The table, or an empty state.
    """
    return rx.cond(
        OrdersState.page_rows.length() > 0,
        rx.table.root(
            rx.table.header(
                rx.table.row(
                    *[sort_header(*c) for c in COLUMNS],
                    rx.table.column_header_cell(
                        rx.el.span("Actions", style=SR_ONLY),
                        style={"width": "40px"},
                    ),
                ),
            ),
            rx.table.body(rx.foreach(OrdersState.page_rows, order_row)),
            size="1",
            variant="ghost",
            width="100%",
            style={"--table-cell-padding": "4px var(--space-3)"},
        ),
        rx.flex(
            rx.icon("search-x", size=20, color=MUTED),
            rx.text("No orders match these filters.", size="2", color=MUTED),
            direction="column",
            align="center",
            spacing="2",
            padding="48px 0",
        ),
    )


def new_order_dialog() -> rx.Component:
    """The new order dialog.

    Returns:
        The dialog.
    """
    errors = OrdersState.errors

    def error(field: str) -> rx.Component:
        return rx.cond(
            errors.contains(field),
            rx.text(errors[field], id=f"new-{field}-error", style=ERROR_STYLE),
        )

    return rx.dialog.root(
        rx.dialog.trigger(rx.button(rx.icon("plus", size=14), "New order")),
        rx.dialog.content(
            rx.dialog.title(
                "New order", size="5", weight="regular", margin_bottom="4px"
            ),
            rx.dialog.description(
                "Add a manual order. Fields marked * are required.",
                size="2",
                color=MUTED,
                margin_bottom="20px",
            ),
            rx.form(
                rx.flex(
                    rx.box(
                        field_label("Customer name", "new-customer", required=True),
                        rx.input(
                            id="new-customer",
                            name="customer",
                            placeholder="e.g. Ava Lindqvist",
                            auto_focus=True,
                            aria_invalid=errors.contains("customer"),
                            aria_describedby="new-customer-error",
                        ),
                        error("customer"),
                    ),
                    rx.grid(
                        rx.box(
                            field_label("Channel", "new-channel", required=True),
                            rx.select.root(
                                rx.select.trigger(
                                    id="new-channel",
                                    placeholder="Choose a channel",
                                    width="100%",
                                    aria_describedby="new-channel-error",
                                ),
                                rx.select.content(
                                    *[rx.select.item(c, value=c) for c in CHANNELS],
                                    position="popper",
                                    variant="soft",
                                ),
                                name="channel",
                            ),
                            error("channel"),
                        ),
                        rx.box(
                            field_label("Amount (USD)", "new-amount", required=True),
                            rx.input(
                                rx.input.slot("$"),
                                id="new-amount",
                                name="amount",
                                type="number",
                                step="0.01",
                                min="0",
                                placeholder="0.00",
                                aria_invalid=errors.contains("amount"),
                                aria_describedby="new-amount-error",
                            ),
                            error("amount"),
                        ),
                        columns=rx.breakpoints(initial="1", xs="2"),
                        gap="16px",
                    ),
                    rx.flex(
                        rx.switch(id="new-paid", name="paid", default_checked=True),
                        rx.box(
                            rx.el.label(
                                "Payment received",
                                html_for="new-paid",
                                style={"font_size": "14px", "font_weight": "500"},
                            ),
                            rx.text(
                                "Off creates the order as Pending.",
                                size="1",
                                color=MUTED,
                            ),
                        ),
                        spacing="3",
                        align="start",
                        padding="12px",
                        border=f"1px solid {BORDER}",
                        border_radius="2px",
                    ),
                    rx.flex(
                        rx.dialog.close(
                            rx.button(
                                "Cancel",
                                variant="outline",
                                color_scheme="gray",
                                type="button",
                            ),
                        ),
                        rx.button("Create order", type="submit"),
                        justify="end",
                        spacing="2",
                        margin_top="4px",
                    ),
                    direction="column",
                    gap="16px",
                ),
                on_submit=OrdersState.create_order,
                reset_on_submit=False,
                no_validate=True,
            ),
            max_width="480px",
        ),
        open=OrdersState.new_open,
        on_open_change=OrdersState.set_new_open,
    )


def detail(name: str, value: str | rx.Var | rx.Component) -> rx.Component:
    """One line of the order details.

    Args:
        name: The field's name.
        value: Its value.

    Returns:
        A data list item.
    """
    return rx.data_list.item(
        rx.data_list.label(name, style=LABEL_STYLE, min_width="96px"),
        rx.data_list.value(value),
        align="center",
    )


def view_dialog() -> rx.Component:
    """The order details dialog.

    Returns:
        The dialog.
    """
    o = OrdersState.viewing
    return rx.dialog.root(
        rx.dialog.content(
            rx.flex(
                rx.box(
                    label("Order"),
                    rx.dialog.title(o.id, size="6", weight="regular", margin="2px 0 0"),
                ),
                status_badge(o.status),
                justify="between",
                align="start",
            ),
            rx.dialog.description(
                "Placed on ", o.date, size="2", color=MUTED, margin="4px 0 20px"
            ),
            rx.data_list.root(
                detail("Customer", o.customer),
                detail("Channel", o.channel),
                detail("Date", o.date),
                detail("Total", rx.text(o.total_label, weight="medium", style=NUMERIC)),
                size="2",
                spacing="3",
            ),
            rx.flex(
                rx.dialog.close(
                    rx.button("Close", variant="outline", color_scheme="gray"),
                ),
                justify="end",
                margin_top="24px",
            ),
            max_width="420px",
        ),
        open=OrdersState.view_open,
        on_open_change=OrdersState.set_view_open,
    )


def delete_dialog() -> rx.Component:
    """The delete confirmation.

    Returns:
        The alert dialog.
    """
    return rx.alert_dialog.root(
        rx.alert_dialog.content(
            rx.alert_dialog.title(
                "Delete order ",
                OrdersState.pending_delete,
                "?",
                size="5",
                weight="regular",
            ),
            rx.alert_dialog.description(
                "The order is removed from the list. This can't be undone.",
                size="2",
                color=MUTED,
            ),
            rx.flex(
                rx.alert_dialog.cancel(
                    rx.button("Keep order", variant="outline", color_scheme="gray"),
                ),
                rx.alert_dialog.action(
                    rx.button(
                        "Delete order",
                        color_scheme="red",
                        on_click=OrdersState.confirm_delete,
                    ),
                ),
                justify="end",
                spacing="2",
                margin_top="20px",
            ),
            max_width="420px",
        ),
        open=OrdersState.delete_open,
        on_open_change=OrdersState.set_delete_open,
    )


def orders() -> rx.Component:
    """The orders page.

    Returns:
        The page.
    """
    return layout(
        rx.box(
            page_header(
                "Orders",
                "Every order across channels. Click a column to sort.",
                new_order_dialog(),
            ),
            panel(toolbar(), orders_table(), pagination()),
            view_dialog(),
            delete_dialog(),
        ),
        active="/orders",
    )
