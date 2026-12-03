"""The orders page: a searchable, sortable, paged table and the order dialogs."""

import reflex as rx
from dashboard import data
from dashboard.layout import page
from dashboard.pages.overview import status_badge
from dashboard.state import OrdersState

tokens = rx.ui.tokens

# A style breakpoint: sm is 48em = 768px.
WIDE_ONLY = rx.breakpoints(initial="none", sm="table-cell")

COLUMNS = [
    ("Order", "id"),
    ("Customer", "customer"),
    ("Date", "date"),
    ("Channel", "channel"),
    ("Status", "status"),
    ("Total", "total"),
]


def sort_header(label: str, key: str) -> rx.Component:
    """A column header that sorts the table by its column.

    Args:
        label: The name of the column.
        key: The field it sorts by.

    Returns:
        The header cell.
    """
    active = OrdersState.sort_by == key
    return rx.ui.table.column_header_cell(
        rx.ui.button(
            label,
            rx.cond(
                active,
                rx.cond(
                    OrdersState.sort_desc,
                    rx.icon("arrow-down", size=14),
                    rx.icon("arrow-up", size=14),
                ),
                rx.icon("arrow-up-down", size=14, opacity=0.4),
            ),
            on_click=OrdersState.sort(key),
            variant="ghost",
            color_scheme="gray",
            high_contrast=True,
            size="1",
            style={
                "font_weight": "600",
                "flex_direction": "row-reverse" if key == "total" else "row",
            },
        ),
        aria_sort=rx.cond(
            active, rx.cond(OrdersState.sort_desc, "descending", "ascending"), "none"
        ),
        justify="end" if key == "total" else "start",
        style={
            "white_space": "nowrap",
            **({"display": WIDE_ONLY} if key == "channel" else {}),
        },
    )


def row_actions(order: rx.Var) -> rx.Component:
    """The menu of actions of one order.

    Args:
        order: The order.

    Returns:
        The menu.
    """
    return rx.ui.dropdown_menu.root(
        rx.ui.dropdown_menu.trigger(
            rx.ui.icon_button(
                rx.icon("ellipsis", size=16),
                variant="ghost",
                color_scheme="gray",
                size="1",
                aria_label="Actions for order " + order.id,
            ),
        ),
        rx.ui.dropdown_menu.content(
            rx.ui.dropdown_menu.item(
                rx.icon("eye", size=14), "View", on_click=OrdersState.view(order.id)
            ),
            rx.ui.dropdown_menu.item(
                rx.icon("rotate-ccw", size=14),
                "Refund",
                disabled=order.status != "Paid",
                on_click=OrdersState.refund(order.id),
            ),
            rx.ui.dropdown_menu.separator(),
            rx.ui.dropdown_menu.item(
                rx.icon("trash-2", size=14),
                "Delete",
                color_scheme="red",
                on_click=OrdersState.ask_delete(order.id),
            ),
            align="end",
        ),
    )


def order_row(order: rx.Var) -> rx.Component:
    """One row of the table.

    Args:
        order: The order.

    Returns:
        The row.
    """
    return rx.ui.table.row(
        rx.ui.table.row_header_cell(
            rx.ui.text(order.id, weight="medium", style={"white_space": "nowrap"})
        ),
        rx.ui.table.cell(
            rx.ui.flex(
                rx.ui.avatar(
                    fallback=order.initials, size="1", radius="full", variant="soft"
                ),
                rx.ui.text(order.customer, style={"white_space": "nowrap"}),
                align="center",
                spacing="2",
            )
        ),
        rx.ui.table.cell(order.date, style={"white_space": "nowrap"}),
        rx.ui.table.cell(
            order.channel, style={"white_space": "nowrap", "display": WIDE_ONLY}
        ),
        rx.ui.table.cell(status_badge(order.status)),
        rx.ui.table.cell(
            order.total_label,
            justify="end",
            style={"font_variant_numeric": "tabular-nums", "white_space": "nowrap"},
        ),
        rx.ui.table.cell(row_actions(order), justify="end"),
        align="center",
    )


def toolbar() -> rx.Component:
    """The search and the status filter.

    Returns:
        The toolbar.
    """
    return rx.ui.flex(
        rx.ui.input(
            rx.ui.input.slot(rx.icon("search", size=16)),
            value=OrdersState.search,
            on_change=OrdersState.set_search.debounce(200),
            placeholder="Search by order, customer or channel",
            aria_label="Search orders",
            type="search",
            style={"flex": "1", "min_width": "200px", "max_width": "360px"},
        ),
        rx.ui.select.root(
            rx.ui.select.trigger(
                aria_label="Filter by status", style={"min_width": "140px"}
            ),
            rx.ui.select.content(
                rx.ui.select.item("All statuses", value="All"),
                rx.ui.select.separator(),
                *(rx.ui.select.item(s, value=s) for s in data.STATUSES),
            ),
            value=OrdersState.status,
            on_change=OrdersState.set_status,
        ),
        rx.ui.spacer(),
        rx.ui.text(OrdersState.range_label, size="2", color_scheme="gray"),
        align="center",
        spacing="3",
        wrap="wrap",
    )


