import re
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

import pytest
from reflex_base.components.component import Component
from reflex_base.constants.state import FIELD_MARKER
from reflex_base.vars.base import Var
from reflex_base.vars.number import NumberVar
from reflex_base.vars.sequence import ArrayVar
from reflex_components_core.core.foreach import (
    Foreach,
    ForeachRenderError,
    ForeachVarError,
    foreach,
)
from reflex_components_radix.themes.layout.box import box
from reflex_components_radix.themes.typography.text import text

import reflex as rx
from reflex import el
from reflex.state import BaseState, ComponentState


@dataclass
class ForEachTag:
    """A tag for testing the ForEach component."""

    name: str = ""


class ForEachState(BaseState):
    """A state for testing the ForEach component."""

    colors_list: list[str] = ["red", "yellow"]
    nested_colors_list: list[list[str]] = [["red", "yellow"], ["blue", "green"]]
    colors_dict_list: list[dict[str, str]] = [
        {
            "name": "red",
        },
        {"name": "yellow"},
    ]
    colors_nested_dict_list: list[dict[str, list[str]]] = [{"shades": ["light-red"]}]
    primary_color: dict[str, str] = {"category": "primary", "name": "red"}
    color_with_shades: dict[str, list[str]] = {
        "red": ["orange", "yellow"],
        "yellow": ["orange", "green"],
    }
    nested_colors_with_shades: dict[str, dict[str, list[dict[str, str]]]] = {
        "primary": {"red": [{"shade": "dark"}]}
    }
    color_tuple: tuple[str, str] = (
        "red",
        "yellow",
    )
    colors_set: set[str] = {"red", "green"}
    bad_annotation_list: list = [["red", "orange"], ["yellow", "blue"]]
    color_index_tuple: tuple[int, str] = (0, "red")
    unicode_string: str = "a\U0001f600b"

    default_factory_list: rx.Field[list[ForEachTag]] = rx.field(default_factory=list)

    optional_list: rx.Field[list[str] | None] = rx.field(None)
    optional_list_value: rx.Field[list[str] | None] = rx.field(["red", "yellow"])
    optional_dict: rx.Field[dict[str, str] | None] = rx.field(None)
    optional_dict_value: rx.Field[dict[str, str] | None] = rx.field({"name": "red"})


class ComponentStateTest(ComponentState):
    """A test component state."""

    foo: bool

    @classmethod
    def get_component(cls, *children, **props) -> Component:
        """Get the component.

        Args:
            children: The children components.
            props: The component props.

        Returns:
            The component.
        """
        return el.div(*children, **props)


def display_color(color):
    assert color._var_type is str
    return box(text(color))


def display_color_name(color):
    assert color._var_type == dict[str, str]
    return box(text(color["name"]))


def display_shade(color):
    assert color._var_type == dict[str, list[str]]
    return box(text(color["shades"][0]))


def display_primary_colors(color):
    assert color._var_type == tuple[str, str]
    return box(text(color[0]), text(color[1]))


def display_color_with_shades(color):
    assert color._var_type == tuple[str, list[str]]
    return box(text(color[0]), text(color[1][0]))


def display_nested_color_with_shades(color):
    assert color._var_type == tuple[str, dict[str, list[dict[str, str]]]]
    return box(text(color[0]), text(color[1]["red"][0]["shade"]))


def show_shade(item):
    return text(item[1][0]["shade"])


def display_nested_color_with_shades_v2(color):
    assert color._var_type == tuple[str, dict[str, list[dict[str, str]]]]
    return box(text(foreach(color[1], show_shade)))


def display_color_tuple(color):
    assert color._var_type is str
    return box(text(color))


def display_colors_set(color):
    assert color._var_type is str
    return box(text(color))


def display_nested_list_element(element: ArrayVar[list[str]], index: NumberVar[int]):
    assert element._var_type == list[str]
    assert index._var_type is int
    return box(text(element[index]))


def display_color_index_tuple(color):
    assert color._var_type == int | str
    return box(text(color))


