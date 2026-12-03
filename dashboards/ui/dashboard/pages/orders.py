"""The orders page: a searchable, sortable, paged table with its dialogs."""

import reflex as rx
from dashboard.components import field, status_badge
from dashboard.data import CHANNELS, STATUSES, Order
from dashboard.layout import CARD_SIZE, layout, page_header
from dashboard.state import OrdersState

tokens = rx.ui.tokens
NUMERIC = {"font_variant_numeric": "tabular-nums", "text_align": "right"}

COLUMNS = [
    ("Order", "id", False),
    ("Customer", "customer", False),
    ("Date", "date", False),
    ("Channel", "channel", False),
    ("Status", "status", False),
    ("Total", "total", True),
]


def sort_header(label: str, key: str, numeric: bool) -> rx.Component:
    """A column header that sorts the table by its column.

    Args:
        label: The column's name.
        key: The field it sorts by.
        numeric: Whether the column is right aligned.

    Returns:
        The header cell.
    """
    sorted_here = OrdersState.sort_key == key
    return rx.ui.table.column_header_cell(
        rx.ui.button(
            label,
            rx.cond(
                sorted_here,
                rx.cond(
                    OrdersState.sort_desc,
                    rx.icon("arrow-down", size=14),
                    rx.icon("arrow-up", size=14),
                ),
                rx.icon("chevrons-up-down", size=14, style={"opacity": "0.45"}),
            ),
            variant="ghost",
            color_scheme="gray",
            size="1",
            on_click=OrdersState.sort_by(key),
            aria_label=f"Sort by {label.lower()}",
            style={"font_weight": "600", "color": tokens.gray[12]},
        ),
        custom_attrs={"aria-sort": OrdersState.aria_sort[key]},
        style={"text_align": "right"} if numeric else {},
    )


def row_actions(order: Order) -> rx.Component:
    """The actions menu of a row.

    Args:
        order: The row's order.

    Returns:
        The dropdown menu.
    """
    return rx.ui.dropdown_menu.root(
        rx.ui.dropdown_menu.trigger(
            rx.ui.icon_button(
                rx.icon("ellipsis", size=16),
                variant="ghost",
                color_scheme="gray",
                size="1",
                aria_label=f"Actions for order {order.id}",
            ),
        ),
        rx.ui.dropdown_menu.content(
            rx.ui.dropdown_menu.item(
                rx.icon("eye", size=16), "View", on_select=OrdersState.view(order.id)
            ),
            rx.ui.dropdown_menu.item(
                rx.icon("undo-2", size=16),
                "Refund",
                on_select=OrdersState.refund(order.id),
                disabled=order.status == "Refunded",
            ),
            rx.ui.dropdown_menu.separator(),
            rx.ui.dropdown_menu.item(
                rx.icon("trash-2", size=16),
                "Delete",
                color_scheme="red",
                on_select=OrdersState.ask_delete(order.id),
            ),
            align="end",
            size="1",
        ),
    )


def order_row(order: Order) -> rx.Component:
    """One row of the table.

    Args:
        order: The order.

    Returns:
        The row.
    """
    return rx.ui.table.row(
        rx.ui.table.row_header_cell(
            rx.ui.code(order.id, variant="ghost", size="2"),
            style={"white_space": "nowrap"},
        ),
        rx.ui.table.cell(
            rx.ui.flex(
                rx.ui.avatar(
                    fallback=order.initials, size="1", radius="full", variant="soft"
                ),
                rx.ui.flex(
                    rx.ui.text(order.customer, size="2", weight="medium"),
                    rx.ui.text(order.email, size="1", color_scheme="gray"),
                    direction="column",
                ),
                align="center",
                spacing="2",
            ),
            style={"white_space": "nowrap"},
        ),
        rx.ui.table.cell(order.date, style={"white_space": "nowrap"}),
        rx.ui.table.cell(order.channel, style={"white_space": "nowrap"}),
        rx.ui.table.cell(status_badge(order.status)),
        rx.ui.table.cell(
            f"${order.total:,.2f}", style={**NUMERIC, "font_weight": "500"}
        ),
        rx.ui.table.cell(
            row_actions(order),
            style={"text_align": "right", "width": "48px", "vertical_align": "middle"},
        ),
        align="center",
    )


