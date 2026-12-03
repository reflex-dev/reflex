"""The orders page: a searchable, sortable, paginated table with order dialogs."""

from typing import Literal

import reflex as rx
from reflex.vars import ObjectVar
from reflex_components_ui.style import StyleProps

from .. import data
from ..icons import icon
from ..shell import page
from ..state import OrdersState
from ..theme import EYEBROW, HAIRLINE
from ..widgets import eyebrow, status_badge

COLUMNS: list[tuple[str, str, Literal["left", "right"]]] = [
    ("Order", "id", "left"),
    ("Customer", "customer", "left"),
    ("Date", "date", "left"),
    ("Channel", "channel", "left"),
    ("Status", "status", "left"),
    ("Total", "total", "right"),
]

_CELL: StyleProps = {
    "vertical_align": "middle",
    "height": "36px",
    "padding_top": "0",
    "padding_bottom": "0",
}


def sort_header(label: str, key: str, align: Literal["left", "right"]) -> rx.Component:
    """A column header that sorts the table by its column.

    Args:
        label: The column name.
        key: The field it sorts by.
        align: The column's alignment.

    Returns:
        The header cell.
    """
    sorted_here = OrdersState.sort_key == key
    return rx.ui.table.column_header_cell(
        rx.el.button(
            label,
            rx.cond(
                sorted_here,
                rx.cond(OrdersState.sort_desc, icon("down", 12), icon("up", 12)),
                icon("sort", 12, color="var(--gray-8)"),
            ),
            on_click=OrdersState.sort_by(key),
            type="button",
            style={
                **EYEBROW,
                "display": "inline-flex",
                "align_items": "center",
                "gap": "4px",
                "background": "none",
                "border": "none",
                "padding": "0",
                "cursor": "pointer",
                "flex_direction": "row-reverse" if align == "right" else "row",
                ":hover": {"color": "var(--ink)"},
                ":focus-visible": {
                    "outline": "2px solid var(--accent-9)",
                    "outline_offset": "2px",
                },
            },
        ),
        custom_attrs={
            "aria-sort": rx.cond(
                sorted_here,
                rx.cond(OrdersState.sort_desc, "descending", "ascending"),
                "none",
            )
        },
        align=align,
        style={**_CELL, "background_color": "var(--gray-2)", "text_align": align},
    )


def row_actions(order: ObjectVar) -> rx.Component:
    """The actions menu of one row.

    Args:
        order: The row's order.

    Returns:
        The dropdown menu.
    """
    return rx.ui.dropdown_menu.root(
        rx.ui.dropdown_menu.trigger(
            rx.ui.icon_button(
                icon("more", 16),
                variant="ghost",
                color_scheme="gray",
                size="1",
                aria_label="Actions for order " + order["id"].to(str),
            )
        ),
        rx.ui.dropdown_menu.content(
            rx.ui.dropdown_menu.item("View", on_select=OrdersState.view(order["id"])),
            rx.ui.dropdown_menu.item(
                "Refund",
                on_select=OrdersState.refund(order["id"]),
                disabled=order["status"] != "Paid",
            ),
            rx.ui.dropdown_menu.separator(),
            rx.ui.dropdown_menu.item(
                "Delete", on_select=OrdersState.ask_delete(order["id"])
            ),
            align="end",
            size="1",
            style={"min_width": "160px"},
        ),
    )


def order_row(order: ObjectVar) -> rx.Component:
    """One row of the table.

    Args:
        order: The order.

    Returns:
        The row.
    """
    mono: StyleProps = {**_CELL, "font_variant_numeric": "tabular-nums"}
    return rx.ui.table.row(
        rx.ui.table.row_header_cell(order["id"], style={**mono, "font_weight": "500"}),
        rx.ui.table.cell(order["customer"], style={**_CELL, "white_space": "nowrap"}),
        rx.ui.table.cell(
            order["date"],
            style={**mono, "color": "var(--muted)", "white_space": "nowrap"},
        ),
        rx.ui.table.cell(order["channel"], style=_CELL),
        rx.ui.table.cell(status_badge(order["status"]), style=_CELL),
        rx.ui.table.cell(
            order["total_label"],
            align="right",
            style={**mono, "font_weight": "500", "text_align": "right"},
        ),
        rx.ui.table.cell(
            row_actions(order), align="right", style={**_CELL, "width": "44px"}
        ),
        style={":hover": {"background_color": "var(--gray-2)"}},
    )


