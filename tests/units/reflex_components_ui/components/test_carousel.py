"""Tests for reflex_components_ui.components.carousel."""

from collections.abc import Callable
from typing import Any

import pytest
from reflex_base.utils.imports import ImportVar
from reflex_components_ui.components.carousel import (
    _CHEVRON_LEFT,  # pyright: ignore[reportPrivateUsage]
    _PAUSE,  # pyright: ignore[reportPrivateUsage]
    _PLAY,  # pyright: ignore[reportPrivateUsage]
)
from reflex_components_ui.plugin import UIPlugin
from reflex_components_ui.style import StyleError

import reflex as rx

CAROUSEL = "@ui-sdk/react@0.1.0-beta.17/carousel"


class CarouselState(rx.State):
    """What a carousel is bound to."""

    page: int = 1
    playing: bool = False

    @rx.event
    def set_page(self, page: int):
        """Follow the carousel.

        Args:
            page: The page shown, from 1.
        """
        self.page = page

    @rx.event
    def set_playing(self, playing: bool):
        """Follow the rotation of the carousel.

        Args:
            playing: Whether it rotates.
        """
        self.playing = playing


def _icon(path: str, *class_name: str) -> dict[str, Any]:
    """The render of an icon of Radix.

    Args:
        path: Its outline.
        *class_name: The prop of its class names, for an icon its button styles.

    Returns:
        The render.
    """
    return {
        "name": '"svg"',
        "props": [
            '"aria-hidden":true',
            *class_name,
            'fill:"currentcolor"',
            'height:"15"',
            'viewBox:"0 0 15 15"',
            'width:"15"',
            'xmlns:"http://www.w3.org/2000/svg"',
        ],
        "children": [
            {
                "name": '"path"',
                "props": ['clipRule:"evenodd"', f'd:"{path}"', 'fillRule:"evenodd"'],
                "children": [],
            }
        ],
    }


def test_carousel(
    ui_plugin: UIPlugin, declared_styles: Callable[[Any], list[dict[str, Any]]]
):
    """The parts are those of UI SDK, with its props under its names.

    ``align`` reaches UI SDK rather than lining up a flex container, Previous
    shows a named chevron when it is given nothing, and the play toggle the
    icons of play and pause.
    """
    component = rx.ui.carousel.root(
        rx.ui.carousel.viewport(
            rx.ui.carousel.content(rx.ui.carousel.item("One")), id="slides"
        ),
        rx.ui.carousel.previous(),
        rx.ui.carousel.next("Next", variant="surface", size="1", color_scheme="ruby"),
        rx.ui.carousel.indicator_group(
            rx.ui.carousel.indicator(page=1, aria_label="One"),
            aria_label="Choose a slide",
        ),
        rx.ui.carousel.play_toggle(),
        aria_label="Featured",
        default_page=2,
        default_playing=True,
        interval=4000,
        orientation="vertical",
        align="center",
        slides_per_page="auto",
        loop=True,
        skip_snaps=True,
        drag_free=False,
        drag=True,
    )
    assert component.render() == {
        "name": "UISDKCarousel",
        "props": [
            'align:"center"',
            '"aria-label":"Featured"',
            "className:sx_7447947095_c",
            "defaultPage:2",
            "defaultPlaying:true",
            "drag:true",
            "dragFree:false",
            "interval:4000",
            "loop:true",
            'orientation:"vertical"',
            "skipSnaps:true",
            'slidesPerPage:"auto"',
        ],
        "children": [
            {
                "name": "UISDKCarouselViewport",
                "props": ["className:sx_0438fd525a_c", 'id:"slides"', "ref:ref_slides"],
                "children": [
                    {
                        "name": "UISDKCarouselContent",
                        "props": ["className:sx_9474173e39_c"],
                        "children": [
                            {
                                "name": "UISDKCarouselItem",
                                "props": ["className:sx_9ee8a11c0b_c"],
                                "children": [{"contents": '"One"'}],
                            }
                        ],
                    }
                ],
            },
            {
                "name": "UISDKCarouselPrevious",
                "props": [
                    '"aria-label":"Previous slide"',
                    "className:sx_e6dafa2edb_c",
                ],
                "children": [_icon(_CHEVRON_LEFT)],
            },
            {
                "name": "UISDKCarouselNext",
                "props": [
                    'className:sx_72acbb1eae_c + " " + reflexUIClasses_e201574881'
                ],
                "children": [{"contents": '"Next"'}],
            },
            {
                "name": "UISDKCarouselIndicatorGroup",
                "props": ['"aria-label":"Choose a slide"', "className:sx_75a0b8d4b6_c"],
                "children": [
                    {
                        "name": "UISDKCarouselIndicator",
                        "props": [
                            '"aria-label":"One"',
                            "className:sx_9bbc67e328_c",
                            "page:1",
                        ],
                        "children": [],
                    }
                ],
            },
            {
                "name": "UISDKCarouselPlayToggle",
                "props": ['"aria-label":"Rotate slides"', "className:sx_dd5a8a4d2a_c"],
                "children": [
                    _icon(_PLAY, "className:sx_1ac29574ba_c"),
                    _icon(_PAUSE, "className:sx_9fc4964aea_c"),
                ],
            },
        ],
    }
    styles = declared_styles(component)
    content, previous, indicator, toggle, play, pause = (
        styles[2],
        styles[4],
        styles[7],
        styles[8],
        styles[9],
        styles[10],
    )
    assert (
        content["flexDirection"],
        content["gap"],
        previous["backgroundColor"]["default"],
        previous["width"],
        indicator["backgroundColor"],
        indicator["display"],
        toggle["--rx-carousel-play"],
        play["display"],
        pause["display"],
    ) == (
        {"default": "row", "[data-orientation='vertical']": "column"},
        "var(--carousel-gap)",
        "var(--accent-a3)",
        "var(--base-button-height)",
        {
            "default": "var(--gray-a5)",
            "@media (hover: hover)": {":hover:not([data-selected])": "var(--gray-a7)"},
            "[data-selected]": "var(--accent-9)",
        },
        {"default": "block", "[hidden]": "none"},
        {"default": "block", "[data-playing]": "none"},
        "var(--rx-carousel-play)",
        "var(--rx-carousel-pause)",
    )


