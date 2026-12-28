from __future__ import annotations

from typing import Any

import pytest
from reflex_base.components.component import evaluate_style_namespaces
from reflex_base.style import Style
from reflex_base.utils.exceptions import ReflexError
from reflex_base.vars import VarData
from reflex_base.vars.base import LiteralVar, Var

import reflex as rx
from reflex import style

style_var = rx.Var.create({"height": "42px"})

test_style = [
    ({"a": 1}, {"a": 1}),
    ({"&": style_var}, {"&": {"height": "42px"}}),
    (
        {"&": rx.cond(style_var, style_var, {})},
        {"&": rx.cond(style_var, style_var, {})},
    ),
    ({"a": LiteralVar.create("abc")}, {"a": "abc"}),
    ({"test_case": 1}, {"testCase": 1}),
    ({"test_case": {"a": 1}}, {"test_case": {"a": 1}}),
    ({":test_case": {"a": 1}}, {":test_case": {"a": 1}}),
    ({"::test_case": {"a": 1}}, {"::test_case": {"a": 1}}),
    (
        {"::-webkit-scrollbar": {"display": "none"}},
        {"::-webkit-scrollbar": {"display": "none"}},
    ),
    ({"margin_y": "2rem"}, {"marginTop": "2rem", "marginBottom": "2rem"}),
    ({"marginY": "2rem"}, {"marginTop": "2rem", "marginBottom": "2rem"}),
    (
        {"::-webkit-scrollbar": {"bgColor": "red"}},
        {"::-webkit-scrollbar": {"backgroundColor": "red"}},
    ),
    (
        {"paddingX": ["2rem", "3rem"]},
        {
            "paddingInlineStart": ["2rem", "3rem"],
            "paddingInlineEnd": ["2rem", "3rem"],
        },
    ),
]


@pytest.mark.parametrize(
    ("style_dict", "expected"),
    test_style,
)
def test_convert(style_dict, expected):
    """Test Format a style dictionary.

    Args:
        style_dict: The style to check.
        expected: The expected formatted style.
    """
    converted_dict, _var_data = style.convert(style_dict)
    assert LiteralVar.create(converted_dict).equals(LiteralVar.create(expected))


@pytest.mark.parametrize(
    ("style_dict", "expected"),
    test_style,
)
def test_create_style(style_dict, expected):
    """Test style dictionary.

    Args:
        style_dict: The style to check.
        expected: The expected formatted style.
    """
    assert LiteralVar.create(style.Style(style_dict)).equals(
        LiteralVar.create(expected).to(style.Style)
    )


def compare_dict_of_var(d1: dict[str, Any], d2: dict[str, Any]):
    """Compare two dictionaries of Var objects.

    Args:
        d1: The first dictionary.
        d2: The second dictionary.
    """
    assert len(d1) == len(d2)
    for key, value in d1.items():
        assert key in d2
        if isinstance(value, dict):
            compare_dict_of_var(value, d2[key])
        elif isinstance(value, Var):
            assert value.equals(d2[key])
        else:
            assert value == d2[key]


