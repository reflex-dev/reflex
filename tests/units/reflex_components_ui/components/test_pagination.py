"""Tests for reflex_components_ui.components.pagination."""

from collections.abc import Callable
from typing import Any

import pytest
from reflex_base.config import get_config
from reflex_base.utils.imports import ImportVar
from reflex_components_ui.plugin import UIPlugin
from reflex_components_ui.style import StyleError

import reflex as rx

PAGINATION = "@ui-sdk/react@0.1.0-beta.17/pagination"

CHEVRON = (
    "M8.84182 3.13514C9.04327 3.32401 9.05348 3.64042 8.86462 3.84188L5.43521 "
    "7.49991L8.86462 11.1579C9.05348 11.3594 9.04327 11.6758 8.84182 11.8647C8.64036 "
    "12.0535 8.32394 12.0433 8.13508 11.8419L4.38508 7.84188C4.20477 7.64955 4.20477 "
    "7.35027 4.38508 7.15794L8.13508 3.15794C8.32394 2.95648 8.64036 2.94628 8.84182 "
    "3.13514Z"
)

DOUBLE = (
    "M6.85355 3.85355C7.04882 3.65829 7.04882 3.34171 6.85355 3.14645C6.65829 "
    "2.95118 6.34171 2.95118 6.14645 3.14645L2.14645 7.14645C1.95118 7.34171 1.95118 "
    "7.65829 2.14645 7.85355L6.14645 11.8536C6.34171 12.0488 6.65829 12.0488 6.85355 "
    "11.8536C7.04882 11.6583 7.04882 11.3417 6.85355 11.1464L3.20711 7.5L6.85355 "
    "3.85355ZM12.8536 3.85355C13.0488 3.65829 13.0488 3.34171 12.8536 3.14645C12.6583 "
    "2.95118 12.3417 2.95118 12.1464 3.14645L8.14645 7.14645C7.95118 7.34171 7.95118 "
    "7.65829 8.14645 7.85355L12.1464 11.8536C12.3417 12.0488 12.6583 12.0488 12.8536 "
    "11.8536C13.0488 11.6583 13.0488 11.3417 12.8536 11.1464L9.20711 7.5L12.8536 "
    "3.85355Z"
)

# The class names of an item, of a page or a step, of an icon and of a gap.
ITEM, BUTTON, ICON, GAP = (
    "sx_187f7b8349_c",
    "sx_14f6b06959_c",
    "sx_f02efffa5e_c",
    "sx_1224ceb801_c",
)

SVG = (
    '"aria-hidden":true,className:' + ICON + ',fill:"currentcolor",height:"15",'
    'viewBox:"0 0 15 15",width:"15",xmlns:"http://www.w3.org/2000/svg"'
)


def _step(tag: str, key: str, name: str, forward: bool) -> str:
    """Write the item of a step of the range, as the list renders it.

    Args:
        tag: The part of UI SDK.
        key: The key of its item.
        name: Its name.
        forward: Whether its chevron points forward.

    Returns:
        The javascript of the item.
    """
    mirror = ',transform:"matrix(-1 0 0 1 15 0)"' if forward else ""
    return (
        f'(jsx(UISDKPaginationItem, ({{className:{ITEM},key:"{key}"}}), '
        f'(jsx(UISDKPagination{tag}, ({{"aria-label":"{name}",className:{BUTTON}}}), '
        f'(jsx("svg", ({{{SVG}}}), (jsx("path", ({{clipRule:"evenodd",'
        f'd:"{CHEVRON}",fillRule:"evenodd"{mirror}}})))))))))'
    )


class PaginationState(rx.State):
    """What a pagination is bound to."""

    page: int = 1
    total: int = 95

    @rx.event
    def set_page(self, page: int):
        """Follow the pagination.

        Args:
            page: The new page.
        """
        self.page = page


def test_pagination_renders_ui_sdk_range(ui_plugin: UIPlugin):
    """The one-call pagination renders a step back, UI SDK's range and a step forward.

    The range is a function of the items UI SDK works out: a page for a
    number and an ellipsis for a gap. A URL template is UI SDK's function of
    a page.
    """
    component = rx.ui.pagination(page_count=10, href="/r?page={page}")
    assert component.render() == {
        "name": "UISDKPagination",
        "props": [
            '"aria-label":"Pagination"',
            "className:sx_fc81d4ff5f_c",
            'getHref:((page) => ("/r?page={page}").replaceAll("{page}", String(page)))',
            "pageCount:10",
        ],
        "children": [
            {
                "name": "UISDKPaginationList",
                "props": ["className:sx_c5c78303cb_c"],
                "children": [
                    {
                        "contents": (
                            "(({ items }) => ["
                            + _step("Previous", "previous", "Previous page", False)
                            + ", ...items.map((item) => (typeof item === "
                            + '"number" ? (jsx(UISDKPaginationItem, '
                            + f"({{className:{ITEM},key:item}}), "
                            + "(jsx(UISDKPaginationLink, "
                            + f"({{className:{BUTTON},page:item}}))))) : "
                            + "(jsx(UISDKPaginationItem, "
                            + f"({{className:{ITEM},key:item}}), "
                            + f"(jsx(UISDKPaginationEllipsis, ({{className:{GAP}}}))))))), "
                            + _step("Next", "next", "Next page", True)
                            + "])"
                        )
                    }
                ],
            }
        ],
    }