@pytest.mark.parametrize(
    ("state_var", "render_fn", "render_dict"),
    [
        (
            ForEachState.colors_list,
            display_color,
            {
                "iterable_state": f"{ForEachState.get_full_name()}.colors_list"
                + FIELD_MARKER,
            },
        ),
        (
            ForEachState.colors_dict_list,
            display_color_name,
            {
                "iterable_state": f"{ForEachState.get_full_name()}.colors_dict_list"
                + FIELD_MARKER,
            },
        ),
        (
            ForEachState.colors_nested_dict_list,
            display_shade,
            {
                "iterable_state": f"{ForEachState.get_full_name()}.colors_nested_dict_list"
                + FIELD_MARKER,
            },
        ),
        (
            ForEachState.primary_color,
            display_primary_colors,
            {
                "iterable_state": f"Object.entries({ForEachState.get_full_name()}.primary_color{FIELD_MARKER} ?? {{}})",
            },
        ),
        (
            ForEachState.color_with_shades,
            display_color_with_shades,
            {
                "iterable_state": f"Object.entries({ForEachState.get_full_name()}.color_with_shades{FIELD_MARKER} ?? {{}})",
            },
        ),
        (
            ForEachState.nested_colors_with_shades,
            display_nested_color_with_shades,
            {
                "iterable_state": f"Object.entries({ForEachState.get_full_name()}.nested_colors_with_shades{FIELD_MARKER} ?? {{}})",
            },
        ),
        (
            ForEachState.nested_colors_with_shades,
            display_nested_color_with_shades_v2,
            {
                "iterable_state": f"Object.entries({ForEachState.get_full_name()}.nested_colors_with_shades{FIELD_MARKER} ?? {{}})",
            },
        ),
        (
            ForEachState.color_tuple,
            display_color_tuple,
            {
                "iterable_state": f"{ForEachState.get_full_name()}.color_tuple"
                + FIELD_MARKER,
            },
        ),
        (
            ForEachState.colors_set,
            display_colors_set,
            {
                "iterable_state": f"{ForEachState.get_full_name()}.colors_set"
                + FIELD_MARKER,
            },
        ),
        (
            ForEachState.nested_colors_list,
            lambda el, i: display_nested_list_element(el, i),
            {
                "iterable_state": f"{ForEachState.get_full_name()}.nested_colors_list"
                + FIELD_MARKER,
            },
        ),
        (
            ForEachState.color_index_tuple,
            display_color_index_tuple,
            {
                "iterable_state": f"{ForEachState.get_full_name()}.color_index_tuple"
                + FIELD_MARKER,
            },
        ),
        (
            ForEachState.unicode_string,
            display_color,
            {
                "iterable_state": f'Array.from(({ForEachState.get_full_name()}.unicode_string{FIELD_MARKER}) ?? "")',
            },
        ),
    ],
)
def test_foreach_render(state_var, render_fn, render_dict):
    """Test that the foreach component renders without error.

    Args:
        state_var: the state var.
        render_fn: The render callable
        render_dict: return dict on calling `component.render`
    """
    component = Foreach.create(state_var, render_fn)

    rend = component.render()
    assert rend["iterable_state"] == render_dict["iterable_state"]

    # Make sure the index vars are unique.
    arg_index = rend["arg_index"]
    assert isinstance(arg_index, str)


def test_foreach_bad_annotations():
    """Test that the foreach component raises a ForeachVarError if the iterable is of type Any."""
    with pytest.raises(ForeachVarError):
        Foreach.create(
            ForEachState.bad_annotation_list,
            lambda sublist: Foreach.create(sublist, lambda color: text(color)),
        )


def test_foreach_no_param_in_signature():
    """Test that the foreach component raises a ForeachRenderError if no parameters are passed."""
    with pytest.raises(ForeachRenderError):
        Foreach.create(
            ForEachState.colors_list,
            lambda: text("color"),
        )


def test_foreach_too_many_params_in_signature():
    """Test that the foreach component raises a ForeachRenderError if too many parameters are passed."""
    with pytest.raises(ForeachRenderError):
        Foreach.create(
            ForEachState.colors_list,
            lambda color, index, extra: text(color),
        )