def test_carousel_bound_to_state(ui_plugin: UIPlugin):
    """A carousel bound to state takes its page and rotation, and hands each change to its handlers."""
    component = rx.ui.carousel.root(
        page=CarouselState.page,
        playing=CarouselState.playing,
        on_page_change=CarouselState.set_page,
        on_page_change_complete=CarouselState.set_page,
        on_playing_change=CarouselState.set_playing,
    )
    state = (
        "reflex___state____state.tests___units___reflex_components_ui___"
        "components___test_carousel____carousel_state"
    )
    # A change hands its details after the value; the end of a move has none.
    page = (
        f'((_ev_0, _ev_1) => (addEvents([(ReflexEvent("{state}.set_page", '
        '({ ["page"] : _ev_0 }), ({  })))], [_ev_0, _ev_1], ({  }))))'
    )
    page_complete = (
        f'((_ev_0) => (addEvents([(ReflexEvent("{state}.set_page", '
        '({ ["page"] : _ev_0 }), ({  })))], [_ev_0], ({  }))))'
    )
    playing = (
        f'((_ev_0, _ev_1) => (addEvents([(ReflexEvent("{state}.set_playing", '
        '({ ["playing"] : _ev_0 }), ({  })))], [_ev_0, _ev_1], ({  }))))'
    )
    bound = (
        "reflex___state____state__tests___units___reflex_components_ui___"
        "components___test_carousel____carousel_state"
    )
    assert component.render()["props"] == [
        "className:sx_7447947095_c",
        f"onPageChange:{page}",
        f"onPageChangeComplete:{page_complete}",
        f"onPlayingChange:{playing}",
        f"page:{bound}.page_rx_state_",
        f"playing:{bound}.playing_rx_state_",
        # Bound to state, it is shown the page it last reported until state answers.
        "rxAs:UISDKCarousel",
        'rxChange:"onPageChange"',
        'rxValue:"page"',
    ]


def test_carousel_imports_ui_sdk(ui_plugin: UIPlugin):
    """A page with a carousel imports the parts it renders from their own entry."""
    component = rx.ui.carousel.root(
        rx.ui.carousel.viewport(rx.ui.carousel.content(rx.ui.carousel.item("A"))),
        rx.ui.carousel.next(),
    )
    assert {
        module: names
        for module, names in component._get_all_imports().items()
        if "ui-sdk" in module
    } == {
        "@ui-sdk/core@0.1.0-beta.17": [ImportVar(tag=None, render=False)],
        CAROUSEL: [
            ImportVar(tag="Carousel", alias="UISDKCarousel"),
            ImportVar(tag="CarouselViewport", alias="UISDKCarouselViewport"),
            ImportVar(tag="CarouselContent", alias="UISDKCarouselContent"),
            ImportVar(tag="CarouselItem", alias="UISDKCarouselItem"),
            ImportVar(tag="CarouselNext", alias="UISDKCarouselNext"),
        ],
    }


def test_carousel_refuses_an_alignment_it_does_not_have(ui_plugin: UIPlugin):
    """A value a prop does not take fails with the name of the component and the values."""
    with pytest.raises(StyleError) as error:
        rx.ui.carousel.root(align="stretch")  # pyright: ignore[reportArgumentType]
    assert str(error.value) == (
        'rx.ui.carousel.root: unknown align "stretch". Did you mean "start"? The values are "start", '
        '"center", "end".'
    )
