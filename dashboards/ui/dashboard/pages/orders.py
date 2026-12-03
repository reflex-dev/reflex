"""The orders page: a searchable, sortable, paginated table."""

import reflex as rx
from reflex.vars import ObjectVar
from reflex_components_ui.style import StyleProps

from dashboard.components import layout, page_header, status_badge
from dashboard.data import CHANNELS, STATUSES, Order
from dashboard.state import OrdersState

t = rx.ui.tokens
DESC: StyleProps = {"font_size": t.font_size[2], "color": t.gray[11]}

COLUMNS = [
    ("id", "Order", "start"),
    ("customer", "Customer", "start"),
    ("date", "Date", "start"),
    ("channel", "Channel", "start"),
    ("status", "Status", "start"),
    ("total", "Total", "end"),
]


def sort_header(key: str, label: str, justify: str) -> rx.Component:
    """A column header that sorts the table when pressed.

    Args:
        key: The column's field.
        label: The header text.
        justify: Where the text sits in the cell.

    Returns:
        The header cell.
    """
    active = OrdersState.sort_key == key
    icon = rx.cond(
        active,
        rx.cond(
            OrdersState.sort_desc,
            rx.icon("arrow-down", size=14, aria_hidden="true"),
            rx.icon("arrow-up", size=14, aria_hidden="true"),
        ),
        rx.icon("arrow-up-down", size=14, aria_hidden="true", opacity=0.4),
    )
    return rx.ui.table.column_header_cell(
        rx.ui.button(
            label,
            icon,
            variant="ghost",
            color_scheme="gray",
            size="1",
            high_contrast=True,
            on_click=OrdersState.sort_by(key),
            aria_label=f"Sort by {label}",
            style={"font_weight": t.font_weight.medium, "margin": "0 -8px"},
        ),
        justify=justify,  # pyright: ignore[reportArgumentType]
        aria_sort=rx.cond(
            active, rx.cond(OrdersState.sort_desc, "descending", "ascending"), "none"
        ),
        style={"white_space": "nowrap"},
    )