def orders_table() -> rx.Component:
    """The table with its toolbar and pagination.

    Returns:
        The card.
    """
    return rx.ui.card(
        rx.ui.flex(
            rx.ui.text_field(
                rx.ui.text_field.slot(icon("search", 14), side="left"),
                value=OrdersState.query,
                on_change=OrdersState.set_query,
                placeholder="Search by order, customer or channel",
                aria_label="Search orders",
                type="search",
                style={"flex": "1", "min_width": "200px", "max_width": "360px"},
            ),
            rx.ui.flex(
                rx.el.label(eyebrow("Status"), html_for="status-filter"),
                rx.ui.select.root(
                    rx.ui.select.trigger(
                        id="status-filter", style={"min_width": "140px"}
                    ),
                    rx.ui.select.content(
                        *[
                            rx.ui.select.item(s, value=s)
                            for s in ["All", *data.STATUSES]
                        ],
                        position="popper",
                    ),
                    value=OrdersState.status,
                    on_change=OrdersState.set_status,
                ),
                align="center",
                spacing="2",
            ),
            justify="between",
            align="center",
            wrap="wrap",
            spacing="3",
            style={"padding": "12px 16px", "border_bottom": HAIRLINE},
        ),
        rx.ui.box(
            rx.ui.table.root(
                rx.ui.table.header(
                    rx.ui.table.row(
                        *[sort_header(*column) for column in COLUMNS],
                        rx.ui.table.column_header_cell(
                            rx.ui.visually_hidden("Actions"),
                            style={**_CELL, "background_color": "var(--gray-2)"},
                        ),
                    )
                ),
                rx.ui.table.body(rx.foreach(OrdersState.page_rows, order_row)),
                size="1",
                variant="ghost",
                style={"min_width": "760px"},
            ),
            rx.cond(
                OrdersState.page_rows.length() == 0,
                rx.ui.center(
                    rx.ui.text(
                        "No orders match these filters.",
                        size="2",
                        style={"color": "var(--muted)"},
                    ),
                    style={"padding": "32px"},
                ),
            ),
            style={"overflow_x": "auto"},
        ),
        rx.ui.flex(
            rx.ui.text(
                OrdersState.range_label,
                size="2",
                style={"color": "var(--muted)", "font_variant_numeric": "tabular-nums"},
            ),
            rx.ui.pagination(
                page=OrdersState.page,
                page_count=OrdersState.page_count.to(int),
                on_page_change=OrdersState.set_page,
                siblings=1,
                size="2",
                variant="solid",
                aria_label="Orders pages",
            ),
            justify="between",
            align="center",
            wrap="wrap",
            spacing="3",
            style={"padding": "12px 16px", "border_top": HAIRLINE},
        ),
        size="1",
        style={"padding": "0", "overflow": "hidden"},
    )


def field(
    label: str, control: rx.Component, error_key: str, field_id: str
) -> rx.Component:
    """A labelled form control with its validation message.

    Args:
        label: The label.
        control: The control.
        error_key: The key of its error in the state.
        field_id: The id of the control.

    Returns:
        The field.
    """
    error = OrdersState.errors.get(error_key, "")
    return rx.ui.flex(
        rx.el.label(label, html_for=field_id, style=EYEBROW),
        control,
        rx.cond(
            error != "",
            rx.ui.text(
                error,
                size="1",
                id=f"{field_id}-error",
                style={"color": "light-dark(#A3271F, #F08A80)"},
            ),
        ),
        direction="column",
        spacing="1",
    )


