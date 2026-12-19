"""Tests for reflex_components_ui.primitive and reflex_components_ui.primitives."""

from collections.abc import Callable
from pathlib import Path
from string import Template
from typing import Any, Literal

import pytest
from reflex_base.config import get_config
from reflex_base.utils.format import to_snake_case
from reflex_base.utils.imports import ImportVar
from reflex_components_ui import js
from reflex_components_ui._ui_sdk_primitives import SDK_PRIMITIVES
from reflex_components_ui.components._primitive import PrimitivePart
from reflex_components_ui.plugin import UIPlugin
from reflex_components_ui.primitive import Primitive, PrimitiveError

import reflex as rx

from .bound import bound
from .render import tree

CORE = "@ui-sdk/core"

core = rx.ui.core


class RatingState(rx.State):
    """What a rating is bound to."""

    stars: int = 2

    @rx.event
    def set_stars(self, value: int):
        """Follow the rating.

        Args:
            value: The stars.
        """
        self.stars = value


def _api(context: js.Expr) -> dict[str, Any]:
    """The api of UI SDK's star rating of "Compose Behaviors", in Python.

    Args:
        context: The context of the instance.

    Returns:
        Its methods and behaviours.
    """
    change = js.const("change", core.create_change(context))
    roving = js.const(
        "roving",
        core.create_roving_focus(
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

    def keydown(event, el):
        moved = js.const("moved", roving.keydown(event, el))
        js.if_(
            moved,
            lambda: js.do(
                change(
                    "value", js.number(moved.key), reason="list-navigation", event=event
                )
            ),
        )

    return {
        "roving": roving,
        "rate": lambda value, event: change(
            "value", value, reason="item-press", event=event
        ),
        "keydown": keydown,
    }


def _rating() -> Primitive:
    """Define UI SDK's star rating of "Compose Behaviors" in Python.

    Returns:
        The primitive.
    """
    return rx.ui.define_primitive(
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
        api=_api,
        agent={"actions": ["setValue"]},
        slots={
            "root": rx.ui.slot(
                role="radiogroup", keys={"none": "Each star handles them."}
            ),
            "star": rx.ui.slot(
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
                    "keydown": lambda event, part: js.if_(
                        part.el, lambda: js.do(part.api.keydown(event, part.el))
                    )
                },
                bind=lambda el, part: part.api.roving.bind(el, part),
            ),
        },
    )


RATING_MODULE = Template("""\
import { createChange as $change, createRovingFocus as $roving, \
definePrimitive as $define } from "@ui-sdk/core";
import { createParts } from "@ui-sdk/react/primitive";
export const StarRating = /* @__PURE__ */ $define({
  name: "star-rating",
  options: { value: "number", defaultValue: "number", onValueChange: "callback" },
  controlled: ["value"],
  state: (options) => ({ value: (options.value ?? options.defaultValue ?? 0), focused: null }),
  api: (context) => { const change = $change(context); \
const roving = $roving(context, { slot: "star", key: "focused", remember: false, \
preferred: (star) => ((Number(star.key) === context.store.get().value)), \
claims: (state, star) => ((state.value ? (Number(star.key) === state.value) : (star.key === "1"))), \
orientation: () => ("both"), loop: () => (true) }); \
return { roving: roving, \
rate: (value, event) => (change("value", value, { reason: "item-press", event: event })), \
keydown: (event, el) => { const moved = roving.keydown(event, el); \
if (moved) { change("value", Number(moved.key), { reason: "list-navigation", event: event }); } } }; },
  agent: { actions: ["setValue"] },
  sync: (options) => ({ ...(options.value === undefined ? {} : { value: options.value }) }),
  slots: (slot) => ({ root: slot({ role: "radiogroup", keys: { none: "Each star handles them." } }), \
star: slot({ props: { value: "string" }, role: "radio", focus: "roving", \
attrs: (state, part) => ({ type: "button", "aria-checked": String((Number(part.key) === state.value)), \
tabindex: part.api.roving.tabIndex(state, part), \
"data-filled": ((Number(part.key) <= state.value) ? "" : undefined) }), \
press: (part, event) => (part.api.rate(Number(part.key), event)), \
on: { keydown: (event, part) => { if (part.el) { part.api.keydown(event, part.el); } } }, \
bind: (el, part) => (part.api.roving.bind(el, part)) }) }),
});
const parts = /* @__PURE__ */ createParts(StarRating, { root: "div", star: "button" });
export const StarRatingRoot = parts.Root;
export const StarRatingStar = parts.Star;
""").substitute(
    change=bound(CORE, "createChange"),
    roving=bound(CORE, "createRovingFocus"),
    define=bound(CORE, "definePrimitive"),
)


def test_rating_is_written_as_ui_sdk_writes_it(primitive_files: dict[str, Any]):
    """The star rating of UI SDK's "Compose Behaviors", in Python, is its module line for line.

    Its parts are mapped twice, the same way: they are exported once.
    """
    rating = _rating()
    assert primitive_files == {}
    rating.create_parts(root="div", star="button")
    rating.create_parts(root="div", star="button")
    assert list(primitive_files) == ["reflex-ui/primitives/star-rating.js"]
    assert primitive_files["reflex-ui/primitives/star-rating.js"]() == RATING_MODULE


@pytest.mark.parametrize(
    ("name", "binding"),
    [("switch", "Switch"), ("create-parts", "CreateParts")],
)
def test_a_name_javascript_reserves_or_imports_is_bound_in_pascal_case(
    primitive_files: dict[str, Any], name: str, binding: str
):
    """A primitive named as a reserved word, or as a function its module imports, still writes a module.

    Its binding is in Pascal case, as the exports of its parts start: no
    reserved word, and no function of UI SDK, is.
    """
    rx.ui.define_primitive(name, slots={"root": rx.ui.slot()}).create_parts(root="div")
    define = bound(CORE, "definePrimitive")
    assert primitive_files[f"reflex-ui/primitives/{name}.js"]() == (
        f'import {{ definePrimitive as {define} }} from "@ui-sdk/core";\n'
        'import { createParts } from "@ui-sdk/react/primitive";\n'
        f"export const {binding} = /* @__PURE__ */ {define}({{\n"
        f'  name: "{name}",\n'
        "  slots: (slot) => ({ root: slot({}) }),\n"
        "});\n"
        f'const parts = /* @__PURE__ */ createParts({binding}, {{ root: "div" }});\n'
        f"export const {binding}Root = parts.Root;\n"
    )


def test_parts_render_bound_to_state(
    ui_plugin: UIPlugin, primitive_files: dict[str, Any]
):
    """The root takes the options, bound to state as any rx.ui control; a star its props and style.

    A handler that takes the value alone is given the value alone.
    """
    stars = _rating().create_parts(root="div", star="button")
    root = stars.root(
        stars.star("★", value="1", color="red"),
        value=RatingState.stars,
        on_value_change=RatingState.set_stars,
        aria_label="Stars",
    )
    assert tree(root.render()) == (
        "ReflexUIScoped",
        [
            '"aria-label":"Stars"',
            (
                "onValueChange:((_ev_0, _ev_1) => (addEvents([(ReflexEvent("
                f'"{RatingState.get_full_name()}.set_stars", '
                '({ ["value"] : _ev_0 }), ({  })))], [_ev_0, _ev_1], ({  }))))'
            ),
            "rxAs:UIPrimitiveStarRatingRoot",
            'rxChange:"onValueChange"',
            'rxValue:"value"',
            f"value:{RatingState.stars!s}",
        ],
        [
            (
                "UIPrimitiveStarRatingStar",
                ["className:sx_c917de2e8d_c", 'value:"1"'],
                ['"\\u2605"'],
            )
        ],
    )
    imports = root._get_all_imports()
    assert imports["$/reflex-ui/primitives/star-rating"] == [
        ImportVar(tag="StarRatingRoot", alias="UIPrimitiveStarRatingRoot"),
        ImportVar(tag="StarRatingStar", alias="UIPrimitiveStarRatingStar"),
    ]
    assert imports["@ui-sdk/core@0.1.0-beta.17"] == [ImportVar(tag=None, render=False)]
    assert imports["@ui-sdk/react@0.1.0-beta.17"] == [ImportVar(tag=None, render=False)]


def test_slots_style_the_parts_by_their_data_slot(
    ui_plugin: UIPlugin, primitive_files: dict[str, Any]
):
    """An element around the parts styles them by the `data-slot` UI SDK gives them."""
    stars = _rating().create_parts(root="div", star="button")
    styled = rx.ui.box(
        stars.root(stars.star("★", value="1")),
        slots={"star-rating-star": {"color": "red"}},
    )
    plain = stars.star("★", value="1", color="red")
    star = tree(styled.render())[2][0][2][0]
    assert star == (
        "UIPrimitiveStarRatingStar",
        [*tree(plain.render())[1]],
        ['"\\u2605"'],
    )


def test_ui_sdk_primitive_with_a_render_function(
    ui_plugin: UIPlugin, primitive_files: dict[str, Any]
):
    """A knob is UI SDK's slider drawn by parts of the app's own.

    A part's children may be a function of the state its slot shows.
    """
    knob = rx.ui.primitives.slider.create_parts(
        root="div", control="div", track="div", thumb="div", thumb_input="input"
    )
    root = knob.root(
        knob.control(knob.track(lambda state: rx.ui.text(state.value))),
        default_value=3,
        min=0,
        orientation="vertical",
    )
    assert tree(root.render()) == (
        "UISDKPrimitiveSliderRoot",
        ["defaultValue:3", "min:0", 'orientation:"vertical"'],
        [
            (
                "UISDKPrimitiveSliderControl",
                [],
                [
                    (
                        "UISDKPrimitiveSliderTrack",
                        [],
                        [
                            (
                                '((rx_tpl_state) => ((jsx("p", ({className:sx_af8fa2456e_c}), '
                                'rx_tpl_state?.["value"]))))'
                            )
                        ],
                    )
                ],
            )
        ],
    )
    assert list(primitive_files) == ["reflex-ui/primitives/ui-sdk/slider.js"]
    module = primitive_files["reflex-ui/primitives/ui-sdk/slider.js"]()
    slider = bound("@ui-sdk/core/slider", "slider")
    assert module == (
        f'import {{ slider as {slider} }} from "@ui-sdk/core/slider";\n'
        'import { createParts } from "@ui-sdk/react/primitive";\n'
        f"const parts = /* @__PURE__ */ createParts({slider}, "
        '{ root: "div", control: "div", track: "div", thumb: "div", "thumb-input": "input" });\n'
        "export const SliderRoot = parts.Root;\n"
        "export const SliderControl = parts.Control;\n"
        "export const SliderTrack = parts.Track;\n"
        "export const SliderThumb = parts.Thumb;\n"
        "export const SliderThumbInput = parts.ThumbInput;\n"
    )
    assert isinstance(root, PrimitivePart)
    assert type(root)._controlled == (  # pyright: ignore[reportAttributeAccessIssue]
        ("value", "value", "onValueChange", "on_value_change"),
    )


def test_a_part_function_inside_another_names_its_state_apart(
    ui_plugin: UIPlugin, primitive_files: dict[str, Any]
):
    """A track's function inside a control's reads both states, each by a name of its own.

    Once the control's function is made, a part's function at the top binds
    the state by its own name again.
    """
    knob = rx.ui.primitives.slider.create_parts(
        root="div", control="div", track="div", thumb="div", thumb_input="input"
    )
    control = knob.control(
        lambda control: knob.track(lambda track: rx.el.span(control.value, track.value))
    )
    track = knob.track(lambda track: rx.el.span(track.value))
    assert (control.render()["children"], track.render()["children"]) == (
        [
            {
                "contents": (
                    "((rx_tpl_state) => ((jsx(UISDKPrimitiveSliderTrack, ({}), "
                    '((rx_tpl_state_1) => ((jsx("span", ({}), rx_tpl_state?.["value"], '
                    'rx_tpl_state_1?.["value"]))))))))'
                )
            }
        ],
        [
            {
                "contents": (
                    '((rx_tpl_state) => ((jsx("span", ({}), rx_tpl_state?.["value"]))))'
                )
            }
        ],
    )


def test_mappings_and_a_root_without_an_element(
    ui_plugin: UIPlugin, primitive_files: dict[str, Any]
):
    """Another mapping of the same primitive is exported beside the first.

    A root left out renders no element: it shares the instance with the parts
    inside. UI SDK's primitive named otherwise in rx.ui is read by its export.
    """
    switch = rx.ui.primitives.switch
    first = switch.create_parts(root="button")
    second = switch.create_parts(input="input", thumb="span")
    assert tree(second.root(second.thumb()).render()) == (
        "UISDKPrimitiveSwitchPrimitiveRoot_2",
        [],
        [("UISDKPrimitiveSwitchPrimitiveThumb_2", [], [])],
    )
    assert tree(first.root().render()) == ("UISDKPrimitiveSwitchPrimitiveRoot", [], [])
    bound_switch = bound("@ui-sdk/core/switch", "switchPrimitive")
    assert primitive_files["reflex-ui/primitives/ui-sdk/switchPrimitive.js"]() == (
        f'import {{ switchPrimitive as {bound_switch} }} from "@ui-sdk/core/switch";\n'
        'import { createParts } from "@ui-sdk/react/primitive";\n'
        f"const parts = /* @__PURE__ */ createParts({bound_switch}, "
        '{ root: "button" });\n'
        "export const SwitchPrimitiveRoot = parts.Root;\n"
        f"const parts_2 = /* @__PURE__ */ createParts({bound_switch}, "
        '{ input: "input", thumb: "span" });\n'
        "export const SwitchPrimitiveRoot_2 = parts_2.Root;\n"
        "export const SwitchPrimitiveInput_2 = parts_2.Input;\n"
        "export const SwitchPrimitiveThumb_2 = parts_2.Thumb;\n"
    )


def test_a_later_mapping_never_takes_the_export_of_a_slot_ending_in_a_digit(
    ui_plugin: UIPlugin, primitive_files: dict[str, Any]
):
    """The exports of a later mapping stay apart from a slot whose name ends in its number."""
    demo = rx.ui.define_primitive(
        "demo", slots={"root": rx.ui.slot(), "root2": rx.ui.slot()}
    )
    first = demo.create_parts(root="div", root2="span")
    second = demo.create_parts(root="section", root2="b")
    assert tree(first.root2().render()) == ("UIPrimitiveDemoRoot2", [], [])
    assert tree(second.root().render()) == ("UIPrimitiveDemoRoot_2", [], [])
    define = bound(CORE, "definePrimitive")
    assert primitive_files["reflex-ui/primitives/demo.js"]() == (
        f'import {{ definePrimitive as {define} }} from "@ui-sdk/core";\n'
        'import { createParts } from "@ui-sdk/react/primitive";\n'
        f"export const Demo = /* @__PURE__ */ {define}({{\n"
        '  name: "demo",\n'
        "  slots: (slot) => ({ root: slot({}), root2: slot({}) }),\n"
        "});\n"
        "const parts = /* @__PURE__ */ createParts(Demo, "
        '{ root: "div", root2: "span" });\n'
        "export const DemoRoot = parts.Root;\n"
        "export const DemoRoot2 = parts.Root2;\n"
        "const parts_2 = /* @__PURE__ */ createParts(Demo, "
        '{ root: "section", root2: "b" });\n'
        "export const DemoRoot_2 = parts_2.Root;\n"
        "export const DemoRoot2_2 = parts_2.Root2;\n"
    )


def test_props_are_typed_by_their_kind(primitive_files: dict[str, Any]):
    """An option is a prop typed by its kind, a callback an event that sends the details."""
    knob = rx.ui.primitives.slider.create_parts(root="div", thumb="div")
    root_part, thumb_part = knob.root(), knob.thumb()
    assert isinstance(root_part, PrimitivePart)
    assert isinstance(thumb_part, PrimitivePart)
    root, thumb = type(root_part), type(thumb_part)
    fields = root.get_fields()
    assert {
        name: fields[name].annotated_type
        for name in ("min", "orientation", "disabled", "value", "name")
    } == {
        "min": rx.Var[float | int],
        "orientation": rx.Var[str],
        "disabled": rx.Var[bool],
        "value": rx.Var[Any],
        "name": rx.Var[str],
    }
    assert {"on_value_change", "on_value_commit"} <= set(root.get_event_triggers())
    assert hasattr(root.get_event_triggers()["on_value_change"], "sends_details")
    assert thumb.get_fields()["index"].annotated_type == rx.Var[float | int]
    assert thumb._ui_slot == "slider-thumb"  # pyright: ignore[reportAttributeAccessIssue]
    assert root._ui_slot == "slider"  # pyright: ignore[reportAttributeAccessIssue]


def test_errors(primitive_files: dict[str, Any]):
    """A name UI SDK would not take, a slot it does not have, or a state var, is an error."""
    with pytest.raises(PrimitiveError) as error:
        rx.ui.define_primitive("StarRating", slots={})
    assert str(error.value) == (
        "define_primitive: name 'StarRating' must be kebab case, like 'star-rating'."
    )
    with pytest.raises(PrimitiveError) as error:
        rx.ui.primitives.slider.create_parts(root="div", knob="div")
    assert str(error.value) == (
        "slider: create_parts maps knob, but the slots are root, control, track, "
        "indicator, thumb, thumb-input, value, input."
    )
    with pytest.raises(PrimitiveError) as error:
        rx.ui.define_primitive(
            "stars",
            state=lambda options: {"value": RatingState.stars},
            slots={"root": rx.ui.slot()},
        )
    assert str(error.value) == (
        "define_primitive: stars reads a value of the page, such as a state var, "
        "but its functions run outside React. Give the value to the root of its "
        "parts as an option."
    )
    with pytest.raises(AttributeError) as error:
        rx.ui.primitives.slider.create_parts(root="div").knob  # pyright: ignore[reportAttributeAccessIssue]
    assert str(error.value) == "No part for the slot 'knob': the parts are root."


def test_primitives_namespace(primitive_files: dict[str, Any]):
    """UI SDK's primitives are named in snake case, without what JavaScript reserves."""
    from reflex_components_ui import primitives

    assert "slider" in dir(primitives)
    assert "checkbox_group" in dir(primitives)
    assert rx.ui.primitives.slider is rx.ui.primitives.slider
    assert rx.ui.primitives.checkbox_group.identifier == "checkboxGroup"
    assert str(rx.ui.primitives.checkbox_group.source) == bound(
        "@ui-sdk/core/checkbox", "checkboxGroup"
    )
    with pytest.raises(AttributeError) as error:
        rx.ui.primitives.knob  # pyright: ignore[reportAttributeAccessIssue]
    assert str(error.value) == (
        f"rx.ui.primitives has no 'knob': UI SDK's primitives are {', '.join(SDK_PRIMITIVES)}."
    )


def test_plugin_writes_the_modules(primitive_files: dict[str, Any]):
    """The plugin writes the module of each primitive the app made parts of."""
    rx.ui.primitives.toggle.create_parts(root="button")
    assets = dict(UIPlugin().get_static_assets())
    toggle = bound("@ui-sdk/core/toggle", "toggle")
    assert assets[Path("reflex-ui/primitives/ui-sdk/toggle.js")] == (
        f'import {{ toggle as {toggle} }} from "@ui-sdk/core/toggle";\n'
        'import { createParts } from "@ui-sdk/react/primitive";\n'
        f'const parts = /* @__PURE__ */ createParts({toggle}, {{ root: "button" }});\n'
        "export const ToggleRoot = parts.Root;\n"
    )


@pytest.mark.parametrize("look", ["radix", "ui-sdk", "none"])
def test_parts_keep_their_styles_under_every_look(
    monkeypatch: pytest.MonkeyPatch,
    declared_styles: Callable[[Any], list[dict[str, Any]]],
    primitive_files: dict[str, Any],
    look: Literal["radix", "ui-sdk", "none"],
):
    """A part has no look of Radix's to lose: the styles it is given are the app's, under any look."""
    monkeypatch.setattr(
        get_config(), "plugins", [UIPlugin(theme=rx.ui.Theme(look=look))]
    )
    knob = rx.ui.primitives.slider.create_parts(root="div", thumb="div")
    assert declared_styles(
        knob.thumb(width="100%", background_color={"[data-dragging]": "red"})
    ) == [
        {"width": "100%", "backgroundColor": {"[data-dragging]": "red"}},
    ]


ROOTLESS = sorted(
    name for name, (_, _, _, _, slots) in SDK_PRIMITIVES.items() if "root" not in slots
)


def test_rootless_primitives_are_the_ones_ui_sdk_has():
    """The primitives of UI SDK without a root slot, whose parts a root shares without an element."""
    assert ROOTLESS == [
        "alert_dialog",
        "autocomplete",
        "checkbox_group",
        "dialog",
        "drawer",
        "field_group",
        "field_set",
        "hover_card",
        "input_group",
        "menu",
        "popover",
        "toggle_group",
        "tooltip",
        "trigger_menu",
    ]


@pytest.mark.parametrize("name", ROOTLESS)
def test_a_rootless_primitive_has_a_root_without_an_element(
    ui_plugin: UIPlugin, primitive_files: dict[str, Any], name: str
):
    """As createParts gives it, the root of a primitive without a root slot only shares the instance.

    It takes the primitive's options, and maps no element.
    """
    primitive = getattr(rx.ui.primitives, name)
    slot = next(iter(primitive.slots))
    parts = primitive.create_parts(**{slot.replace("-", "_"): "div"})
    root = parts.root(getattr(parts, slot.replace("-", "_"))())
    prefix = primitive._prefix
    part = "".join(word.capitalize() for word in slot.split("-"))
    entry, export, *_ = SDK_PRIMITIVES[name]
    source = bound(f"{CORE}/{entry}", export)
    assert tree(root.render()) == (
        f"UISDKPrimitive{prefix}Root",
        [],
        [(f"UISDKPrimitive{prefix}{part}", [], [])],
    )
    assert set(type(root).get_fields()) >= {
        to_snake_case(option)
        for option, kind in primitive.options.items()
        if kind != "callback" and to_snake_case(option) not in {"id", "key"}
    }
    assert primitive_files[primitive.path]().splitlines()[-3:] == [
        f'const parts = /* @__PURE__ */ createParts({source}, {{ "{slot}": "div" }});'
        if "-" in slot
        else f'const parts = /* @__PURE__ */ createParts({source}, {{ {slot}: "div" }});',
        f"export const {prefix}Root = parts.Root;",
        f"export const {prefix}{part} = parts.{part};",
    ]


def test_dialog_parts_render(ui_plugin: UIPlugin, primitive_files: dict[str, Any]):
    """UI SDK's dialog, its root only the options it shares with its trigger and content."""
    dialog = rx.ui.primitives.dialog.create_parts(trigger="button", content="div")
    root = dialog.root(
        dialog.trigger("Open"), dialog.content("Hello"), default_open=False
    )
    assert tree(root.render()) == (
        "UISDKPrimitiveDialogRoot",
        ["defaultOpen:false"],
        [
            ("UISDKPrimitiveDialogTrigger", [], ['"Open"']),
            ("UISDKPrimitiveDialogContent", [], ['"Hello"']),
        ],
    )


class ActionState(rx.State):
    """What a menu's action reaches."""

    ran: str = ""

    @rx.event
    def run(self, value: str):
        """Keep the action that ran.

        Args:
            value: The value of the item.
        """
        self.ran = value


def test_action_options_are_event_handlers(
    ui_plugin: UIPlugin, primitive_files: dict[str, Any]
):
    """An option of the action kind, such as a menu's on_action, sends an event with its first argument.

    UI SDK's details of an action are no change's: the DOM event of a menu's,
    and nothing a handler could be sent.
    """
    menu = rx.ui.primitives.menu.create_parts(trigger="button", content="div")
    root = menu.root(menu.trigger("Open"), on_action=ActionState.run)
    assert tree(root.render())[1] == [
        (
            "onAction:((_value) => (addEvents([(ReflexEvent("
            f'"{ActionState.get_full_name()}.run", ({{ ["value"] : _value }}), ({{  }})))], '
            "[_value], ({  }))))"
        ),
    ]
    assert {
        name
        for name, (_, _, _, options, _) in SDK_PRIMITIVES.items()
        for kind in options.values()
        if kind == "action"
    } == {"button", "command", "menu", "tree", "trigger_menu"}