def row_actions(order: ObjectVar[Order]) -> rx.Component:
    """The actions menu of a row.

    Args:
        order: The row's order.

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
                aria_label=f"Actions for order {order.id}",
            ),
        ),
        rx.ui.dropdown_menu.content(
            rx.ui.dropdown_menu.item(
                rx.icon("eye", size=14), "View", on_click=OrdersState.view(order.id)
            ),
            rx.ui.dropdown_menu.item(
                rx.icon("undo-2", size=14),
                "Refund",
                on_click=OrdersState.refund(order.id),
                disabled=order.status == "Refunded",
            ),
            rx.ui.dropdown_menu.separator(),
            rx.ui.dropdown_menu.item(
                rx.icon("trash-2", size=14),
                "Delete",
                color_scheme="red",
                on_click=OrdersState.ask_delete(order.id),
            ),
            align="end",
            size="1",
        ),
    )


def order_row(order: ObjectVar[Order]) -> rx.Component:
    """One row of the table.

    Args:
        order: The order.

    Returns:
        The row.
    """
    return rx.ui.table.row(
        rx.ui.table.row_header_cell(
            rx.ui.code(order.id, variant="ghost"), style={"white_space": "nowrap"}
        ),
        rx.ui.table.cell(order.customer, style={"white_space": "nowrap"}),
        rx.ui.table.cell(order.date_label, style={"white_space": "nowrap"}),
        rx.ui.table.cell(order.channel),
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
    """Search and status filter.

    Returns:
        The toolbar.
    """
    return rx.ui.flex(
        rx.ui.input(
            rx.ui.input.slot(rx.icon("search", size=16, aria_hidden="true")),
            value=OrdersState.search,
            on_change=OrdersState.set_search.debounce(200),
            placeholder="Search by order, customer or channel",
            aria_label="Search orders",
            type="search",
            style={"flex": "1", "min_width": "200px", "max_width": "380px"},
        ),
        rx.ui.flex(
            rx.ui.text(
                "Status",
                size="2",
                color_scheme="gray",
                as_="label",
                html_for="status-filter",
            ),
            rx.ui.select(
                ["All", *STATUSES],
                value=OrdersState.status_filter,
                on_change=OrdersState.set_status_filter,
                id="status-filter",
            ),
            align="center",
            spacing="2",
        ),
        spacing="3",
        align="center",
        wrap="wrap",
    )


def pagination() -> rx.Component:
    """Previous and next page controls.

    Returns:
        The footer of the table.
    """
    return rx.ui.flex(
        rx.ui.text(
            OrdersState.range_label, size="2", color_scheme="gray", aria_live="polite"
        ),
        rx.ui.flex(
            rx.ui.icon_button(
                rx.icon("chevrons-left", size=16),
                variant="surface",
                color_scheme="gray",
                size="2",
                aria_label="First page",
                disabled=OrdersState.current_page <= 1,
                on_click=OrdersState.set_page(1),
            ),
            rx.ui.icon_button(
                rx.icon("chevron-left", size=16),
                variant="surface",
                color_scheme="gray",
                size="2",
                aria_label="Previous page",
                disabled=OrdersState.current_page <= 1,
                on_click=OrdersState.set_page((OrdersState.current_page - 1).to(int)),
            ),
            rx.ui.text(
                "Page ",
                OrdersState.current_page,
                " of ",
                OrdersState.page_count,
                size="2",
                weight="medium",
                style={"padding": f"0 {t.space[2]}", "white_space": "nowrap"},
            ),
            rx.ui.icon_button(
                rx.icon("chevron-right", size=16),
                variant="surface",
                color_scheme="gray",
                size="2",
                aria_label="Next page",
                disabled=OrdersState.current_page >= OrdersState.page_count,
                on_click=OrdersState.set_page((OrdersState.current_page + 1).to(int)),
            ),
            rx.ui.icon_button(
                rx.icon("chevrons-right", size=16),
                variant="surface",
                color_scheme="gray",
                size="2",
                aria_label="Last page",
                disabled=OrdersState.current_page >= OrdersState.page_count,
                on_click=OrdersState.set_page(OrdersState.page_count.to(int)),
            ),
            align="center",
            spacing="2",
        ),
        justify="between",
        align="center",
        wrap="wrap",
        spacing="3",
    )


def field_error(key: str) -> rx.Component:
    """The validation message of a form field.

    Args:
        key: The field.

    Returns:
        The message, when there is one.
    """
    return rx.cond(
        OrdersState.form_errors.contains(key),
        rx.ui.text(
            OrdersState.form_errors[key],
            size="1",
            color_scheme="red",
            id=f"{key}-error",
            role="alert",
        ),
    )


def field(label: str, key: str, control: rx.Component) -> rx.Component:
    """A labelled field of the new-order form.

    Args:
        label: The label.
        key: The field, for its id and error.
        control: The control.

    Returns:
        The field.
    """
    return rx.ui.flex(
        rx.ui.text(label, as_="label", size="2", weight="medium", html_for=key),
        control,
        field_error(key),
        direction="column",
        spacing="1",
    )


def new_order_dialog() -> rx.Component:
    """The "New order" button and its dialog.

    Returns:
        The dialog with its trigger.
    """
    return rx.ui.dialog.root(
        rx.ui.dialog.trigger(
            rx.ui.button(rx.icon("plus", size=16, aria_hidden="true"), "New order"),
        ),
        rx.ui.dialog.content(
            rx.ui.dialog.title("New order"),
            rx.ui.dialog.description(
                "Record an order taken outside the store.",
                style=DESC,
            ),
            rx.ui.form(
                rx.ui.flex(
                    field(
                        "Customer name",
                        "customer",
                        rx.ui.input(
                            name="customer",
                            id="customer",
                            placeholder="e.g. Ava Chen",
                            auto_complete="off",
                            aria_describedby="customer-error",
                        ),
                    ),
                    rx.ui.grid(
                        field(
                            "Channel",
                            "channel",
                            rx.ui.select(
                                CHANNELS,
                                value=OrdersState.form_channel,
                                on_change=OrdersState.set_form_channel,
                                id="channel",
                                style={"width": "100%"},
                            ),
                        ),
                        field(
                            "Amount (USD)",
                            "amount",
                            rx.ui.input(
                                rx.ui.input.slot("$"),
                                name="amount",
                                id="amount",
                                type="number",
                                step="0.01",
                                min="0",
                                placeholder="0.00",
                                aria_describedby="amount-error",
                            ),
                        ),
                        columns="2",
                        spacing="3",
                    ),
                    rx.ui.text(
                        rx.ui.flex(
                            rx.ui.switch(
                                checked=OrdersState.form_paid,
                                on_change=OrdersState.set_form_paid,
                            ),
                            rx.ui.flex(
                                rx.ui.text(
                                    "Payment received", size="2", weight="medium"
                                ),
                                rx.ui.text(
                                    "Off records the order as Pending.",
                                    size="1",
                                    color_scheme="gray",
                                ),
                                direction="column",
                            ),
                            spacing="3",
                            align="center",
                        ),
                        as_="label",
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
                        style={"margin_top": t.space[2]},
                    ),
                    direction="column",
                    spacing="4",
                ),
                on_submit=OrdersState.create_order,
                reset_on_submit=False,
                no_validate=True,
                style={"margin_top": t.space[4]},
            ),
            style={"max_width": "460px"},
        ),
        open=OrdersState.dialog_open,
        on_open_change=OrdersState.set_dialog_open,
    )


def detail(label: str, value: rx.Component | rx.Var) -> rx.Component:
    """One line of the order details.

    Args:
        label: The label.
        value: The value.

    Returns:
        The data list item.
    """
    return rx.ui.data_list.item(
        rx.ui.data_list.label(label),
        rx.ui.data_list.value(value),
    )


def view_dialog() -> rx.Component:
    """The details of one order.

    Returns:
        The dialog.
    """
    order = OrdersState.viewed
    return rx.ui.dialog.root(
        rx.ui.dialog.content(
            rx.cond(
                order,
                rx.fragment(
                    rx.ui.dialog.title("Order ", order.id),
                    rx.ui.dialog.description(
                        "Placed on ", order.date_label, style=DESC
                    ),
                    rx.ui.data_list.root(
                        detail("Customer", order.customer),
                        detail("Channel", order.channel),
                        detail("Status", status_badge(order.status)),
                        detail("Total", order.total_label),
                        style={"margin": f"{t.space[4]} 0"},
                    ),
                ),
            ),
            rx.ui.flex(
                rx.ui.dialog.close(
                    rx.ui.button("Close", variant="soft", color_scheme="gray")
                ),
                justify="end",
            ),
            style={"max_width": "420px"},
        ),
        open=OrdersState.view_id != "",
        on_open_change=OrdersState.close_view,
    )


def delete_dialog() -> rx.Component:
    """The confirmation before deleting an order.

    Returns:
        The alert dialog.
    """
    return rx.ui.alert_dialog.root(
        rx.ui.alert_dialog.content(
            rx.ui.alert_dialog.title("Delete order ", OrdersState.delete_id, "?"),
            rx.ui.alert_dialog.description(
                "The order is removed from the table. This cannot be undone.",
                style=DESC,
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
                style={"margin_top": t.space[4]},
            ),
            style={"max_width": "420px"},
        ),
        open=OrdersState.delete_id != "",
        on_open_change=OrdersState.cancel_delete,
    )


def notice() -> rx.Component:
    """The success message after an action.

    Returns:
        A callout, when there is a message.
    """
    return rx.cond(
        OrdersState.notice != "",
        rx.ui.callout.root(
            rx.ui.callout.icon(rx.icon("circle-check", size=16)),
            rx.ui.flex(
                rx.ui.callout.text(OrdersState.notice),
                rx.ui.icon_button(
                    rx.icon("x", size=14),
                    variant="ghost",
                    color_scheme="grass",
                    size="1",
                    aria_label="Dismiss",
                    on_click=OrdersState.dismiss_notice,
                ),
                justify="between",
                align="center",
                spacing="3",
                style={"width": "100%"},
            ),
            color_scheme="grass",
            role="status",
        ),
    )


def orders() -> rx.Component:
    """The orders page.

    Returns:
        The page.
    """
    return layout(
        page_header(
            "Orders", "Search, filter and manage every order.", new_order_dialog()
        ),
        notice(),
        rx.ui.card(
            rx.ui.flex(
                toolbar(),
                rx.ui.box(
                    rx.ui.table.root(
                        rx.ui.table.header(
                            rx.ui.table.row(
                                *[sort_header(*column) for column in COLUMNS],
                                rx.ui.table.column_header_cell(
                                    rx.el.span(
                                        "Actions",
                                        style={
                                            "position": "absolute",
                                            "width": "1px",
                                            "height": "1px",
                                            "overflow": "hidden",
                                            "clip": "rect(0 0 0 0)",
                                        },
                                    ),
                                ),
                            ),
                        ),
                        rx.ui.table.body(rx.foreach(OrdersState.page_rows, order_row)),
                        size="2",
                        style={"min_width": "720px"},
                    ),
                    style={"overflow_x": "auto"},
                ),
                rx.cond(
                    OrdersState.page_rows.length() == 0,
                    rx.ui.flex(
                        rx.icon(
                            "search-x", size=28, aria_hidden="true", color=t.gray[9]
                        ),
                        rx.ui.text(
                            "No orders match your filters.",
                            size="2",
                            color_scheme="gray",
                        ),
                        direction="column",
                        align="center",
                        spacing="2",
                        style={"padding": t.space[6]},
                    ),
                ),
                pagination(),
                direction="column",
                spacing="4",
            ),
            size="2",
        ),
        view_dialog(),
        delete_dialog(),
    )