def pagination() -> rx.Component:
    """The buttons that move between pages.

    Returns:
        The pagination bar.
    """
    return rx.el.nav(
        rx.ui.flex(
            rx.ui.text(
                "Page ",
                OrdersState.page,
                " of ",
                OrdersState.page_count,
                size="2",
                color_scheme="gray",
            ),
            rx.ui.flex(
                rx.ui.icon_button(
                    rx.icon("chevrons-left", size=16),
                    variant="soft",
                    color_scheme="gray",
                    aria_label="First page",
                    disabled=OrdersState.page <= 1,
                    on_click=OrdersState.go(1),
                ),
                rx.ui.button(
                    rx.icon("chevron-left", size=16),
                    "Previous",
                    variant="soft",
                    color_scheme="gray",
                    disabled=OrdersState.page <= 1,
                    on_click=OrdersState.go(OrdersState.page - 1),
                ),
                rx.ui.button(
                    "Next",
                    rx.icon("chevron-right", size=16),
                    variant="soft",
                    color_scheme="gray",
                    disabled=OrdersState.page >= OrdersState.page_count,
                    on_click=OrdersState.go(OrdersState.page + 1),
                ),
                rx.ui.icon_button(
                    rx.icon("chevrons-right", size=16),
                    variant="soft",
                    color_scheme="gray",
                    aria_label="Last page",
                    disabled=OrdersState.page >= OrdersState.page_count,
                    on_click=OrdersState.go(OrdersState.page_count),
                ),
                spacing="2",
            ),
            justify="between",
            align="center",
            wrap="wrap",
            spacing="3",
        ),
        aria_label="Pagination",
    )


def field(label: str, control: rx.Component, error_key: str, html_id: str):
    """A labelled control with its error message.

    Args:
        label: The label.
        control: The control.
        error_key: The key of its error in the state.
        html_id: The id of the control.

    Returns:
        The field.
    """
    return rx.ui.flex(
        rx.ui.text(label, as_="label", html_for=html_id, size="2", weight="medium"),
        control,
        rx.cond(
            OrdersState.errors.contains(error_key),
            rx.ui.text(
                OrdersState.errors[error_key],
                size="1",
                color_scheme="red",
                id=f"{html_id}-error",
                role="alert",
            ),
        ),
        direction="column",
        spacing="1",
    )


def new_order_dialog() -> rx.Component:
    """The button and dialog that create an order.

    Returns:
        The dialog with its trigger.
    """
    return rx.ui.dialog.root(
        rx.ui.dialog.trigger(
            rx.ui.button(rx.icon("plus", size=16), "New order"),
        ),
        rx.ui.dialog.content(
            rx.ui.dialog.title("New order"),
            rx.ui.dialog.description(
                "Add an order by hand. It appears at the top of the table.",
                size="2",
                color_scheme="gray",
            ),
            rx.ui.form(
                rx.ui.flex(
                    field(
                        "Customer name",
                        rx.ui.input(
                            id="new-customer",
                            name="customer",
                            placeholder="e.g. Ava Thompson",
                            value=OrdersState.customer,
                            on_change=OrdersState.set_customer,
                            aria_invalid=OrdersState.errors.contains("customer"),
                            aria_describedby="new-customer-error",
                        ),
                        "customer",
                        "new-customer",
                    ),
                    rx.ui.grid(
                        field(
                            "Channel",
                            rx.ui.select.root(
                                rx.ui.select.trigger(
                                    placeholder="Choose a channel",
                                    id="new-channel",
                                    aria_invalid=OrdersState.errors.contains("channel"),
                                ),
                                rx.ui.select.content(
                                    *(
                                        rx.ui.select.item(c, value=c)
                                        for c in data.CHANNELS
                                    ),
                                ),
                                # The placeholder shows only for null, not "": cast so
                                # the str prop takes it.
                                value=rx.cond(
                                    OrdersState.channel != "",
                                    OrdersState.channel,
                                    rx.Var.create(None),
                                ).to(str),
                                on_change=OrdersState.set_channel,
                            ),
                            "channel",
                            "new-channel",
                        ),
                        field(
                            "Amount (USD)",
                            rx.ui.input(
                                rx.ui.input.slot("$"),
                                id="new-amount",
                                name="amount",
                                type="number",
                                min="0",
                                step="0.01",
                                placeholder="0.00",
                                value=OrdersState.amount,
                                on_change=OrdersState.set_amount,
                                aria_invalid=OrdersState.errors.contains("amount"),
                                aria_describedby="new-amount-error",
                            ),
                            "amount",
                            "new-amount",
                        ),
                        columns=rx.breakpoints(initial="1", sm="2"),
                        spacing="3",
                    ),
                    rx.ui.text(
                        rx.ui.flex(
                            rx.ui.switch(
                                checked=OrdersState.paid, on_change=OrdersState.set_paid
                            ),
                            "Payment received",
                            spacing="2",
                            align="center",
                        ),
                        as_="label",
                        size="2",
                    ),
                    rx.ui.flex(
                        rx.ui.dialog.close(
                            rx.ui.button(
                                "Cancel",
                                variant="soft",
                                color_scheme="gray",
                                type="button",
                            )
                        ),
                        rx.ui.button("Create order", type="submit"),
                        justify="end",
                        spacing="3",
                        style={"margin_top": tokens.space[2]},
                    ),
                    direction="column",
                    spacing="4",
                    style={"margin_top": tokens.space[4]},
                ),
                on_submit=OrdersState.create_order,
                no_validate=True,
            ),
            style={"max_width": "480px"},
        ),
        open=OrdersState.form_open,
        on_open_change=OrdersState.set_form_open,
    )


