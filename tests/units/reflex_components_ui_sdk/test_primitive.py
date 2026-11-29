"""Tests for reflex_components_ui_sdk.primitive."""

from typing import Any

import pytest
from reflex_components_ui.style import StyleError
from reflex_components_ui_sdk import core, define_primitive, js, slot
from reflex_components_ui_sdk.plugin import UISDKPlugin
from reflex_components_ui_sdk.primitive import Primitive, PrimitiveError

import reflex as rx


def star_rating() -> Primitive:
    """Define the star rating of UI SDK's "Compose Behaviors" guide.

    Returns:
        The primitive.
    """

    def api(context: Any) -> dict[str, Any]:
        change = js.const("change", core.createChange(context))
        roving = js.const(
            "roving",
            core.createRovingFocus(
                context,
                slot="star",
                key="focused",
                remember=False,
                preferred=lambda star: js.number(star.key) == context.store.get().value,
                claims=lambda state, star: js.cond(
                    state.value, js.number(star.key) == state.value, star.key == "1"
                ),
                orientation=lambda: "both",
                loop=lambda: True,
            ),
        )

        def keydown(event: Any, el: Any) -> Any:
            moved = js.const("moved", roving.keydown(event, el))
            return js.cond(
                moved,
                change(
                    "value",
                    js.number(moved.key),
                    reason="list-navigation",
                    event=event,
                ),
            )

        return {
            "roving": roving,
            "rate": lambda value, event: change(
                "value", value, reason="item-press", event=event
            ),
            "keydown": keydown,
        }

    return define_primitive(
        "star-rating",
        options={
            "value": "number",
            "default_value": "number",
            "on_value_change": "callback",
        },
        controlled=["value"],
        state=lambda options: {
            "value": js.coalesce(options.value, options.default_value, 0),
            "focused": None,
        },
        api=api,
        slots={
            "root": slot(role="radiogroup"),
            "star": slot(
                props={"value": "string"},
                role="radio",
                focus="roving",
                attrs=lambda state, part: {
                    "type": "button",
                    "aria-checked": js.string(js.number(part.key) == state.value),
                    "tabindex": part.api.roving.tab_index(state, part),
                    "data-filled": js.cond(js.number(part.key) <= state.value, ""),
                },
                press=lambda part, event: part.api.rate(js.number(part.key), event),
                on={
                    "keydown": lambda event, part: js.cond(
                        part.el, part.api.keydown(event, part.el)
                    )
                },
                bind=lambda el, part: part.api.roving.bind(el, part),
            ),
        },
    )


RATING_MODULE = (
    'import { createChange, createRovingFocus, definePrimitive } from "@ui-sdk/core";\n'
    'import { createParts } from "@ui-sdk/react/primitive";\n'
    "export const starRating = definePrimitive({\n"
    '  name: "star-rating",\n'
    '  options: { value: "number", defaultValue: "number", onValueChange: "callback" },\n'
    '  controlled: ["value"],\n'
    "  state: (options) => ({ value: (options.value ?? options.defaultValue ?? 0), "
    "focused: null }),\n"
    "  api: (context) => { const change = createChange(context); "
    'const roving = createRovingFocus(context, { slot: "star", key: "focused", '
    "remember: false, preferred: (star) => ((Number(star.key) === "
    "context.store.get().value)), claims: (state, star) => ((state.value ? "
    '(Number(star.key) === state.value) : (star.key === "1"))), '
    'orientation: () => ("both"), loop: () => (true) }); return { roving: roving, '
    'rate: (value, event) => (change("value", value, { reason: "item-press", '
    "event: event })), keydown: (event, el) => { const moved = "
    'roving.keydown(event, el); return (moved ? change("value", '
    'Number(moved.key), { reason: "list-navigation", event: event }) : '
    "undefined); } }; },\n"
    "  sync: (options) => ({ ...(options.value === undefined ? {} : "
    "{ value: options.value }) }),\n"
    '  slots: (slot) => ({ root: slot({ role: "radiogroup" }), star: slot({ '
    'props: { value: "string" }, role: "radio", focus: "roving", '
    'attrs: (state, part) => ({ type: "button", "aria-checked": '
    "String((Number(part.key) === state.value)), tabindex: "
    'part.api.roving.tabIndex(state, part), "data-filled": '
    '((Number(part.key) <= state.value) ? "" : undefined) }), '
    "press: (part, event) => (part.api.rate(Number(part.key), event)), "
    "on: { keydown: (event, part) => ((part.el ? part.api.keydown(event, "
    "part.el) : undefined)) }, bind: (el, part) => "
    "(part.api.roving.bind(el, part)) }) }),\n"
    "});\n"
)