def new_order_dialog() -> rx.Component:
    """The New order button and its dialog.

    Returns:
        The dialog.
    """
    return rx.ui.dialog.root(
        rx.ui.dialog.trigger(rx.ui.button(icon("plus", 14), "New order")),
        rx.ui.dialog.content(
            rx.ui.dialog.title("New order", size="5", weight="medium"),
            rx.ui.dialog.description(
                "Record an order taken outside the storefront.",
                size="2",
                style={"color": "var(--muted)", "margin_bottom": "16px"},
            ),
            rx.ui.flex(
                field(
                    "Customer name",
                    rx.ui.input(
                        id="new-customer",
                        value=OrdersState.new_customer,
                        on_change=OrdersState.set_new_customer,
                        placeholder="e.g. Ada Albers",
                        auto_focus=True,
                        custom_attrs={
                            "aria-required": "true",
                            "aria-invalid": OrdersState.errors.get("customer", "")
                            != "",
                        },
                    ),
                    "customer",
                    "new-customer",
                ),
                rx.ui.grid(
                    field(
                        "Channel",
                        rx.ui.select.root(
                            rx.ui.select.trigger(
                                id="new-channel",
                                placeholder="Choose a channel",
                                custom_attrs={
                                    "aria-invalid": OrdersState.errors.get(
                                        "channel", ""
                                    )
                                    != ""
                                },
                            ),
                            rx.ui.select.content(
                                *[rx.ui.select.item(c, value=c) for c in data.CHANNELS],
                                position="popper",
                            ),
                            value=OrdersState.new_channel,
                            on_change=OrdersState.set_new_channel,
                        ),
                        "channel",
                        "new-channel",
                    ),
                    field(
                        "Amount (USD)",
                        rx.ui.input(
                            rx.ui.text_field.slot("$", side="left"),
                            id="new-amount",
                            value=OrdersState.new_amount,
                            on_change=OrdersState.set_new_amount,
                            placeholder="0.00",
                            input_mode="decimal",
                            custom_attrs={
                                "aria-required": "true",
                                "aria-invalid": OrdersState.errors.get("amount", "")
                                != "",
                            },
                        ),
                        "amount",
                        "new-amount",
                    ),
                    columns=rx.breakpoints(initial="1", xs="2"),
                    spacing="3",
                ),
                rx.ui.flex(
                    rx.ui.switch(
                        id="new-paid",
                        checked=OrdersState.new_paid,
                        on_change=OrdersState.set_new_paid,
                    ),
                    rx.el.label(
                        "Payment received",
                        html_for="new-paid",
                        style={"font_size": "14px"},
                    ),
                    align="center",
                    spacing="2",
                ),
                direction="column",
                spacing="4",
            ),
            rx.ui.flex(
                rx.ui.dialog.close(
                    rx.ui.button("Cancel", variant="outline", color_scheme="gray")
                ),
                rx.ui.button("Create order", on_click=OrdersState.create_order),
                justify="end",
                spacing="2",
                style={"margin_top": "24px"},
            ),
            size="3",
            style={"max_width": "480px"},
        ),
        open=OrdersState.form_open,
        on_open_change=OrdersState.set_form_open,
    )


def view_dialog() -> rx.Component:
    """The dialog the View action opens.

    Returns:
        The dialog.
    """
    order = OrdersState.selected
    return rx.ui.dialog.root(
        rx.ui.dialog.content(
            rx.ui.dialog.title(
                "Order ", order["id"].to(str), size="5", weight="medium"
            ),
            rx.ui.dialog.description(
                "Placed on ",
                order["date"].to(str),
                size="2",
                style={"color": "var(--muted)"},
            ),
            rx.ui.data_list.root(
                *[
                    rx.ui.data_list.item(
                        rx.ui.data_list.label(label, style=EYEBROW),
                        rx.ui.data_list.value(value),
                    )
                    for label, value in [
                        ("Customer", order["customer"].to(str)),
                        ("Channel", order["channel"].to(str)),
                        ("Status", status_badge(order["status"])),
                        ("Total", order["total_label"].to(str)),
                    ]
                ],
                size="2",
                style={"margin_top": "16px"},
            ),
            rx.ui.flex(
                rx.ui.dialog.close(
                    rx.ui.button("Close", variant="outline", color_scheme="gray")
                ),
                justify="end",
                style={"margin_top": "24px"},
            ),
            size="3",
            style={"max_width": "420px"},
        ),
        open=OrdersState.view_open,
        on_open_change=OrdersState.set_view_open,
    )


def delete_dialog() -> rx.Component:
    """The confirmation the Delete action asks for.

    Returns:
        The alert dialog.
    """
    return rx.ui.alert_dialog.root(
        rx.ui.alert_dialog.content(
            rx.ui.alert_dialog.title(
                "Delete order ", OrdersState.selected_id, "?", size="5", weight="medium"
            ),
            rx.ui.alert_dialog.description(
                "The order and its history are removed for everyone. This cannot be undone.",
                size="2",
                style={"color": "var(--muted)"},
            ),
            rx.ui.flex(
                rx.ui.alert_dialog.cancel(
                    rx.ui.button("Cancel", variant="outline", color_scheme="gray")
                ),
                rx.ui.alert_dialog.action(
                    rx.ui.button("Delete order", on_click=OrdersState.delete)
                ),
                justify="end",
                spacing="2",
                style={"margin_top": "24px"},
            ),
            size="3",
            style={"max_width": "440px"},
        ),
        open=OrdersState.confirm_open,
        on_open_change=OrdersState.set_confirm_open,
    )


def orders() -> rx.Component:
    """The orders page.

    Returns:
        The page.
    """
    return page(
        "Orders",
        "Every order across channels, newest first.",
        orders_table(),
        view_dialog(),
        delete_dialog(),
        actions=new_order_dialog(),
    )