@pytest.mark.parametrize(
    ("kwargs", "style_dict", "expected_get_style"),
    [
        ({}, {}, {}),
        (
            {"color": "hotpink"},
            {},
            {"css": LiteralVar.create(Style({"color": "hotpink"}))},
        ),
        ({}, {"color": "red"}, {"css": LiteralVar.create(Style({"color": "red"}))}),
        (
            {"color": "hotpink"},
            {"color": "red"},
            {"css": LiteralVar.create(Style({"color": "hotpink"}))},
        ),
        (
            {"_hover": {"color": "hotpink"}},
            {},
            {"css": LiteralVar.create(Style({"&:hover": {"color": "hotpink"}}))},
        ),
        (
            {},
            {"_hover": {"color": "red"}},
            {"css": LiteralVar.create(Style({"&:hover": {"color": "red"}}))},
        ),
        (
            {},
            {":hover": {"color": "red"}},
            {"css": LiteralVar.create(Style({"&:hover": {"color": "red"}}))},
        ),
        (
            {},
            {"::-webkit-scrollbar": {"display": "none"}},
            {
                "css": LiteralVar.create(
                    Style({"&::-webkit-scrollbar": {"display": "none"}})
                )
            },
        ),
        (
            {},
            {"::-moz-progress-bar": {"background_color": "red"}},
            {
                "css": LiteralVar.create(
                    Style({"&::-moz-progress-bar": {"backgroundColor": "red"}})
                )
            },
        ),
        (
            {"color": ["#111", "#222", "#333", "#444", "#555"]},
            {},
            {
                "css": LiteralVar.create(
                    Style({
                        "@media screen and (min-width: 0)": {"color": "#111"},
                        "@media screen and (min-width: 30em)": {"color": "#222"},
                        "@media screen and (min-width: 48em)": {"color": "#333"},
                        "@media screen and (min-width: 62em)": {"color": "#444"},
                        "@media screen and (min-width: 80em)": {"color": "#555"},
                    })
                )
            },
        ),
        (
            {
                "color": ["#111", "#222", "#333", "#444", "#555"],
                "background_color": "#FFF",
            },
            {},
            {
                "css": LiteralVar.create(
                    Style({
                        "@media screen and (min-width: 0)": {"color": "#111"},
                        "@media screen and (min-width: 30em)": {"color": "#222"},
                        "@media screen and (min-width: 48em)": {"color": "#333"},
                        "@media screen and (min-width: 62em)": {"color": "#444"},
                        "@media screen and (min-width: 80em)": {"color": "#555"},
                        "backgroundColor": "#FFF",
                    })
                )
            },
        ),
        (
            {
                "color": ["#111", "#222", "#333", "#444", "#555"],
                "background_color": ["#FFF", "#EEE", "#DDD", "#CCC", "#BBB"],
            },
            {},
            {
                "css": LiteralVar.create(
                    Style({
                        "@media screen and (min-width: 0)": {
                            "color": "#111",
                            "backgroundColor": "#FFF",
                        },
                        "@media screen and (min-width: 30em)": {
                            "color": "#222",
                            "backgroundColor": "#EEE",
                        },
                        "@media screen and (min-width: 48em)": {
                            "color": "#333",
                            "backgroundColor": "#DDD",
                        },
                        "@media screen and (min-width: 62em)": {
                            "color": "#444",
                            "backgroundColor": "#CCC",
                        },
                        "@media screen and (min-width: 80em)": {
                            "color": "#555",
                            "backgroundColor": "#BBB",
                        },
                    })
                )
            },
        ),
        (
            {
                "_hover": [
                    {"color": "#111"},
                    {"color": "#222"},
                    {"color": "#333"},
                    {"color": "#444"},
                    {"color": "#555"},
                ]
            },
            {},
            {
                "css": LiteralVar.create(
                    Style({
                        "&:hover": {
                            "@media screen and (min-width: 0)": {"color": "#111"},
                            "@media screen and (min-width: 30em)": {"color": "#222"},
                            "@media screen and (min-width: 48em)": {"color": "#333"},
                            "@media screen and (min-width: 62em)": {"color": "#444"},
                            "@media screen and (min-width: 80em)": {"color": "#555"},
                        }
                    })
                )
            },
        ),
        (
            {"_hover": {"color": ["#111", "#222", "#333", "#444", "#555"]}},
            {},
            {
                "css": LiteralVar.create(
                    Style({
                        "&:hover": {
                            "@media screen and (min-width: 0)": {"color": "#111"},
                            "@media screen and (min-width: 30em)": {"color": "#222"},
                            "@media screen and (min-width: 48em)": {"color": "#333"},
                            "@media screen and (min-width: 62em)": {"color": "#444"},
                            "@media screen and (min-width: 80em)": {"color": "#555"},
                        }
                    })
                )
            },
        ),
        (
            {
                "_hover": {
                    "color": ["#111", "#222", "#333", "#444", "#555"],
                    "background_color": ["#FFF", "#EEE", "#DDD", "#CCC", "#BBB"],
                }
            },
            {},
            {
                "css": LiteralVar.create(
                    Style({
                        "&:hover": {
                            "@media screen and (min-width: 0)": {
                                "color": "#111",
                                "backgroundColor": "#FFF",
                            },
                            "@media screen and (min-width: 30em)": {
                                "color": "#222",
                                "backgroundColor": "#EEE",
                            },
                            "@media screen and (min-width: 48em)": {
                                "color": "#333",
                                "backgroundColor": "#DDD",
                            },
                            "@media screen and (min-width: 62em)": {
                                "color": "#444",
                                "backgroundColor": "#CCC",
                            },
                            "@media screen and (min-width: 80em)": {
                                "color": "#555",
                                "backgroundColor": "#BBB",
                            },
                        }
                    })
                )
            },
        ),
        (
            {
                "_hover": {
                    "color": ["#111", "#222", "#333", "#444", "#555"],
                    "background_color": "#FFF",
                }
            },
            {},
            {
                "css": LiteralVar.create(
                    Style({
                        "&:hover": {
                            "@media screen and (min-width: 0)": {"color": "#111"},
                            "@media screen and (min-width: 30em)": {"color": "#222"},
                            "@media screen and (min-width: 48em)": {"color": "#333"},
                            "@media screen and (min-width: 62em)": {"color": "#444"},
                            "@media screen and (min-width: 80em)": {"color": "#555"},
                            "backgroundColor": "#FFF",
                        }
                    })
                )
            },
        ),
    ],
)
def test_style_via_component(
    kwargs: dict[str, Any],
    style_dict: dict[str, Any],
    expected_get_style: dict[str, Any],
):
    """Pass kwargs and style_dict to a component and assert the final, combined style dict.

    Args:
        kwargs: The kwargs to pass to the component.
        style_dict: The style_dict to pass to the component.
        expected_get_style: The expected style dict.
    """
    comp = rx.el.div(style=style_dict, **kwargs)
    compare_dict_of_var(comp._get_style(), expected_get_style)