class _BoundRenderFns:
    """Render functions bound to a class or an instance."""

    @classmethod
    def color(cls, color: Var[str]) -> Component:
        """Render a color.

        Args:
            color: The color.

        Returns:
            The rendered color.
        """
        return text(color)

    @classmethod
    def color_with_index(cls, color: Var[str], index: NumberVar[int]) -> Component:
        """Render a color with its index.

        Args:
            color: The color.
            index: The index of the color.

        Returns:
            The rendered color.
        """
        return text(color, index)

    def instance_color_with_index(
        self, color: Var[str], index: NumberVar[int]
    ) -> Component:
        """Render a color with its index.

        Args:
            color: The color.
            index: The index of the color.

        Returns:
            The rendered color.
        """
        return text(color, index)

    @classmethod
    def color_with_keyword_only(
        cls, color: Var[str], *, key: str | None = None
    ) -> Component:
        """Render a color with a keyword-only parameter, which takes no render argument.

        Args:
            color: The color.
            key: The key of the rendered color.

        Returns:
            The rendered color.
        """
        return text(color, key=key)

    @classmethod
    def color_with_kwargs(cls, color: Var[str], **props: Any) -> Component:
        """Render a color with ``**kwargs``, which take no render argument.

        Args:
            color: The color.
            **props: The props of the rendered color.

        Returns:
            The rendered color.
        """
        return text(color, **props)


@pytest.mark.parametrize(
    ("render_fn", "item_name", "takes_index"),
    [
        (_BoundRenderFns.color, "color", False),
        (_BoundRenderFns.color_with_index, "color", True),
        (_BoundRenderFns().instance_color_with_index, "color", True),
        (_BoundRenderFns.color_with_keyword_only, "color", False),
        (_BoundRenderFns.color_with_kwargs, "color", False),
        (text, "children", False),
    ],
    ids=[
        "classmethod",
        "classmethod-with-index",
        "method-with-index",
        "keyword-only",
        "kwargs",
        "component-create",
    ],
)
def test_foreach_render_fn_takes_only_positional_render_args(
    render_fn: Callable[..., Component], item_name: str, takes_index: bool
):
    """Test that only positional parameters take the item and the index.

    The cls/self of a bound method, keyword-only parameters and ``**kwargs`` don't
    count as render arguments, and a component's ``create`` gets the item as its only
    child.

    Args:
        render_fn: The render function.
        item_name: The name of the parameter that takes the item.
        takes_index: Whether the render function takes the index.
    """
    component = Foreach.create(ForEachState.colors_list, render_fn)
    # without an index parameter, the index is named after a hash of the render function
    rendered = re.sub(r"index_[0-9a-f]{32}", "index_<hash>", str(component))

    item = f"{item_name}{FIELD_MARKER}"
    if takes_index:
        index = f"index{FIELD_MARKER}"
        children = f"{item},{index}"
    else:
        index = "index_<hash>"
        children = item
    iterable = f"{ForEachState.get_full_name()}.colors_list{FIELD_MARKER}"
    assert rendered == (
        f"Array.prototype.map.call({iterable} ?? [],(({item},{index})=>"
        f'(jsx(RadixThemesText,{{as:"p",key:{index}}},{children}))))'
    )


def test_foreach_component_styles():
    """Test that the foreach component works with global component styles."""
    component = el.div(
        foreach(
            ForEachState.colors_list,
            display_color,
        )
    )
    component._add_style_recursive({box: {"color": "red"}})
    assert 'css:({ ["color"] : "red" })' in str(component)


def test_foreach_component_state():
    """Test that using a component state to render in the foreach raises an error."""
    with pytest.raises(TypeError):
        Foreach.create(
            ForEachState.colors_list,
            ComponentStateTest.create,
        )


def test_foreach_default_factory():
    """Test that the default factory is called."""
    _ = Foreach.create(
        ForEachState.default_factory_list,
        lambda tag: text(tag.name),
    )


def test_optional_list():
    """Test that the foreach component works with optional lists."""
    Foreach.create(
        ForEachState.optional_list,
        lambda color: text(color),
    )

    Foreach.create(
        ForEachState.optional_list_value,
        lambda color: text(color),
    )

    Foreach.create(
        ForEachState.optional_dict,
        lambda color: text(color[0], color[1]),
    )

    Foreach.create(
        ForEachState.optional_dict_value,
        lambda color: text(color[0], color[1]),
    )


_COLORS = f"{ForEachState.get_full_name()}.colors_list{FIELD_MARKER}"


def _loop_js(item: str, index: str, body: str) -> str:
    """Get the javascript of a loop over ``ForEachState.colors_list``.

    Args:
        item: The name of the item variable.
        index: The name of the index variable.
        body: The javascript the loop returns for each item.

    Returns:
        The javascript of the loop.
    """
    return f"Array.prototype.map.call({_COLORS} ?? [],(({item},{index})=>({body})))"


def _text_js(key: str, *children: str) -> str:
    """Get the javascript of a keyed text component.

    Args:
        key: The key of the component.
        *children: The javascript of the children.

    Returns:
        The javascript of the component.
    """
    return f'jsx(RadixThemesText,{{as:"p",key:{key}}},{",".join(children)})'


