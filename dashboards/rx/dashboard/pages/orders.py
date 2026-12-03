"""Orders page."""

import reflex as rx

from dashboard.components import field, page_header, shell, status_badge
from dashboard.data import CHANNELS, STATUSES, Order
from dashboard.state import OrdersState, SettingsState

# Date and channel are hidden below 62em so status and total fit on small screens.
WIDE_ONLY = ["none", "none", "none", "table-cell"]
# Below 48em the customer moves under the order id.
CUSTOMER_COLUMN = ["none", "none", "table-cell"]
CUSTOMER_INLINE = ["block", "block", "none"]
# Dialog descriptions take no Text props (size, color_scheme), so style them directly.
DESCRIPTION = {
    "font_size": "var(--font-size-2)",
    "line_height": "var(--line-height-2)",
    "color": rx.color("gray", 11),
    "margin_bottom": "16px",
}
COLUMNS = [
    ("Order", "id"),
    ("Customer", "customer"),
    ("Date", "date"),
    ("Channel", "channel"),
    ("Status", "status"),
    ("Total", "total"),
]


def _header_cell(label: str, key: str) -> rx.Component:
    sorted_here = OrdersState.sort_key == key
    return rx.table.column_header_cell(
        rx.button(
            label,
            rx.cond(
                sorted_here,
                rx.cond(
                    OrdersState.sort_desc,
                    rx.icon("arrow-down", size=14),
                    rx.icon("arrow-up", size=14),
                ),
                rx.icon("chevrons-up-down", size=14, opacity=0.4),
            ),
            on_click=OrdersState.sort_by(key),
            variant="ghost",
            color_scheme="gray",
            size="1",
            high_contrast=sorted_here,
            aria_label=f"Sort by {label.lower()}",
            margin_x="-8px",
        ),
        aria_sort=rx.cond(
            sorted_here,
            rx.cond(OrdersState.sort_desc, "descending", "ascending"),
            "none",
        ),
        justify="end" if key == "total" else "start",
        white_space="nowrap",
        display=(
            WIDE_ONLY
            if key in {"date", "channel"}
            else CUSTOMER_COLUMN
            if key == "customer"
            else None
        ),
    )


def _actions(order: Order) -> rx.Component:
    return rx.dropdown_menu.root(
        rx.dropdown_menu.trigger(
            rx.icon_button(
                rx.icon("ellipsis", size=16),
                variant="ghost",
                color_scheme="gray",
                size="1",
                aria_label="Actions for order " + order.id,
            )
        ),
        rx.dropdown_menu.content(
            rx.dropdown_menu.item(
                rx.icon("eye", size=14), "View", on_click=OrdersState.view(order.id)
            ),
            rx.dropdown_menu.item(
                rx.icon("rotate-ccw", size=14),
                "Refund",
                on_click=OrdersState.refund(order.id),
                disabled=order.status != "Paid",
            ),
            rx.dropdown_menu.separator(),
            rx.dropdown_menu.item(
                rx.icon("trash-2", size=14),
                "Delete",
                color="red",
                on_click=OrdersState.ask_delete(order.id),
            ),
            align="end",
        ),
    )


def _row(order: Order) -> rx.Component:
    return rx.table.row(
        rx.table.row_header_cell(
            rx.text(order.id, weight="medium", as_="div"),
            rx.text(
                order.customer,
                size="1",
                color_scheme="gray",
                as_="div",
                display=CUSTOMER_INLINE,
            ),
            white_space="nowrap",
        ),
        rx.table.cell(order.customer, white_space="nowrap", display=CUSTOMER_COLUMN),
        rx.table.cell(order.date_label, white_space="nowrap", display=WIDE_ONLY),
        rx.table.cell(order.channel, white_space="nowrap", display=WIDE_ONLY),
        rx.table.cell(status_badge(order.status)),
        rx.table.cell(order.total_label, justify="end", white_space="nowrap"),
        rx.table.cell(_actions(order), justify="end"),
        align="center",
    )