class StyleState(rx.State):
    """Style vars in a substate."""

    color: str = "hotpink"
    color2: str = "red"


@pytest.mark.parametrize(
    ("kwargs", "expected_get_style"),
    [
        (
            {"color": StyleState.color},
            {"css": LiteralVar.create(Style({"color": StyleState.color}))},
        ),
        (
            {"color": f"dark{StyleState.color}"},
            {
                "css": Var(
                    _js_expr=f'({{ ["color"] : ("dark"+{StyleState.color}) }})'
                ).to(Style)
            },
        ),
        (
            {"color": StyleState.color, "_hover": {"color": StyleState.color2}},
            {
                "css": LiteralVar.create(
                    Style({
                        "color": StyleState.color,
                        "&:hover": {"color": StyleState.color2},
                    })
                )
            },
        ),
        (
            {"color": [StyleState.color, "gray", StyleState.color2, "yellow", "blue"]},
            {
                "css": LiteralVar.create(
                    Style({
                        "@media screen and (min-width: 0)": {"color": StyleState.color},
                        "@media screen and (min-width: 30em)": {"color": "gray"},
                        "@media screen and (min-width: 48em)": {
                            "color": StyleState.color2
                        },
                        "@media screen and (min-width: 62em)": {"color": "yellow"},
                        "@media screen and (min-width: 80em)": {"color": "blue"},
                    })
                )
            },
        ),
        (
            {
                "_hover": [
                    {"color": StyleState.color},
                    {"color": StyleState.color2},
                    {"color": "#333"},
                    {"color": "#444"},
                    {"color": "#555"},
                ]
            },
            {
                "css": LiteralVar.create(
                    Style({
                        "&:hover": {
                            "@media screen and (min-width: 0)": {
                                "color": StyleState.color
                            },
                            "@media screen and (min-width: 30em)": {
                                "color": StyleState.color2
                            },
                            "@media screen and (min-width: 48em)": {"color": "#333"},
                            "@media screen and (min-width: 62em)": {"color": "#444"},
                            "@media screen and (min-width: 80em)": {"color": "#555"},
                        }
                    })
                )
            },
        ),
        (
            {
                "_hover": {
                    "color": [
                        StyleState.color,
                        StyleState.color2,
                        "#333",
                        "#444",
                        "#555",
                    ]
                }
            },
            {
                "css": LiteralVar.create(
                    Style({
                        "&:hover": {
                            "@media screen and (min-width: 0)": {
                                "color": StyleState.color
                            },
                            "@media screen and (min-width: 30em)": {
                                "color": StyleState.color2
                            },
                            "@media screen and (min-width: 48em)": {"color": "#333"},
                            "@media screen and (min-width: 62em)": {"color": "#444"},
                            "@media screen and (min-width: 80em)": {"color": "#555"},
                        }
                    })
                )
            },
        ),
    ],
)
def test_style_via_component_with_state(
    kwargs: dict[str, Any],
    expected_get_style: dict[str, Any],
):
    """Pass kwargs to a component with state vars and assert the final, combined style dict.

    Args:
        kwargs: The kwargs to pass to the component.
        expected_get_style: The expected style dict.
    """
    comp = rx.el.div(**kwargs)

    assert (
        VarData.merge(comp.style._var_data)
        == expected_get_style["css"]._get_all_var_data()
    )
    # Assert that style values are equal.
    compare_dict_of_var(comp._get_style(), expected_get_style)


