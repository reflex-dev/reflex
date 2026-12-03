"""Tests for reflex_components_ui.components._collection."""

from reflex_base.plugins import get_plugin
from reflex_components_ui.components._collection import item_props
from reflex_components_ui.plugin import UIPlugin

import reflex as rx
from tests.units.reflex_components_ui.render import tree


def test_a_function_inside_another_reads_the_state_of_either(ui_plugin: UIPlugin):
    """Each part names the state it passes after itself, so an inner function still reads the outer state."""
    value = rx.ui.combobox.value(
        lambda state: rx.ui.combobox.chip(
            lambda chip: rx.fragment(chip["label"], " of ", state["label"]),
            value="a",
        )
    )
    assert tree(value.render()) == (
        "UISDKComboboxValue",
        [
            (
                "children:((combobox_value_state) => (jsx(UISDKComboboxChip, "
                "({children:((combobox_chip_state) => (jsx(Fragment, ({}), "
                'combobox_chip_state?.["label"], " of ", combobox_value_state?.["label"]))),'
                'className:sx_9a760d2ab3_c,value:"a"}))))'
            )
        ],
        [],
    )


def test_a_function_of_no_state_and_a_list_of_children(ui_plugin: UIPlugin):
    """A function may take no state, and return several children: they are the part's children."""
    status = rx.ui.combobox.status(lambda: ["Loading", " results"])
    assert tree(status.render()) == (
        "UISDKComboboxStatus",
        [
            'children:((combobox_status_state) => (jsx(Fragment, ({}), "Loading", " results")))',
            "className:sx_bb6b05c97f_c",
        ],
        [],
    )


def test_item_props():
    """An item given as data is a value, or a dict whose label defaults to its value."""
    assert item_props("a") == {"value": "a", "label": "a"}
    assert item_props({
        "value": "b",
        "disabled": True,
        "keywords": ["x"],
        "other": 1,
    }) == {
        "value": "b",
        "label": "b",
        "keywords": ["x"],
        "disabled": True,
    }


def test_what_a_part_renders_by_default_is_rendered_once(ui_plugin: UIPlugin):
    """The marked text of every option is one rendering, built once for its kind of part."""
    first, second = rx.ui.combobox.item_text(), rx.ui.combobox.item_text()
    assert first._rendered is second._rendered  # pyright: ignore[reportAttributeAccessIssue]
    assert tree(first.render()) == tree(second.render())


def test_parts_render_their_state_only_when_they_render():
    """A part renders what its state shows when the page renders, not when it is created, before any app is configured."""
    assert get_plugin(UIPlugin) is None
    rx.ui.combobox(["a"], multiple=True)
    rx.ui.autocomplete(["a"])
    rx.ui.command([{"value": "a", "shortcut": "mod+a"}])
    rx.ui.combobox(rx.ui.async_options("/api/fruits"))