def _toolbar() -> rx.Component:
    return rx.flex(
        rx.input(
            rx.input.slot(rx.icon("search", size=16)),
            rx.cond(
                OrdersState.search != "",
                rx.input.slot(
                    rx.icon_button(
                        rx.icon("x", size=14),
                        variant="ghost",
                        color_scheme="gray",
                        size="1",
                        on_click=OrdersState.set_search(""),
                        aria_label="Clear search",
                    )
                ),
            ),
            placeholder="Search by order, customer or channel",
            value=OrdersState.search,
            on_change=OrdersState.set_search,
            aria_label="Search orders",
            flex="1",
            min_width="200px",
            max_width=["100%", "100%", "360px"],
        ),
        rx.select.root(
            rx.select.trigger(aria_label="Filter by status", min_width="150px"),
            rx.select.content(
                rx.select.item("All statuses", value="all"),
                rx.select.separator(),
                *[rx.select.item(s, value=s) for s in STATUSES],
            ),
            value=OrdersState.status_filter,
            on_change=OrdersState.set_status_filter,
        ),
        spacing="3",
        wrap="wrap",
        width="100%",
    )


def _pagination() -> rx.Component:
    return rx.flex(
        rx.text(
            OrdersState.range_label, size="2", color_scheme="gray", aria_live="polite"
        ),
        rx.flex(
            rx.icon_button(
                rx.icon("chevron-left", size=16),
                on_click=OrdersState.go_to(OrdersState.current_page - 1),
                disabled=OrdersState.current_page <= 1,
                variant="soft",
                color_scheme="gray",
                aria_label="Previous page",
            ),
            rx.foreach(
                rx.Var.range(1, OrdersState.page_count + 1),
                lambda n: rx.button(
                    n,
                    on_click=OrdersState.go_to(n),
                    variant=rx.cond(n == OrdersState.current_page, "solid", "soft"),
                    color_scheme=rx.cond(
                        n == OrdersState.current_page, "indigo", "gray"
                    ),
                    aria_label="Page " + n.to_string(),
                    aria_current=rx.cond(
                        n == OrdersState.current_page, "page", "false"
                    ),
                    min_width="32px",
                    padding_x="8px",
                ),
            ),
            rx.icon_button(
                rx.icon("chevron-right", size=16),
                on_click=OrdersState.go_to(OrdersState.current_page + 1),
                disabled=OrdersState.current_page >= OrdersState.page_count,
                variant="soft",
                color_scheme="gray",
                aria_label="Next page",
            ),
            spacing="1",
            align="center",
        ),
        justify="between",
        align="center",
        spacing="3",
        wrap="wrap",
        width="100%",
    )


def _error(key: str) -> rx.Component:
    return rx.cond(
        OrdersState.form_errors.contains(key),
        rx.text(
            OrdersState.form_errors[key],
            size="1",
            color_scheme="red",
            id=f"{key}-error",
        ),
    )


def _new_order_dialog() -> rx.Component:
    invalid = OrdersState.form_errors.contains
    return rx.dialog.root(
        rx.dialog.trigger(rx.button(rx.icon("plus", size=16), "New order")),
        rx.dialog.content(
            rx.dialog.title("New order"),
            rx.dialog.description(
                "Record an order taken outside the online store.",
                **DESCRIPTION,
            ),
            rx.form(
                rx.flex(
                    field(
                        "Customer name",
                        rx.input(
                            id="new-customer",
                            name="customer",
                            placeholder="e.g. Ava Patel",
                            auto_focus=True,
                            aria_invalid=rx.cond(invalid("customer"), "true", "false"),
                            aria_describedby="customer-error",
                        ),
                        "new-customer",
                        _error("customer"),
                    ),
                    field(
                        "Channel",
                        rx.select.root(
                            rx.select.trigger(
                                id="new-channel", placeholder="Choose a channel"
                            ),
                            rx.select.content(*[
                                rx.select.item(c, value=c) for c in CHANNELS
                            ]),
                            name="channel",
                            default_value="Online store",
                        ),
                        "new-channel",
                        _error("channel"),
                    ),
                    field(
                        "Amount (USD)",
                        rx.input(
                            rx.input.slot("$"),
                            id="new-amount",
                            name="amount",
                            type="number",
                            min="0",
                            step="0.01",
                            placeholder="0.00",
                            input_mode="decimal",
                            aria_invalid=rx.cond(invalid("amount"), "true", "false"),
                            aria_describedby="amount-error",
                        ),
                        "new-amount",
                        _error("amount"),
                    ),
                    rx.el.label(
                        rx.flex(
                            rx.switch(name="paid", default_checked=True),
                            rx.box(
                                rx.text("Paid", size="2", weight="medium", as_="div"),
                                rx.text(
                                    "Payment has been captured.",
                                    size="1",
                                    color_scheme="gray",
                                    as_="div",
                                ),
                            ),
                            align="center",
                            spacing="3",
                        ),
                    ),
                    rx.flex(
                        rx.dialog.close(
                            rx.button(
                                "Cancel",
                                variant="soft",
                                color_scheme="gray",
                                type="button",
                            )
                        ),
                        rx.button("Create order", type="submit"),
                        justify="end",
                        spacing="3",
                        margin_top="8px",
                    ),
                    direction="column",
                    spacing="4",
                ),
                on_submit=OrdersState.create_order,
                reset_on_submit=False,
            ),
            max_width="460px",
        ),
        open=OrdersState.new_open,
        on_open_change=OrdersState.set_new_open,
    )