def test_evaluate_style_namespaces():
    """Test that namespaces get converted to component create functions."""
    style_dict = {rx.text: {"color": "blue"}}
    assert rx.text.__call__ not in style_dict
    style_dict = evaluate_style_namespaces({**style_dict})
    assert rx.text.__call__ in style_dict


def test_style_update_with_var_data():
    """Test that .update with a Style containing VarData works."""
    red_var = LiteralVar.create("red")._replace(
        merge_var_data=VarData(hooks={"const red = true": None}),
    )
    blue_var = LiteralVar.create("blue")._replace(
        merge_var_data=VarData(hooks={"const blue = true": None}),
    )

    s1 = Style({
        "color": red_var,
    })
    s2 = Style()
    s2.update(s1, background_color=f"{blue_var}ish")
    assert str(LiteralVar.create(s2)) == str(
        LiteralVar.create({"color": "red", "backgroundColor": "blueish"})
    )
    assert s2._var_data is not None
    assert "const red = true" in s2._var_data.hooks
    assert "const blue = true" in s2._var_data.hooks

    s3 = s1 | s2
    assert s3._var_data is not None
    assert "_varData" not in s3


def test_style_create_with_kwargs_keeps_source_dict():
    """Creating a Style from a dict and kwargs leaves the dict unchanged."""
    shared = {"padding": "1em", "background": "white"}

    danger = Style(shared, background="red")

    assert shared == {"padding": "1em", "background": "white"}
    assert str(LiteralVar.create(danger)) == str(
        LiteralVar.create({"padding": "1em", "background": "red"})
    )


def test_style_create_with_kwargs_keeps_source_style():
    """Creating a Style from another Style and kwargs leaves the source unchanged."""
    shared = Style({"padding": "1em"})

    danger = Style(shared, background="red")

    assert str(LiteralVar.create(shared)) == str(LiteralVar.create({"padding": "1em"}))
    assert str(LiteralVar.create(danger)) == str(
        LiteralVar.create({"padding": "1em", "background": "red"})
    )


def test_style_create_from_breakpoints_with_kwargs():
    """Named breakpoints are still replaced by their values when adding kwargs."""
    shared = rx.breakpoints(sm="1px")

    responsive = Style(shared, lg="2px")

    assert shared == {"sm": "1px"}
    assert str(LiteralVar.create(responsive)) == str(
        LiteralVar.create({"48em": "1px", "80em": "2px"})
    )


def test_style_update_with_kwargs_keeps_source_style():
    """Updating from another Style and kwargs leaves its values and VarData unchanged."""
    blue_var = LiteralVar.create("blue")._replace(
        merge_var_data=VarData(hooks={"const blue = true": None}),
    )
    shared = Style({"padding": "1em"})
    target = Style({"color": "red"})

    target.update(shared, background_color=blue_var)

    assert str(LiteralVar.create(shared)) == str(LiteralVar.create({"padding": "1em"}))
    assert shared._var_data is None
    assert str(LiteralVar.create(target)) == str(
        LiteralVar.create({
            "color": "red",
            "padding": "1em",
            "backgroundColor": "blue",
        })
    )
    assert target._var_data is not None
    assert target._var_data.hooks == ("const blue = true",)


def test_component_as_css_value_raises_error():
    """Test that passing a component as a CSS prop value raises ReflexError."""
    with pytest.raises(ReflexError, match="cannot be used as style values"):
        rx.el.button(
            "Import",
            class_name="px-3 py-2 text-sm font-medium text-gray-600",
            left_icon=rx.icon(tag="cloud_upload", class_name="w-4 h-4"),
        )

    # Test other CSS props that might receive components
    with pytest.raises(ReflexError, match="cannot be used as style values"):
        rx.el.div(
            right_icon=rx.icon(tag="settings"),
        )

    # Test components passed to style dict
    with pytest.raises(ReflexError, match="cannot be used as style values"):
        rx.el.div(
            style={"background": rx.icon(tag="star")},
        )

    # Test nested style with component
    with pytest.raises(ReflexError, match="cannot be used as style values"):
        rx.el.div(
            style={"_hover": {"content": rx.text("hover")}},
        )