def test_pagination_renders_its_range_once_the_app_is_configured(
    monkeypatch: pytest.MonkeyPatch,
):
    """Creating the range renders nothing: its parts render with the page, under the app's plugin.

    A docs page or an app module creates the component before the plugin is
    known; the range is the same as one created under the plugin.
    """
    monkeypatch.setattr(get_config(), "plugins", [])
    early = rx.ui.pagination(page_count=10)
    monkeypatch.setattr(get_config(), "plugins", [UIPlugin()])
    assert early.render() == rx.ui.pagination(page_count=10).render()


def test_pagination_parts(ui_plugin: UIPlugin):
    """The parts are those of UI SDK, a step without children drawn as an icon with a name."""
    component = rx.ui.pagination.root(
        rx.ui.pagination.list(
            rx.ui.pagination.item(rx.ui.pagination.first()),
            rx.ui.pagination.item(rx.ui.pagination.link(page=1)),
            rx.ui.pagination.item(rx.ui.pagination.ellipsis()),
            rx.ui.pagination.item(rx.ui.pagination.link("Last", page=9)),
            rx.ui.pagination.item(rx.ui.pagination.last("End")),
        ),
        default_page=2,
        total=95,
        page_size=20,
        siblings=2,
        boundaries=1,
        disabled=False,
        size="1",
        variant="outline",
        color_scheme="ruby",
        aria_label="Results",
    )

    def item(*children: dict[str, Any]) -> dict[str, Any]:
        return {
            "name": "UISDKPaginationItem",
            "props": [f"className:{ITEM}"],
            "children": list(children),
        }

    assert component.render() == {
        "name": "UISDKPagination",
        "props": [
            '"aria-label":"Results"',
            "boundaries:1",
            'className:sx_ab223c9643_c + " " + reflexUIClasses_e201574881',
            "defaultPage:2",
            "disabled:false",
            "pageSize:20",
            "siblings:2",
            "total:95",
        ],
        "children": [
            {
                "name": "UISDKPaginationList",
                "props": ["className:sx_c5c78303cb_c"],
                "children": [
                    item({
                        "name": "UISDKPaginationFirst",
                        "props": ['"aria-label":"First page"', f"className:{BUTTON}"],
                        "children": [
                            {
                                "name": '"svg"',
                                "props": [
                                    '"aria-hidden":true',
                                    f"className:{ICON}",
                                    'fill:"currentcolor"',
                                    'height:"15"',
                                    'viewBox:"0 0 15 15"',
                                    'width:"15"',
                                    'xmlns:"http://www.w3.org/2000/svg"',
                                ],
                                "children": [
                                    {
                                        "name": '"path"',
                                        "props": [
                                            'clipRule:"evenodd"',
                                            f'd:"{DOUBLE}"',
                                            'fillRule:"evenodd"',
                                        ],
                                        "children": [],
                                    }
                                ],
                            }
                        ],
                    }),
                    item({
                        "name": "UISDKPaginationLink",
                        "props": [f"className:{BUTTON}", "page:1"],
                        "children": [],
                    }),
                    item({
                        "name": "UISDKPaginationEllipsis",
                        "props": [f"className:{GAP}"],
                        "children": [],
                    }),
                    item({
                        "name": "UISDKPaginationLink",
                        "props": [f"className:{BUTTON}", "page:9"],
                        "children": [{"contents": '"Last"'}],
                    }),
                    item({
                        "name": "UISDKPaginationLast",
                        "props": [f"className:{BUTTON}"],
                        "children": [{"contents": '"End"'}],
                    }),
                ],
            }
        ],
    }