def _detail(label: str, value: rx.Component | rx.Var) -> rx.Component:
    return rx.data_list.item(rx.data_list.label(label), rx.data_list.value(value))


def _view_dialog() -> rx.Component:
    order = OrdersState.selected
    return rx.dialog.root(
        rx.dialog.content(
            rx.dialog.title(rx.cond(order, "Order " + order.id, "Order")),
            rx.dialog.description("Order details", **DESCRIPTION),
            rx.cond(
                order,
                rx.data_list.root(
                    _detail("Customer", order.customer),
                    _detail("Date", order.date_label),
                    _detail("Channel", order.channel),
                    _detail("Status", status_badge(order.status)),
                    _detail("Total", rx.text(order.total_label, weight="bold")),
                ),
            ),
            rx.flex(
                rx.dialog.close(
                    rx.button("Close", variant="soft", color_scheme="gray")
                ),
                justify="end",
                margin_top="20px",
            ),
            max_width="420px",
        ),
        open=OrdersState.view_open,
        on_open_change=OrdersState.set_view_open,
    )


def _delete_dialog() -> rx.Component:
    return rx.alert_dialog.root(
        rx.alert_dialog.content(
            rx.alert_dialog.title("Delete order " + OrdersState.delete_id + "?"),
            rx.alert_dialog.description(
                "The order is removed from the table. This can't be undone.",
                **DESCRIPTION,
            ),
            rx.flex(
                rx.alert_dialog.cancel(
                    rx.button("Cancel", variant="soft", color_scheme="gray")
                ),
                rx.alert_dialog.action(
                    rx.button(
                        "Delete order",
                        color_scheme="red",
                        on_click=OrdersState.confirm_delete,
                    )
                ),
                justify="end",
                spacing="3",
                margin_top="16px",
            ),
            max_width="420px",
        ),
        open=OrdersState.delete_id != "",
        on_open_change=OrdersState.cancel_delete,
    )


@shell
def orders() -> rx.Component:
    """The orders page body.

    Returns:
        The page.
    """
    return rx.fragment(
        page_header(
            "Orders", "Search, filter and manage every order.", _new_order_dialog()
        ),
        rx.card(
            rx.flex(
                _toolbar(),
                rx.box(
                    rx.table.root(
                        rx.table.header(
                            rx.table.row(
                                *[_header_cell(label, key) for label, key in COLUMNS],
                                rx.table.column_header_cell(
                                    rx.text(
                                        "Actions",
                                        style={
                                            "position": "absolute",
                                            "width": "1px",
                                            "height": "1px",
                                            "overflow": "hidden",
                                            "clip": "rect(0 0 0 0)",
                                        },
                                    )
                                ),
                            )
                        ),
                        rx.table.body(rx.foreach(OrdersState.page_rows, _row)),
                        variant="ghost",
                        size=SettingsState.table_size,
                        width="100%",
                    ),
                    rx.cond(
                        OrdersState.match_count == 0,
                        rx.flex(
                            rx.icon("search-x", size=28, color=rx.color("gray", 9)),
                            rx.text(
                                "No orders match your filters.",
                                size="2",
                                color_scheme="gray",
                            ),
                            direction="column",
                            align="center",
                            spacing="2",
                            padding="40px",
                        ),
                    ),
                    overflow_x="auto",
                    width="100%",
                ),
                _pagination(),
                direction="column",
                spacing="4",
            ),
        ),
        _view_dialog(),
        _delete_dialog(),
    )
