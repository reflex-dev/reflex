"""A rating: the parts of ``@ui-sdk/react/rating``, a row of stars.

UI SDK renders its item once for each star, and in each a radio for every
score the star can pick, over the star: it is a radio group, which the arrow
keys move through and a form submits.
"""

from __future__ import annotations

from typing import Any, ClassVar, Literal

from reflex_base.components.component import Component, ComponentNamespace, field
from reflex_base.components.tags import CommonTag
from reflex_base.event import EventHandler, passthrough_event_spec
from reflex_base.vars.base import Var
from reflex_components_core.core.breakpoints import Responsive

from reflex_components_ui.components._icons import icon
from reflex_components_ui.components._render import text_template
from reflex_components_ui.components._sdk import SDKPart, entry
from reflex_components_ui.event import with_details
from reflex_components_ui.style import ComponentStyles
from reflex_components_ui.styles.rating import RATING, RATING_ITEM
from reflex_components_ui.themes import LiteralAccentColor

_LIBRARY = entry("rating")


class RatingItem(SDKPart):
    """A star: UI SDK renders it once for each, with the radios that pick a score.

    Without children it draws a star, filled in the accent color as far as
    the score covers it. Children are drawn in its place, once for each
    star, and read how full it is from ``--rating-fill``, ``data-filled``
    and ``data-partial``.
    """

    library = _LIBRARY

    tag = "RatingItem"

    styles: ClassVar[ComponentStyles] = RATING_ITEM

    @classmethod
    def create(cls, *children: Any, **props: Any) -> Component:
        """Create a star, the one of Radix Icons unless it is given children.

        Args:
            *children: What each star shows, which needs no events of its own.
            **props: The props of the star.

        Returns:
            The star.
        """
        if not children:
            children = (icon("star", "star"), icon("star", "fill"))
        return super().create(*children, **props)


class RatingRoot(SDKPart):
    """A score out of a number of stars, which a press or the arrow keys pick."""

    _controlled: ClassVar[tuple[tuple[str, str, str, str], ...]] = (
        (
            "value",
            "value",
            "onValueChange",
            "on_value_change",
        ),
    )

    # A form finds the name this submits under, for a handler that types it.
    _is_form_control: ClassVar[bool] = True

    library = _LIBRARY

    tag = "Rating"

    styles: ClassVar[ComponentStyles] = RATING

    size: Var[Responsive[Literal["1", "2", "3"]]] = field(
        doc='The size of the stars: "1" | "2" | "3".'
    )

    color_scheme: Var[LiteralAccentColor] = field(
        doc="The color of the part of the stars the score covers."
    )

    high_contrast: Var[bool] = field(
        doc="Whether the score is drawn in the darkest step of the accent color."
    )

    value: Var[float | int | None] = field(
        doc=(
            "The score, to control the rating with `on_value_change`. None "
            "means no score yet."
        )
    )

    default_value: Var[float | int | None] = field(
        doc="The score at first, when it is not controlled. A form reset returns to it."
    )

    max: Var[int] = field(doc="How many stars there are. 5 by default.")

    step: Var[float | int] = field(
        doc=(
            "The smallest change, as a part of a star: 0.5 makes half stars, "
            "each half its own radio."
        )
    )

    deselectable: Var[bool] = field(
        doc="Whether a press on the checked star clears the score."
    )

    disabled: Var[bool] = field(
        doc="Disables every star: it cannot be focused or changed, and is not submitted."
    )

    read_only: Var[bool] = field(
        doc=(
            "Shows the score as an image that cannot be changed: any score, "
            "such as an average of 4.2."
        )
    )

    required: Var[bool] = field(
        doc="Blocks the submission of the form until there is a score."
    )

    name: Var[str] = field(
        doc="The name the score submits under. Without one, it submits nothing."
    )

    form: Var[str] = field(
        doc="The id of the form the rating belongs to, when it is not inside it."
    )

    loop: Var[bool] = field(
        doc="Whether the arrow keys go round from the last star to the first."
    )

    value_label: Var[str] = field(
        doc=(
            "How each score is named, for its radio and a read-only rating: "
            '"{value}" and "{max}" are replaced by the score and the number of '  # noqa: RUF027
            'stars, as in "{value} of {max}". "1 star" and "3 stars" by default.'  # noqa: RUF027
        )
    )

    on_value_change: EventHandler[
        with_details(passthrough_event_spec(float | None))
    ] = field(
        doc="Fired when a press, a key or a form reset changes the score, with the score."
    )

    def _exclude_props(self) -> list[str]:
        """Keep the template of the label off: it is rendered as a function.

        Returns:
            The props read as styles, and the template of the label.
        """
        return [*super()._exclude_props(), "value_label"]

    def _render(self, props: dict[str, Any] | None = None) -> CommonTag:
        """Render the rating, which names its scores with a function.

        Args:
            props: The props to render (if None, then use get_props).

        Returns:
            The tag, with ``getValueLabel`` when a label is given.
        """
        tag = super()._render(props)
        if self.value_label is None:
            return tag
        return tag.add_props(
            getValueLabel=text_template(self.value_label, ("value", "max"))
        )

    def _get_vars(
        self, include_children: bool = False, ignore_ids: set[int] | None = None
    ):
        """Walk all Vars used in the rating, its label included.

        Args:
            include_children: Whether to include Vars from children.
            ignore_ids: The ids to ignore.

        Yields:
            Each var referenced by the component.
        """
        yield from super()._get_vars(include_children, ignore_ids)
        if self.value_label is not None:
            yield text_template(self.value_label, ("value", "max"))


class HighLevelRating(RatingRoot):
    """A rating with stars."""

    @classmethod
    def create(cls, *children: Any, **props: Any) -> Component:
        """Create a rating, with the stars of Radix Icons unless it is given an item.

        Args:
            *children: The item the rating renders for each star.
            **props: The props of the rating.

        Returns:
            The rating.
        """
        return RatingRoot.create(*(children or (RatingItem.create(),)), **props)


class Rating(ComponentNamespace):
    """A score out of a number of stars."""

    root = staticmethod(RatingRoot.create)
    item = staticmethod(RatingItem.create)
    __call__ = staticmethod(HighLevelRating.create)


rating = Rating()
