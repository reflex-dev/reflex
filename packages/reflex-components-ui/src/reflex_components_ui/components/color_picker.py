"""A color picker: the parts of ``@ui-sdk/react/color-picker``, drawn as Radix Themes draws a control.

UI SDK moves the thumbs of the area and of the sliders with the pointer and
the keys, reads any CSS color typed in an input, picks a preset or a color
from the screen, names each part for screen readers and keeps the value in
an input a form submits. Its value is a CSS color, as text.
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any, ClassVar, Literal

from reflex_base.components.component import Component, ComponentNamespace, field
from reflex_base.event import EventHandler, passthrough_event_spec
from reflex_base.vars.base import Var
from reflex_components_core.core.breakpoints import Responsive
from reflex_components_core.core.cond import cond
from reflex_components_core.core.foreach import foreach
from reflex_components_core.el import elements

from reflex_components_ui.base import Part
from reflex_components_ui.components._group import descendants, literal
from reflex_components_ui.components._icons import icon
from reflex_components_ui.components._sdk import SDKPart, entry
from reflex_components_ui.event import with_details
from reflex_components_ui.style import ComponentStyles
from reflex_components_ui.styles.color_picker import (
    COLOR_PICKER,
    COLOR_PICKER_AREA,
    COLOR_PICKER_AREA_CANVAS,
    COLOR_PICKER_AREA_THUMB,
    COLOR_PICKER_CHANNEL_INPUT,
    COLOR_PICKER_EYE_DROPPER,
    COLOR_PICKER_INPUT,
    COLOR_PICKER_SLIDER,
    COLOR_PICKER_SLIDER_THUMB,
    COLOR_PICKER_SWATCH,
    COLOR_PICKER_SWATCH_ITEM,
    COLOR_PICKER_SWATCHES,
)
from reflex_components_ui.themes import LiteralAccentColor, LiteralRadius

_LIBRARY = entry("color-picker")

LiteralColorPickerSpace = Literal["hsv", "hsl", "srgb", "oklch"]
LiteralColorFormat = Literal[
    "hex",
    "srgb",
    "srgb-linear",
    "display-p3",
    "hsl",
    "hwb",
    "lab",
    "lch",
    "oklab",
    "oklch",
    "xyz-d65",
    "xyz-d50",
]
LiteralColorChannel = Literal[
    "hue",
    "saturation",
    "brightness",
    "lightness",
    "chroma",
    "red",
    "green",
    "blue",
    "alpha",
]
LiteralOrientation = Literal["horizontal", "vertical"]


class ColorPickerPart(SDKPart):
    """A part of a color picker, which takes its size and variant from the picker."""

    library = _LIBRARY

    def _post_init(self, *args, **kwargs):
        """Initialize the part, with the look of a picker without props.

        Args:
            *args: Args to initialize the component.
            **kwargs: Kwargs to initialize the component.
        """
        # What the style table reads as variants: the picker sets them.
        self._size: Any = None
        self._variant: Any = None
        super()._post_init(*args, **kwargs)

    def _join(self, picker: ColorPickerRoot) -> None:
        """Take the size and the variant of the picker the part is in.

        Args:
            picker: The picker.
        """
        self._size = picker.size
        self._variant = picker.variant
        # Its parts take their styles again: the size is one of theirs.
        for part in descendants(self, Part):
            part._merged = None  # pyright: ignore[reportAttributeAccessIssue]
        self._merge_styles()  # pyright: ignore[reportAttributeAccessIssue]


class ColorPickerRoot(SDKPart):
    """Choose a color, by dragging across an area and along sliders, typing it or picking a preset."""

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

    tag = "ColorPicker"

    styles: ClassVar[ComponentStyles] = COLOR_PICKER

    size: Var[Responsive[Literal["1", "2", "3"]]] = field(
        doc='The size of the parts of the picker: "1" | "2" | "3". Defaults to "2".'
    )

    variant: Var[Literal["classic", "surface", "soft"]] = field(
        doc='The look of the text inputs of the picker: "classic" | "surface" | "soft". Defaults to "surface".'
    )

    color_scheme: Var[LiteralAccentColor] = field(
        doc="Override the theme's accent color for the picker: the soft inputs and the focus of the thumbs."
    )

    radius: Var[LiteralRadius] = field(
        doc='Override the theme radius for the picker: "none" | "small" | "medium" | "large" | "full".'
    )

    value: Var[str] = field(
        doc='The color, as CSS, like "#0ea5e9" or "oklch(0.62 0.19 259)". Pass it with on_value_change to control the picker.'
    )

    default_value: Var[str] = field(
        doc="The color at first, when uncontrolled. A form reset returns to it. Without one, the picker starts at black."
    )

    space: Var[LiteralColorPickerSpace] = field(
        doc=(
            'The space the parts edit in, which decides their channels: "hsv" '
            '(hue, saturation, brightness; the default), "hsl" (hue, saturation, '
            'lightness), "srgb" (red, green, blue) or "oklch" (lightness, chroma, '
            "hue). It also decides how the value is written, unless format says."
        )
    )

    format: Var[LiteralColorFormat] = field(
        doc='How the value is written: "hex", or a space in its CSS syntax, like "oklch".'
    )

    gamut: Var[Literal["srgb", "p3"] | bool] = field(
        doc=(
            'The colors the value can hold: "srgb" (the default), "p3" for the '
            "colors of wide-gamut screens, or False for any color. A drag can "
            "go past the edge; the value is the closest color inside it."
        )
    )

    disabled: Var[bool] = field(
        doc="Disables every part: they can't be focused or changed, and the value isn't submitted."
    )

    read_only: Var[bool] = field(
        doc="Keeps the parts focusable and the value submitted, but stops changes."
    )

    required: Var[bool] = field(
        doc="Marks the picker required, with data-required. A picker always has a value, so it never blocks a form."
    )

    name: Var[str] = field(
        doc="The name the value submits under. Without one, the picker submits nothing."
    )

    form: Var[str] = field(
        doc="The id of a form to belong to, when the picker isn't inside it."
    )

    on_value_change: EventHandler[with_details(passthrough_event_spec(str))] = field(
        doc="Fired while the value changes, on every step of a drag or a key, with the color as CSS."
    )

    on_value_commit: EventHandler[with_details(passthrough_event_spec(str))] = field(
        doc="Fired once an interaction that changed the value ends: the pointer lifts, a key is pressed, a color is typed or a preset is picked. For saving."
    )

    def _post_init(self, *args, **kwargs):
        """Initialize the picker, and give its parts its size and variant.

        Args:
            *args: Args to initialize the component.
            **kwargs: Kwargs to initialize the component.
        """
        super()._post_init(*args, **kwargs)
        for part in descendants(self, ColorPickerPart, ColorPickerRoot):
            part._join(self)


class ColorPickerArea(ColorPickerPart):
    """A surface for two channels: saturation across and brightness up, by default."""

    tag = "ColorPickerArea"

    styles: ClassVar[ComponentStyles] = COLOR_PICKER_AREA

    x: Var[LiteralColorChannel] = field(doc="The channel across, left to right.")

    y: Var[LiteralColorChannel] = field(doc="The channel up, bottom to top.")


class ColorPickerAreaCanvas(ColorPickerPart):
    """Paints the area pixel by pixel, for channels no gradient draws, like OKLCH's chroma by lightness."""

    tag = "ColorPickerAreaCanvas"

    styles: ClassVar[ComponentStyles] = COLOR_PICKER_AREA_CANVAS