def toolbar() -> rx.Component:
    """The search field and status filter.

    Returns:
        The toolbar.
    """
    return rx.ui.flex(
        rx.ui.text_field(
            rx.ui.text_field.slot(rx.icon("search", size=16)),
            value=OrdersState.search,
            on_change=OrdersState.set_search.debounce(200),
            placeholder="Search by order, customer or channel",
            aria_label="Search orders",
            type="search",
            style={"flex": "1", "min_width": "200px", "max_width": "380px"},
        ),
        rx.ui.select.root(
            rx.ui.select.trigger(
                aria_label="Filter by status", style={"min_width": "150px"}
            ),
            rx.ui.select.content(
                rx.ui.select.item("All statuses", value="all"),
                rx.ui.select.separator(),
                *[rx.ui.select.item(status, value=status) for status in STATUSES],
            ),
            value=OrdersState.status_filter,
            on_change=OrdersState.set_status_filter,
        ),
        rx.ui.spacer(),
        rx.ui.text(
            OrdersState.result_summary,
            size="2",
            color_scheme="gray",
            custom_attrs={"aria-live": "polite"},
        ),
        align="center",
        spacing="3",
        wrap="wrap",
    )


def orders_table() -> rx.Component:
    """The table of orders, with its pagination.

    Returns:
        The card holding them.
    """
    return rx.ui.card(
        rx.ui.flex(
            toolbar(),
            rx.ui.table.root(
                rx.ui.table.header(
                    rx.ui.table.row(
                        *[
                            sort_header(label, key, numeric)
                            for label, key, numeric in COLUMNS
                        ],
                        rx.ui.table.column_header_cell(
                            rx.ui.visually_hidden("Actions")
                        ),
                    ),
                ),
                rx.ui.table.body(rx.foreach(OrdersState.page_rows, order_row)),
                variant="ghost",
                size="2",
                aria_label="Orders",
                style={"width": "100%"},
            ),
            rx.cond(
                OrdersState.filtered.length() == 0,
                rx.ui.flex(
                    rx.icon("package-search", size=28, style={"opacity": "0.5"}),
                    rx.ui.text(
                        "No orders match your filters.", size="2", color_scheme="gray"
                    ),
                    rx.ui.button(
                        "Clear filters",
                        variant="soft",
                        size="1",
                        on_click=[
                            OrdersState.set_search(""),
                            OrdersState.set_status_filter("all"),
                        ],
                    ),
                    direction="column",
                    align="center",
                    spacing="2",
                    style={"padding": "32px 0"},
                ),
            ),
            rx.ui.flex(
                rx.ui.pagination(
                    page=OrdersState.page,
                    page_count=OrdersState.page_count,
                    on_page_change=OrdersState.set_page,
                    siblings=1,
                    size="1",
                    variant="soft",
                    aria_label="Orders pages",
                ),
                justify="end",
            ),
            direction="column",
            spacing="4",
        ),
        size=CARD_SIZE,
    )


def new_order_dialog() -> rx.Component:
    """The "New order" button and its dialog.

    Returns:
        The dialog with its trigger.
    """
    errors = OrdersState.form_errors

    def invalid(key: str) -> dict:
        return {
            "aria-invalid": rx.cond(errors.contains(key), "true", "false"),
            "aria-describedby": f"order-{key}-error",
        }

    return rx.ui.dialog.root(
        rx.ui.dialog.trigger(
            rx.ui.button(rx.icon("plus", size=16), "New order", size="2"),
        ),
        rx.ui.dialog.content(
            rx.ui.dialog.title("New order"),
            rx.ui.dialog.description(
                "Record an order taken outside the store. It's added to the top of the table.",
                size="2",
                color_scheme="gray",
            ),
            rx.ui.form(
                rx.ui.flex(
                    field(
                        "Customer name",
                        rx.ui.input(
                            id="order-customer",
                            value=OrdersState.form_customer,
                            on_change=OrdersState.set_form_customer,
                            placeholder="Ada Lovelace",
                            auto_complete="off",
                            custom_attrs=invalid("customer"),
                        ),
                        "order-customer",
                        errors.get("customer", ""),
                    ),
                    rx.ui.grid(
                        field(
                            "Channel",
                            rx.ui.select.root(
                                rx.ui.select.trigger(
                                    id="order-channel",
                                    placeholder="Choose a channel",
                                    custom_attrs=invalid("channel"),
                                    style={"width": "100%"},
                                ),
                                rx.ui.select.content(*[
                                    rx.ui.select.item(c, value=c) for c in CHANNELS
                                ]),
                                value=OrdersState.form_channel,
                                on_change=OrdersState.set_form_channel,
                            ),
                            "order-channel",
                            errors.get("channel", ""),
                        ),
                        field(
                            "Amount",
                            rx.ui.text_field(
                                rx.ui.text_field.slot("$"),
                                id="order-amount",
                                type="number",
                                min=0,
                                step="0.01",
                                input_mode="decimal",
                                value=OrdersState.form_amount,
                                on_change=OrdersState.set_form_amount,
                                placeholder="0.00",
                                custom_attrs=invalid("amount"),
                            ),
                            "order-amount",
                            errors.get("amount", ""),
                        ),
                        columns=rx.breakpoints(initial="1", xs="2"),
                        spacing="4",
                    ),
                    rx.ui.card(
                        rx.ui.flex(
                            rx.ui.flex(
                                rx.ui.label("Paid", html_for="order-paid", size="2"),
                                rx.ui.text(
                                    "Unpaid orders are recorded as Pending.",
                                    size="1",
                                    color_scheme="gray",
                                ),
                                direction="column",
                            ),
                            rx.ui.switch(
                                id="order-paid",
                                checked=OrdersState.form_paid,
                                on_change=OrdersState.set_form_paid,
                            ),
                            justify="between",
                            align="center",
                        ),
                        size="1",
                        variant="surface",
                    ),
                    rx.ui.flex(
                        rx.ui.dialog.close(
                            rx.ui.button(
                                "Cancel",
                                variant="soft",
                                color_scheme="gray",
                                type="button",
                            ),
                        ),
                        rx.ui.button("Create order", type="submit"),
                        justify="end",
                        spacing="3",
                    ),
                    direction="column",
                    spacing="4",
                    style={"margin_top": tokens.space[4]},
                ),
                on_submit=OrdersState.submit_order,
                no_validate=True,
            ),
            style={"max_width": "480px"},
        ),
        open=OrdersState.form_open,
        on_open_change=OrdersState.set_form_open,
    )