def test_pagination_root_says_how_the_current_page_looks(
    ui_plugin: UIPlugin, declared_styles: Callable[[Any], list[dict[str, Any]]]
):
    """The root sets what its pages read, which reaches the pages of UI SDK's range too."""
    root, *_ = declared_styles(
        rx.ui.pagination.root(variant="solid", high_contrast=True, size="3")
    )
    assert {key: value for key, value in root.items() if key.startswith("--")} == {
        "--pagination-item-height": "var(--space-7)",
        "--pagination-item-padding": "var(--space-3)",
        "--pagination-item-radius": "max(var(--radius-3), var(--radius-full))",
        "--pagination-gap": "var(--space-1)",
        "--pagination-current-color": "var(--gray-1)",
        "--pagination-current-background": "var(--accent-12)",
        "--pagination-current-hover": "var(--accent-12)",
        "--pagination-current-shadow": "none",
    }
    (link,) = declared_styles(rx.ui.pagination.link(page=1))
    assert (link["color"], link["boxShadow"]) == (
        {
            "default": "var(--gray-12)",
            "[data-current]": "var(--pagination-current-color)",
            "[data-disabled]": "var(--gray-a8)",
        },
        {"default": "none", "[data-current]": "var(--pagination-current-shadow)"},
    )


def test_pagination_bound_to_state(ui_plugin: UIPlugin):
    """A pagination bound to state takes its page, and hands a change to its handler."""
    component = rx.ui.pagination.root(
        page=PaginationState.page,
        on_page_change=PaginationState.set_page,
        href=rx.Var.create("/p/{page}"),
    )
    assert component.render()["props"] == [
        "className:sx_fc81d4ff5f_c",
        'getHref:((page) => ("/p/{page}").replaceAll("{page}", String(page)))',
        (
            # The details of a change follow the page.
            "onPageChange:((_ev_0, _ev_1) => (addEvents([(ReflexEvent("
            '"reflex___state____state.tests___units___reflex_components_ui___'
            'components___test_pagination____pagination_state.set_page", '
            '({ ["page"] : _ev_0 }), ({  })))], [_ev_0, _ev_1], ({  }))))'
        ),
        (
            "page:reflex___state____state__tests___units___reflex_components_ui___"
            "components___test_pagination____pagination_state.page_rx_state_"
        ),
        # Bound to state, it is shown the page it last reported until state answers.
        "rxAs:UISDKPagination",
        'rxChange:"onPageChange"',
        'rxValue:"page"',
    ]


def test_pagination_imports_ui_sdk(ui_plugin: UIPlugin):
    """The range's parts are imported too, though they render inside a function."""
    component = rx.ui.pagination(page_count=3)
    assert {
        module: names
        for module, names in component._get_all_imports().items()
        if "ui-sdk" in module
    } == {
        "@ui-sdk/core@0.1.0-beta.17": [ImportVar(tag=None, render=False)],
        PAGINATION: [
            ImportVar(tag="Pagination", alias="UISDKPagination"),
            ImportVar(tag="PaginationList", alias="UISDKPaginationList"),
            ImportVar(tag="PaginationItem", alias="UISDKPaginationItem"),
            ImportVar(tag="PaginationPrevious", alias="UISDKPaginationPrevious"),
            ImportVar(tag="PaginationLink", alias="UISDKPaginationLink"),
            ImportVar(tag="PaginationEllipsis", alias="UISDKPaginationEllipsis"),
            ImportVar(tag="PaginationNext", alias="UISDKPaginationNext"),
        ],
    }


def test_pagination_refuses_a_variant_it_does_not_have(ui_plugin: UIPlugin):
    """A value a prop does not take fails with the name of the component and the values."""
    with pytest.raises(StyleError) as error:
        rx.ui.pagination.root(variant="ghost")  # pyright: ignore[reportArgumentType]
    assert str(error.value) == (
        'rx.ui.pagination.root: unknown variant "ghost". The values are "solid", '
        '"soft", "surface", "outline".'
    )


def test_pagination_takes_numbers_computed_from_state(ui_plugin: UIPlugin):
    """A number computed from state, an int or a float to Python, is a page or a count.

    JavaScript has one kind of number, and arithmetic on a Var of state is a
    Var of ``int | float``: each number prop takes it as it is.
    """
    computed = PaginationState.total * 1.5
    component = rx.ui.pagination.root(
        page=computed,
        default_page=computed,
        page_count=computed,
        total=computed,
        page_size=computed,
        siblings=computed,
        boundaries=computed,
    )
    number = (
        "(reflex___state____state__tests___units___reflex_components_ui___"
        "components___test_pagination____pagination_state.total_rx_state_ * 1.5)"
    )
    assert component.render()["props"] == [
        f"boundaries:{number}",
        "className:sx_fc81d4ff5f_c",
        f"defaultPage:{number}",
        f"page:{number}",
        f"pageCount:{number}",
        f"pageSize:{number}",
        f"siblings:{number}",
        f"total:{number}",
    ]
    link = rx.ui.pagination.link(page=computed)
    assert link.render()["props"][-1] == f"page:{number}"


def test_pagination_numbers_computed_from_state_type_check(
    pyright: Callable[[str], list[tuple[int, str, str]]],
):
    """Pyright takes a Var of arithmetic, a ``NumberVar`` of any number, for each number prop."""
    assert pyright("pagination_numbers") == []