class ColorPickerAreaThumb(ColorPickerPart):
    """The thumb of the area: a slider screen readers hear as both channels."""

    tag = "ColorPickerAreaThumb"

    styles: ClassVar[ComponentStyles] = COLOR_PICKER_AREA_THUMB


class ColorPickerSlider(ColorPickerPart):
    """A track for one channel, like the hue or the alpha."""

    tag = "ColorPickerSlider"

    styles: ClassVar[ComponentStyles] = COLOR_PICKER_SLIDER

    channel: Var[LiteralColorChannel] = field(
        doc='The channel the slider edits, like "hue" or "alpha".'
    )

    orientation: Var[LiteralOrientation] = field(
        doc='The axis of the slider: "horizontal" (the default) or "vertical", which grows upward.'
    )


class ColorPickerSliderThumb(ColorPickerPart):
    """The thumb of a slider."""

    tag = "ColorPickerSliderThumb"

    styles: ClassVar[ComponentStyles] = COLOR_PICKER_SLIDER_THUMB


class ColorPickerSwatch(ColorPickerPart):
    """The color itself, named for screen readers, like "vivid blue"."""

    tag = "ColorPickerSwatch"

    styles: ClassVar[ComponentStyles] = COLOR_PICKER_SWATCH


class ColorPickerInput(ColorPickerPart, elements.Input):
    """A text input that reads any CSS color on Enter or when it is left."""

    tag = "ColorPickerInput"

    styles: ClassVar[ComponentStyles] = COLOR_PICKER_INPUT


