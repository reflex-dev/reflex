import pytest
from reflex_base.vars.base import LiteralVar, Var
from reflex_components_recharts.charts import (
    AreaChart,
    BarChart,
    ComposedChart,
    FunnelChart,
    LineChart,
    PieChart,
    RadarChart,
    RadialBarChart,
    ScatterChart,
)
from reflex_components_recharts.general import Layer, Rectangle

import reflex as rx

CHART_CLASSES = [
    AreaChart,
    BarChart,
    LineChart,
    ComposedChart,
    PieChart,
    RadarChart,
    RadialBarChart,
    ScatterChart,
    FunnelChart,
]


@pytest.mark.parametrize("chart_cls", CHART_CLASSES)
def test_charts_allow_layer_and_rectangle_children(chart_cls):
    assert "Layer" in chart_cls._valid_children
    assert "Rectangle" in chart_cls._valid_children
    chart_cls.create(Layer.create(Rectangle.create()))


@pytest.mark.parametrize(
    ("bar_size", "max_bar_size", "expected_props"),
    [
        (100, 40, ["barSize:40", 'height:"100%"', "maxBarSize:40", 'width:"100%"']),
        (60, 40, ["barSize:40", 'height:"100%"', "maxBarSize:40", 'width:"100%"']),
        (20, 40, ["barSize:20", 'height:"100%"', "maxBarSize:40", 'width:"100%"']),
        (0, 40, ["barSize:0", 'height:"100%"', "maxBarSize:40", 'width:"100%"']),
        (None, 40, ['height:"100%"', "maxBarSize:40", 'width:"100%"']),
        (20, None, ["barSize:20", 'height:"100%"', 'width:"100%"']),
        (
            LiteralVar.create(100),
            LiteralVar.create(40),
            ["barSize:40", 'height:"100%"', "maxBarSize:40", 'width:"100%"'],
        ),
    ],
)
def test_bar_chart_clamps_static_bar_size_to_max_bar_size(
    bar_size, max_bar_size, expected_props
):
    """Ensure bar_size is clamped to max_bar_size for static values."""
    props = {}
    if bar_size is not None:
        props["bar_size"] = bar_size
    if max_bar_size is not None:
        props["max_bar_size"] = max_bar_size

    chart = BarChart.create(**props)
    assert chart.children[0].render()["props"] == expected_props


def test_bar_chart_clamps_dynamic_bar_size_to_max_bar_size():
    """Ensure bar_size is clamped to max_bar_size when either prop is a Var."""

    class BarSizeState(rx.State):
        bar_size: int = 100
        max_bar_size: int = 40

    bar_size_ref = str(BarSizeState.bar_size)
    max_bar_size_ref = str(BarSizeState.max_bar_size)

    chart_dynamic_bar = BarChart.create(bar_size=BarSizeState.bar_size, max_bar_size=40)
    assert chart_dynamic_bar.children[0].render()["props"] == [
        f"barSize:(({bar_size_ref} > 40) ? 40 : {bar_size_ref})",
        'height:"100%"',
        "maxBarSize:40",
        'width:"100%"',
    ]

    chart_dynamic_max = BarChart.create(
        bar_size=100, max_bar_size=BarSizeState.max_bar_size
    )
    assert chart_dynamic_max.children[0].render()["props"] == [
        f"barSize:((100 > {max_bar_size_ref}) ? {max_bar_size_ref} : 100)",
        'height:"100%"',
        f"maxBarSize:{max_bar_size_ref}",
        'width:"100%"',
    ]

    chart_both_dynamic = BarChart.create(
        bar_size=BarSizeState.bar_size, max_bar_size=BarSizeState.max_bar_size
    )
    assert chart_both_dynamic.children[0].render()["props"] == [
        f"barSize:(({bar_size_ref} > {max_bar_size_ref}) ? {max_bar_size_ref} : {bar_size_ref})",
        'height:"100%"',
        f"maxBarSize:{max_bar_size_ref}",
        'width:"100%"',
    ]


def test_bar_chart_clamps_plain_numeric_var_to_max_bar_size():
    """Ensure plain Var[int] / Var[float] instances are normalized and clamped."""
    plain_bar_size = Var("dynamicBarSize", _var_type=int)
    plain_max_bar_size = Var("dynamicMaxBarSize", _var_type=int)

    chart = BarChart.create(bar_size=plain_bar_size, max_bar_size=plain_max_bar_size)
    assert chart.children[0].render()["props"] == [
        "barSize:((dynamicBarSize > dynamicMaxBarSize) ? dynamicMaxBarSize : dynamicBarSize)",
        'height:"100%"',
        "maxBarSize:dynamicMaxBarSize",
        'width:"100%"',
    ]

    untyped_bar_size = Var("unknownBarSize")
    chart_untyped = BarChart.create(bar_size=untyped_bar_size, max_bar_size=40)
    assert chart_untyped.children[0].render()["props"] == [
        "barSize:unknownBarSize",
        'height:"100%"',
        "maxBarSize:40",
        'width:"100%"',
    ]
