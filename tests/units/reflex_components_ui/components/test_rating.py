"""Tests for reflex_components_ui.components.rating."""

from collections.abc import Callable
from typing import Any

from reflex_base.utils.imports import ImportVar
from reflex_components_ui.components._icons import PATHS
from reflex_components_ui.plugin import UIPlugin

import reflex as rx

RATING = "@ui-sdk/react@0.1.0-beta.17/rating"


class RatingState(rx.State):
    """What a rating is bound to."""

    score: float | None = 2
    label: str = "{value} of {max}"
    stars: int = 3

    @rx.event
    def set_score(self, score: float | None):
        """Follow the rating.

        Args:
            score: The score, or None when it is cleared.
        """
        self.score = score


def _star(class_name: str) -> dict[str, Any]:
    """The render of a star of Radix Icons.

    Args:
        class_name: The constant of its class names.

    Returns:
        The render.
    """
    return {
        "name": '"svg"',
        "props": [
            '"aria-hidden":true',
            f"className:{class_name}",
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
                    f'd:"{PATHS["star"]}"',
                    'fillRule:"evenodd"',
                ],
                "children": [],
            }
        ],
    }


def test_rating(
    ui_plugin: UIPlugin, declared_styles: Callable[[Any], list[dict[str, Any]]]
):
    """A rating is UI SDK's, its item a star twice: whole, then cut where the score ends.

    The template of the label is the function UI SDK names each score with.
    """
    component = rx.ui.rating(
        default_value=3.5,
        max=10,
        step=0.5,
        deselectable=True,
        disabled=False,
        read_only=False,
        required=True,
        name="score",
        form="f",
        loop=True,
        value_label="{value} of {max}",
        size="3",
        high_contrast=True,
        aria_label="Score",
    )
    assert component.render() == {
        "name": "UISDKRating",
        "props": [
            '"aria-label":"Score"',
            "className:sx_c818a5176e_c",
            "defaultValue:3.5",
            "deselectable:true",
            "disabled:false",
            'form:"f"',
            (
                'getValueLabel:((value, max) => String("{value} of {max}")'
                '.replaceAll("{value}", String(value))'
                '.replaceAll("{max}", String(max)))'
            ),
            "loop:true",
            "max:10",
            'name:"score"',
            "readOnly:false",
            "required:true",
            "step:0.5",
        ],
        "children": [
            {
                "name": "UISDKRatingItem",
                "props": ["className:sx_f95578a4cc_c"],
                "children": [
                    _star("sx_10986ea43d_c"),
                    _star("sx_de26925476_c"),
                ],
            }
        ],
    }
    root, item, star, fill = declared_styles(component)
    assert (
        root["--rx-rating-size"],
        root["--rx-rating-accent"],
        item["--rx-rating-empty-color"],
        star["color"],
        fill["color"],
        fill["clipPath"],
    ) == (
        "var(--space-5)",
        "var(--accent-12)",
        {
            "default": "var(--gray-a6)",
            "[data-highlighted]": "var(--accent-a7)",
            "[data-disabled]": "var(--gray-a4)",
        },
        "var(--rx-rating-empty-color)",
        "var(--rx-rating-filled-color)",
        {
            "default": "inset(0 calc(100% - var(--rating-fill, 0) * 100%) 0 0)",
            ":dir(rtl)": "inset(0 0 0 calc(100% - var(--rating-fill, 0) * 100%))",
        },
    )


def test_rating_item_draws_its_children(ui_plugin: UIPlugin):
    """An item given children draws them for each star in place of the star."""
    component = rx.ui.rating.root(rx.ui.rating.item(rx.el.span("*")))
    assert component.render()["children"] == [
        {
            "name": "UISDKRatingItem",
            "props": ["className:sx_f95578a4cc_c"],
            "children": [
                {"name": '"span"', "props": [], "children": [{"contents": '"*"'}]}
            ],
        }
    ]


def test_rating_bound_to_state(ui_plugin: UIPlugin):
    """A rating bound to state takes its score and hands a change to its handler.

    It shows the score it last reported until the state sends it back, and a
    template in state is filled in the browser as it changes.
    """
    component = rx.ui.rating(
        value=RatingState.score,
        on_value_change=RatingState.set_score,
        value_label=RatingState.label,
    )
    state = (
        "reflex___state____state__tests___units___reflex_components_ui___"
        "components___test_rating____rating_state"
    )
    rendered = component.render()
    assert rendered["name"] == "ReflexUIScoped"
    assert rendered["props"][1:] == [
        (
            f"getValueLabel:((value, max) => String({state}.label_rx_state_)"
            '.replaceAll("{value}", String(value))'
            '.replaceAll("{max}", String(max)))'
        ),
        (
            'onValueChange:((_ev_0, _ev_1) => (addEvents([(ReflexEvent("reflex___state'
            "____state.tests___units___reflex_components_ui___components___"
            'test_rating____rating_state.set_score", ({ ["score"] : _ev_0 }), '
            "({  })))], [_ev_0, _ev_1], ({  }))))"
        ),
        "rxAs:UISDKRating",
        'rxChange:"onValueChange"',
        'rxValue:"value"',
        f"value:{state}.score_rx_state_",
    ]


def test_rating_takes_a_whole_number(ui_plugin: UIPlugin):
    """A rating bound to an int takes it as its score."""
    component = rx.ui.rating(value=RatingState.stars)
    assert component.render()["props"][1:] == [
        (
            "value:reflex___state____state__tests___units___reflex_components_"
            "ui___components___test_rating____rating_state.stars_rx_state_"
        ),
    ]


def test_rating_imports_ui_sdk(ui_plugin: UIPlugin):
    """A page with a rating imports its parts from UI SDK's rating entry, pinned."""
    imports = rx.ui.rating()._get_all_imports()
    assert {
        module: names for module, names in imports.items() if "ui-sdk" in module
    } == {
        "@ui-sdk/core@0.1.0-beta.17": [ImportVar(tag=None, render=False)],
        RATING: [
            ImportVar(tag="Rating", alias="UISDKRating"),
            ImportVar(tag="RatingItem", alias="UISDKRatingItem"),
        ],
    }