class ColorPickerChannelInput(ColorPickerPart, elements.Input):
    """A number input for one channel, in the units people read it in, like 0 to 255 for red."""

    tag = "ColorPickerChannelInput"

    styles: ClassVar[ComponentStyles] = COLOR_PICKER_CHANNEL_INPUT

    channel: Var[LiteralColorChannel] = field(
        doc='The channel the input edits, like "hue" or "alpha".'
    )


class ColorPickerEyeDropper(ColorPickerPart):
    """A button that picks a color from the screen, where the browser can: hidden elsewhere."""

    tag = "ColorPickerEyeDropper"

    styles: ClassVar[ComponentStyles] = COLOR_PICKER_EYE_DROPPER

    @classmethod
    def create(cls, *children: Any, **props: Any) -> Component:
        """Create the button, with the icon of an eye dropper unless it is given children.

        Args:
            *children: What the button shows.
            **props: The props of the button.

        Returns:
            The button.
        """
        return super().create(*(children or (icon("eye_dropper", "icon"),)), **props)


class ColorPickerSwatches(ColorPickerPart):
    """A list of preset colors, one tab stop that the arrow keys move through."""

    tag = "ColorPickerSwatches"

    styles: ClassVar[ComponentStyles] = COLOR_PICKER_SWATCHES


class ColorPickerSwatchItem(ColorPickerPart):
    """A preset color: pressing it sets the value."""

    tag = "ColorPickerSwatchItem"

    styles: ClassVar[ComponentStyles] = COLOR_PICKER_SWATCH_ITEM

    value: Var[str] = field(doc="The color it picks, as any CSS color.")


class HighLevelColorPicker(ColorPickerRoot):
    """A color picker with the usual parts: an area, a hue slider, a swatch and an input."""

    presets: Var[Sequence[str]] = field(
        doc="Preset colors, shown as swatches below the picker."
    )

    alpha: Var[bool] = field(doc="Whether the picker has a slider for the alpha.")

    @classmethod
    def create(cls, *children: Any, **props: Any) -> Component:
        """Create a color picker with its usual parts.

        Args:
            *children: More parts, after the usual ones.
            **props: The props of the picker. ``presets`` adds a list of
                preset colors, and ``alpha=True`` a slider for the alpha.

        Returns:
            The picker.
        """
        presets = props.pop("presets", None)
        alpha = literal(props.pop("alpha", False))
        sliders: list[Any] = [
            ColorPickerSlider.create(ColorPickerSliderThumb.create(), channel="hue")
        ]
        if isinstance(alpha, Var) or alpha:
            slider = ColorPickerSlider.create(
                ColorPickerSliderThumb.create(), channel="alpha"
            )
            # Bound to state, the slider is shown by its value in the browser.
            sliders.append(cond(alpha, slider) if isinstance(alpha, Var) else slider)
        parts: list[Any] = [
            ColorPickerArea.create(ColorPickerAreaThumb.create()),
            Part.create(
                ColorPickerSwatch.create(),
                Part.create(*sliders, part="column"),
                part="row",
            ),
            Part.create(
                ColorPickerInput.create(aria_label="Color"),
                ColorPickerEyeDropper.create(aria_label="Pick a color from the screen"),
                part="row",
            ),
        ]
        if presets is not None:
            items = (
                [
                    foreach(
                        presets, lambda color: ColorPickerSwatchItem.create(value=color)
                    )
                ]
                if isinstance(presets, Var)
                else [ColorPickerSwatchItem.create(value=color) for color in presets]
            )
            parts.append(ColorPickerSwatches.create(*items, aria_label="Presets"))
        return ColorPickerRoot.create(*parts, *children, **props)


class ColorPicker(ComponentNamespace):
    """Choose a color by dragging across an area and along sliders, typing any CSS color, or picking a preset."""

    root = staticmethod(ColorPickerRoot.create)
    area = staticmethod(ColorPickerArea.create)
    area_canvas = staticmethod(ColorPickerAreaCanvas.create)
    area_thumb = staticmethod(ColorPickerAreaThumb.create)
    slider = staticmethod(ColorPickerSlider.create)
    slider_thumb = staticmethod(ColorPickerSliderThumb.create)
    swatch = staticmethod(ColorPickerSwatch.create)
    input = staticmethod(ColorPickerInput.create)
    channel_input = staticmethod(ColorPickerChannelInput.create)
    eye_dropper = staticmethod(ColorPickerEyeDropper.create)
    swatches = staticmethod(ColorPickerSwatches.create)
    swatch_item = staticmethod(ColorPickerSwatchItem.create)
    __call__ = staticmethod(HighLevelColorPicker.create)


color_picker = ColorPicker()
