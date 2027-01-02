"""Tests for the components a menu item can be placed in."""

from collections.abc import Callable

import pytest

import reflex as rx


def _tooltip(item: rx.Component) -> rx.Component:
    """Wrap a menu item in a tooltip.

    Args:
        item: The menu item.

    Returns:
        The tooltip around the item.
    """
    return rx.tooltip(item, content="Hint")


@pytest.mark.parametrize(
    "wrap",
    [
        pytest.param(_tooltip, id="tooltip"),
        pytest.param(rx.alert_dialog.trigger, id="alert_dialog"),
        pytest.param(rx.dialog.trigger, id="dialog"),
        pytest.param(rx.drawer.trigger, id="drawer"),
        pytest.param(rx.hover_card.trigger, id="hover_card"),
        pytest.param(rx.popover.trigger, id="popover"),
    ],
)
@pytest.mark.parametrize(
    "menu",
    [
        pytest.param(rx.menu, id="dropdown_menu"),
        pytest.param(rx.context_menu, id="context_menu"),
    ],
)
def test_menu_item_in_component_rendering_as_its_child(
    menu, wrap: Callable[[rx.Component], rx.Component]
):
    """A component that renders as its child can stand between a menu and its item."""
    item = menu.item("Edit", on_select=rx.console_log("edit"))
    wrapper = wrap(item)
    assert wrapper.children == [item]
    assert menu.content(wrapper).children == [wrapper]
    assert menu.sub_content(wrapper).children == [wrapper]


@pytest.mark.parametrize(
    ("menu", "error"),
    [
        pytest.param(
            rx.menu,
            "The component `DropdownMenuItem` can only be a child of the components: "
            "`DropdownMenuContent`, `DropdownMenuSubContent`, `AlertDialogTrigger`, "
            "`DialogTrigger`, `DrawerTrigger`, `HoverCardTrigger`, `PopoverTrigger`, "
            "`Tooltip`. Got `Box` instead.",
            id="dropdown_menu",
        ),
        pytest.param(
            rx.context_menu,
            "The component `ContextMenuItem` can only be a child of the components: "
            "`ContextMenuContent`, `ContextMenuSubContent`, `ContextMenuGroup`, "
            "`AlertDialogTrigger`, `DialogTrigger`, `DrawerTrigger`, "
            "`HoverCardTrigger`, `PopoverTrigger`, `Tooltip`. Got `Box` instead.",
            id="context_menu",
        ),
    ],
)
def test_menu_item_in_element_of_its_own(menu, error: str):
    """An element between a menu and its item is still rejected."""
    with pytest.raises(ValueError) as raised:
        rx.box(menu.item("Edit"))
    assert str(raised.value) == error