def test_compose_behaviors(primitives: dict[str, Primitive]):
    """The star rating of "Compose Behaviors" compiles to the primitive of the guide."""
    rating = star_rating()
    assert primitives == {"star-rating": rating}
    assert rating.path == "reflex-ui-sdk/primitives/star-rating.js"
    assert rating.module_code() == RATING_MODULE.replace(
        'import { createParts } from "@ui-sdk/react/primitive";\n', ""
    )
    rating.create_parts(root="div", star="button")
    rating.create_parts(star="span")
    assert rating.module_code() == (
        RATING_MODULE + "export const { Root: StarRatingRoot, Star: StarRatingStar } = "
        'createParts(starRating, { root: "div", star: "button" });\n'
        "export const { Root: StarRatingRoot2, Star: StarRatingStar2 } = "
        'createParts(starRating, { star: "span" });\n'
    )


class RatingState(rx.State):
    """The state a rating is bound to."""

    stars: int = 2

    @rx.event
    def set_stars(self, value: int, details: dict[str, str]):
        """Take a new rating.

        Args:
            value: The rating.
            details: Why it changed.
        """
        self.stars = value


def test_parts(sdk_plugins: UISDKPlugin):
    """The root takes the options, a star its value, and each is styled by rx.ui."""
    parts = star_rating().create_parts(root="div", star="button")
    root = parts.root(
        parts.star("★", value="1", color="red", aria_label="1 star"),
        value=RatingState.stars,
        on_value_change=RatingState.set_stars,
        title="Rating",
        display="flex",
    )
    state = RatingState.get_full_name()
    assert root.render() == {
        "name": "StarRatingRoot",
        "props": [
            "className:sx_293eff2a48_c",
            (
                f"onValueChange:((_value, _details) => (addEvents([(ReflexEvent("
                f'"{state}.set_stars", ({{ ["value"] : _value, ["details"] : '
                "({ reason: _details?.reason, source: _details?.source }) }), "
                "({  })))], [_value, _details], ({  }))))"
            ),
            'title:"Rating"',
            f"value:{RatingState.stars!s}",
        ],
        "children": [
            {
                "name": "StarRatingStar",
                "props": [
                    '"aria-label":"1 star"',
                    "className:sx_c917de2e8d_c",
                    'value:"1"',
                ],
                "children": [{"contents": '"\\u2605"'}],
            }
        ],
    }
    imports = root._get_all_imports()
    assert {
        library: sorted(str(tag.tag) for tag in tags if tag.tag)
        for library, tags in imports.items()
        if "ui-sdk" in library
    } == {
        "$/reflex-ui-sdk/primitives/star-rating": ["StarRatingRoot", "StarRatingStar"],
        "@ui-sdk/core@0.1.0-beta.17": [],
        "@ui-sdk/react@0.1.0-beta.17": [],
    }
    assert root.add_custom_code() == [
        (
            'const sx_293eff2a48 = stylex.create({ s: {"display": "flex"} });\n'
            "const sx_293eff2a48_c = stylex.props(sx_293eff2a48.s).className;"
        )
    ]
    with pytest.raises(StyleError) as error:
        parts.star(value="1", paddng="1px")
    assert str(error.value) == (
        'star-rating.star: unknown CSS property "paddng". Did you mean "padding"?'
    )


def test_errors(primitives: dict[str, Primitive]):
    """A primitive UI SDK would not take is an error where it is defined."""
    with pytest.raises(PrimitiveError) as error:
        define_primitive("StarRating", slots={})
    assert str(error.value) == (
        "define_primitive: name 'StarRating' must be kebab case, like 'star-rating'."
    )
    with pytest.raises(PrimitiveError) as error:
        define_primitive(
            "bound", state=lambda options: {"v": RatingState.stars}, slots={}
        )
    assert str(error.value) == (
        "define_primitive: bound reads a value of the page, such as a state var, "
        "but its functions run outside React. Give the value to the root of its "
        "parts as an option."
    )
    rating = star_rating()
    # Defined again by the module that defines it, as a reload of the app does.
    assert star_rating() is not rating
    primitives["star-rating"].module = "other_app.rating"
    with pytest.raises(PrimitiveError) as error:
        star_rating()
    assert str(error.value) == (
        "define_primitive: other_app.rating defines a primitive named "
        "'star-rating' already."
    )
    with pytest.raises(PrimitiveError) as error:
        rating.create_parts(root="div", thumb="span")
    assert str(error.value) == (
        "star-rating: create_parts maps thumb, but the slots are root, star."
    )
    with pytest.raises(AttributeError):
        rating.create_parts(root="div").star
