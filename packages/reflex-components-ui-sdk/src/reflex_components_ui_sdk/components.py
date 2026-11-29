"""Components of UI SDK, whose parts an app composes and styles in Python."""

from __future__ import annotations

from typing import ClassVar

from reflex_base.event import EventHandler
from reflex_base.vars.base import Var
from reflex_components_core.el import elements

from reflex_components_ui_sdk.constants import REACT
from reflex_components_ui_sdk.parts import SDKPart, change_event, value_event


class Rating(SDKPart, elements.Div):
    """A score picked from a row of stars: ``Rating`` of ``@ui-sdk/react/rating``.

    Its children render once per star, as a `RatingItem`. Its root renders
    ``data-slot="rating"``; each star ``data-filled`` up to the value, and
    ``--rating-fill`` with how full it is.
    """

    library = f"{REACT}/rating"
    tag = "Rating"
    _part_name: ClassVar[str] = "ui_sdk.rating"

    # The value, which makes the rating controlled.
    value: Var[float | None]

    # The value it starts with, uncontrolled.
    default_value: Var[float | None]

    # How many stars.
    max: Var[int]

    # The smallest change: 0.5 for half stars.
    step: Var[float]

    # Whether pressing the selected star clears the value.
    deselectable: Var[bool]

    # Whether it takes no input.
    disabled: Var[bool]

    # Whether its value shows but does not change.
    read_only: Var[bool]

    # Whether a form needs a value.
    required: Var[bool]

    # The name of its value in a form.
    name: Var[str]

    # Whether the arrow keys wrap around.
    loop: Var[bool]

    # Fired with the requested value and its details (reason and source).
    on_value_change: EventHandler[change_event, value_event]


class RatingItem(SDKPart, elements.Span):
    """One star of a `Rating`: put its icon inside."""

    library = f"{REACT}/rating"
    tag = "RatingItem"
    _part_name: ClassVar[str] = "ui_sdk.rating_item"


class Toggle(SDKPart, elements.Button):
    """A button that stays pressed: ``Toggle`` of ``@ui-sdk/react/toggle``.

    It renders ``aria-pressed`` and ``data-pressed`` while pressed.
    """

    library = f"{REACT}/toggle"
    tag = "Toggle"
    _part_name: ClassVar[str] = "ui_sdk.toggle"

    # Whether it is pressed, which makes it controlled.
    pressed: Var[bool]

    # Whether it starts pressed, uncontrolled.
    default_pressed: Var[bool]

    # Whether it takes no input.
    disabled: Var[bool]

    # Fired with the requested state and its details (reason and source).
    on_pressed_change: EventHandler[change_event, value_event]


rating = Rating.create
rating_item = RatingItem.create
toggle = Toggle.create