def detail(label: str, value: rx.Component | rx.Var) -> rx.Component:
    """One line of the order details.

    Args:
        label: What the value is.
        value: The value.

    Returns:
        The data list item.
    """
    return rx.ui.data_list.item(
        rx.ui.data_list.label(label),
        rx.ui.data_list.value(value),
    )


def view_dialog() -> rx.Component:
    """The dialog that shows one order.

    Returns:
        The dialog.
    """
    order = OrdersState.viewing
    return rx.ui.dialog.root(
        rx.ui.dialog.content(
            rx.cond(
                order,
                rx.ui.flex(
                    rx.ui.dialog.title("Order " + order.id),
                    rx.ui.dialog.description(
                        "Placed on " + order.date, size="2", color_scheme="gray"
                    ),
                    rx.ui.data_list.root(
                        detail("Customer", order.customer),
                        detail("Channel", order.channel),
                        detail("Status", status_badge(order.status)),
                        detail("Total", order.total_label),
                    ),
                    rx.ui.flex(
                        rx.ui.dialog.close(rx.ui.button("Close", variant="soft")),
                        justify="end",
                    ),
                    direction="column",
                    spacing="4",
                ),
            ),
            style={"max_width": "420px"},
        ),
        open=order.is_not_none(),
        on_open_change=OrdersState.close_view,
    )


def delete_dialog() -> rx.Component:
    """The confirmation before an order is deleted.

    Returns:
        The alert dialog.
    """
    return rx.ui.alert_dialog.root(
        rx.ui.alert_dialog.content(
            rx.ui.alert_dialog.title("Delete order " + OrdersState.deleting + "?"),
            rx.ui.alert_dialog.description(
                "The order is removed from the table. This cannot be undone.",
                size="2",
            ),
            rx.ui.flex(
                rx.ui.alert_dialog.cancel(
                    rx.ui.button("Cancel", variant="soft", color_scheme="gray")
                ),
                rx.ui.alert_dialog.action(
                    rx.ui.button(
                        "Delete order",
                        color_scheme="red",
                        on_click=OrdersState.confirm_delete,
                    )
                ),
                spacing="3",
                justify="end",
                style={"margin_top": tokens.space[4]},
            ),
            style={"max_width": "420px"},
        ),
        open=OrdersState.deleting != "",
        on_open_change=OrdersState.cancel_delete,
    )


@page("Orders", "Search, filter and manage every order.", new_order_dialog())
def orders() -> rx.Component:
    """The orders page.

    Returns:
        The body of the page.
    """
    return rx.ui.card(
        rx.ui.flex(
            toolbar(),
            rx.ui.box(
                rx.ui.table.root(
                    rx.ui.table.header(
                        rx.ui.table.row(
                            *(sort_header(*column) for column in COLUMNS),
                            rx.ui.table.column_header_cell(
                                rx.el.span(
                                    "Actions",
                                    style={
                                        "position": "absolute",
                                        "width": "1px",
                                        "height": "1px",
                                        "overflow": "hidden",
                                        "clip_path": "inset(50%)",
                                    },
                                )
                            ),
                        ),
                    ),
                    rx.ui.table.body(rx.foreach(OrdersState.page_rows, order_row)),
                    size="2",
                    variant="ghost",
                ),
                rx.cond(
                    OrdersState.page_rows.length() == 0,
                    rx.ui.flex(
                        rx.icon("search-x", size=28, opacity=0.5),
                        rx.ui.text(
                            "No orders match your filters.", color_scheme="gray"
                        ),
                        direction="column",
                        align="center",
                        spacing="2",
                        style={"padding": tokens.space[8]},
                    ),
                ),
                style={"overflow_x": "auto"},
            ),
            pagination(),
            view_dialog(),
            delete_dialog(),
            direction="column",
            spacing="4",
        ),
        size="2",
    )