def _fragment_js(key: str, child: str) -> str:
    """Get the javascript of the fragment that wraps a nested loop.

    Args:
        key: The key of the fragment.
        child: The javascript of the nested loop.

    Returns:
        The javascript of the fragment.
    """
    return f"jsx(Fragment,{{key:{key}}},{child})"


def test_nested_foreach_same_param_names():
    """Test that an inner loop does not hide the variables of an outer loop.

    Both render functions call their parameters ``item`` and ``index``, and the
    inner one also reads the variables of the outer one.
    """

    def cells(row, row_index):
        return rx.foreach(
            ForEachState.colors_list,
            lambda item, index: text(row, row_index, item, index),
        )

    component = rx.foreach(
        ForEachState.colors_list, lambda item, index: cells(item, index)
    )

    item, index = f"item{FIELD_MARKER}", f"index{FIELD_MARKER}"
    inner_item, inner_index = f"inner_{item}", f"inner_{index}"
    assert str(component) == _loop_js(
        item,
        index,
        _fragment_js(
            index,
            _loop_js(
                inner_item,
                inner_index,
                _text_js(inner_index, item, index, inner_item, inner_index),
            ),
        ),
    )


def test_nested_foreach_same_param_names_three_levels():
    """Test that each of three loops with the same parameter names gets its own."""

    def cells(row, row_index, column, column_index):
        return rx.foreach(
            ForEachState.colors_list,
            lambda item, index: text(row, row_index, column, column_index, item, index),
        )

    def columns(row, row_index):
        return rx.foreach(
            ForEachState.colors_list,
            lambda item, index: cells(row, row_index, item, index),
        )

    component = rx.foreach(
        ForEachState.colors_list, lambda item, index: columns(item, index)
    )

    items = [f"{prefix}item{FIELD_MARKER}" for prefix in ("", "inner_", "inner_inner_")]
    indexes = [
        f"{prefix}index{FIELD_MARKER}" for prefix in ("", "inner_", "inner_inner_")
    ]
    innermost = _loop_js(
        items[2],
        indexes[2],
        _text_js(
            indexes[2],
            items[0],
            indexes[0],
            items[1],
            indexes[1],
            items[2],
            indexes[2],
        ),
    )
    middle = _loop_js(items[1], indexes[1], _fragment_js(indexes[1], innermost))
    assert str(component) == _loop_js(
        items[0], indexes[0], _fragment_js(indexes[0], middle)
    )


def test_nested_foreach_param_already_named_like_a_renamed_one():
    """Test that the item and the index of a renamed loop keep different names.

    The inner item is renamed to ``inner_item``, the name of the inner index.
    """

    def cells(row, row_index):
        return rx.foreach(
            ForEachState.colors_list,
            lambda item, inner_item: text(row, row_index, item, inner_item),
        )

    component = rx.foreach(
        ForEachState.colors_list, lambda item, index: cells(item, index)
    )

    item, index = f"item{FIELD_MARKER}", f"index{FIELD_MARKER}"
    inner_item, inner_index = f"inner_{item}", f"inner_inner_{item}"
    assert str(component) == _loop_js(
        item,
        index,
        _fragment_js(
            index,
            _loop_js(
                inner_item,
                inner_index,
                _text_js(inner_index, item, index, inner_item, inner_index),
            ),
        ),
    )


def test_foreach_param_names_kept_without_a_clash():
    """Test that sibling loops and nested loops with other names are not renamed."""

    def cells(row, row_index):
        return rx.foreach(
            ForEachState.colors_list,
            lambda color, position: text(row, row_index, color, position),
        )

    component = rx.fragment(
        rx.foreach(ForEachState.colors_list, lambda item, index: cells(item, index)),
        rx.foreach(ForEachState.colors_list, lambda item, index: text(item, index)),
    )

    item, index = f"item{FIELD_MARKER}", f"index{FIELD_MARKER}"
    color, position = f"color{FIELD_MARKER}", f"position{FIELD_MARKER}"
    nested = _loop_js(
        item,
        index,
        _fragment_js(
            index,
            _loop_js(
                color,
                position,
                _text_js(position, item, index, color, position),
            ),
        ),
    )
    sibling = _loop_js(item, index, _text_js(index, item, index))
    assert str(component) == f"jsx(Fragment,{{}},{nested},{sibling})"