def view_dialog() -> rx.Component:
    """The details of the selected order.

    Returns:
        The dialog.
    """
    order = OrdersState.selected
    return rx.ui.dialog.root(
        rx.ui.dialog.content(
            rx.ui.flex(
                rx.ui.dialog.title("Order ", order.id, style={"margin": "0"}),
                status_badge(order.status),
                align="center",
                spacing="3",
            ),
            rx.ui.dialog.description(
                "Placed on ",
                order.date,
                " via ",
                order.channel,
                ".",
                size="2",
                color_scheme="gray",
            ),
            rx.ui.data_list.root(
                rx.ui.data_list.item(
                    rx.ui.data_list.label("Customer"),
                    rx.ui.data_list.value(order.customer),
                ),
                rx.ui.data_list.item(
                    rx.ui.data_list.label("Email"), rx.ui.data_list.value(order.email)
                ),
                rx.ui.data_list.item(
                    rx.ui.data_list.label("Channel"),
                    rx.ui.data_list.value(order.channel),
                ),
                rx.ui.data_list.item(
                    rx.ui.data_list.label("Total"),
                    rx.ui.data_list.value(f"${order.total:,.2f}"),
                ),
                style={"margin": f"{tokens.space[4]} 0"},
            ),
            rx.ui.flex(
                rx.ui.dialog.close(
                    rx.ui.button("Close", variant="soft", color_scheme="gray")
                ),
                justify="end",
            ),
            style={"max_width": "440px"},
        ),
        open=OrdersState.view_open,
        on_open_change=OrdersState.set_view_open,
    )


def delete_dialog() -> rx.Component:
    """The confirmation before deleting an order.

    Returns:
        The alert dialog.
    """
    order = OrdersState.selected
    return rx.ui.alert_dialog.root(
        rx.ui.alert_dialog.content(
            rx.ui.alert_dialog.title("Delete order ", order.id, "?"),
            rx.ui.alert_dialog.description(
                "The order from ",
                order.customer,
                " (",
                f"${order.total:,.2f}",
                ") will be removed from the table. This can't be undone.",
                size="2",
            ),
            rx.ui.flex(
                rx.ui.alert_dialog.cancel(
                    rx.ui.button("Cancel", variant="soft", color_scheme="gray"),
                ),
                rx.ui.alert_dialog.action(
                    rx.ui.button(
                        "Delete order",
                        color_scheme="red",
                        on_click=OrdersState.confirm_delete,
                    ),
                ),
                justify="end",
                spacing="3",
                style={"margin_top": tokens.space[4]},
            ),
            style={"max_width": "420px"},
        ),
        open=OrdersState.delete_open,
        on_open_change=OrdersState.set_delete_open,
    )


@rx.page(route="/orders", title="Orders · Northwind Ops")
def orders() -> rx.Component:
    """The orders page.

    Returns:
        The page.
    """
    return layout(
        "/orders",
        page_header(
            "Orders", "Search, sort and manage every order.", new_order_dialog()
        ),
        orders_table(),
        view_dialog(),
        delete_dialog(),
    )
