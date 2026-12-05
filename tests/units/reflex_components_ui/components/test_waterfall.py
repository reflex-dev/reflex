"""Tests for reflex_components_ui.components.waterfall."""

from collections.abc import Callable
from typing import Any

import pytest
from reflex_base.config import get_config
from reflex_base.utils.imports import ImportVar
from reflex_components_ui.plugin import UIPlugin
from reflex_components_ui.style import StyleError

import reflex as rx
from tests.units.reflex_components_ui.render import tree

WATERFALL = "@ui-sdk/react@0.1.0-beta.17/waterfall"

# The class names of each part, which no prop of theirs changes.
HEADER_ROW = "className:sx_5503d65cd7_c"
COLUMN_HEADER = "className:sx_60fb3b5732_c"
AXIS = "className:sx_2c73d0a24a_c"
ROW = "className:sx_1bd96e6a70_c"
ROW_HEADER = "className:sx_441b49d1a4_c"
INDICATOR = "className:sx_84420d325a_c"
BAR = "className:sx_7fbafb6730_c"

# The chevron an indicator shows when it is given nothing else.
CHEVRON = ("svg",)

TRACE = [
    {
        "value": "checkout",
        "label": "POST /checkout",
        "start": 0,
        "duration": 900,
        "children": [{"value": "auth", "label": "auth", "start": 10, "duration": 60}],
    },
]


class WaterfallState(rx.State):
    """What a waterfall is bound to."""

    spans: list[dict[str, Any]] = []
    selected: str = ""

    @rx.event
    def select(self, value: str | None):
        """Follow the selected span.

        Args:
            value: Its value, or None.
        """
        self.selected = value or ""

    @rx.event
    def expand(self, expanded: list[str]):
        """Follow the expanded spans.

        Args:
            expanded: Their values.
        """

    @rx.event
    def highlight(self, value: str, index: int):
        """Follow the row the keyboard is on.

        Args:
            value: Its span's value.
            index: Its place among the rows that show.
        """


def _row(value: str, label: str) -> tuple[str, list[str], list[Any]]:
    """The projected render of a row the waterfall of a list renders.

    Args:
        value: The expression of its span's value.
        label: The expression of its label.

    Returns:
        The projection.
    """
    return (
        "UISDKWaterfallRow",
        [ROW, f"value:{value}"],
        [
            (
                "UISDKWaterfallRowHeader",
                [ROW_HEADER],
                [("UISDKWaterfallIndicator", [INDICATOR], [CHEVRON]), label],
            ),
            ("UISDKWaterfallBar", [BAR], []),
        ],
    )


def test_waterfall(
    ui_plugin: UIPlugin, declared_styles: Callable[[Any], list[dict[str, Any]]]
):
    """The parts are those of UI SDK, with its props under its names."""
    component = rx.ui.waterfall.root(
        rx.ui.waterfall.header_row(
            rx.ui.waterfall.column_header("Name"),
            rx.ui.waterfall.column_header("Size"),
            rx.ui.waterfall.column_header(
                rx.ui.waterfall.axis(rx.ui.waterfall.tick(time=0), max_ticks=5),
                rx.ui.waterfall.mark("Loaded", time=620),
            ),
        ),
        rx.ui.waterfall.row(
            rx.ui.waterfall.row_header(rx.ui.waterfall.indicator(), "app.js"),
            rx.ui.waterfall.cell("212 kB"),
            rx.ui.waterfall.bar(),
            value="script",
        ),
        items=[{"value": "script", "label": "app.js", "start": 0, "duration": 410}],
        range=[0, 1000],
        default_value="script",
        default_expanded=[],
        locale="en",
        size="1",
        color_scheme="grass",
    )
    assert tree(component.render()) == (
        "UISDKWaterfall",
        [
            'className:sx_62019929cb_c + " " + reflexUIClasses_4d05c1f53a',
            "defaultExpanded:[]",
            'defaultValue:"script"',
            (
                'items:[({ ["value"] : "script", ["label"] : "app.js", ["start"] : 0, '
                '["duration"] : 410 })]'
            ),
            'locale:"en"',
            "range:[0, 1000]",
        ],
        [
            (
                "UISDKWaterfallHeaderRow",
                [HEADER_ROW],
                [
                    ("UISDKWaterfallColumnHeader", [COLUMN_HEADER], ['"Name"']),
                    ("UISDKWaterfallColumnHeader", [COLUMN_HEADER], ['"Size"']),
                    (
                        "UISDKWaterfallColumnHeader",
                        [COLUMN_HEADER],
                        [
                            (
                                "UISDKWaterfallAxis",
                                [AXIS, '"data-rx-waterfall-axis":true', "maxTicks:5"],
                                [
                                    (
                                        "UISDKWaterfallTick",
                                        ["className:sx_168df9500f_c", "time:0"],
                                        [],
                                    )
                                ],
                            ),
                            (
                                "UISDKWaterfallMark",
                                ["className:sx_87ad8b0cea_c", "time:620"],
                                ['"Loaded"'],
                            ),
                        ],
                    ),
                ],
            ),
            (
                "UISDKWaterfallRow",
                [ROW, 'value:"script"'],
                [
                    (
                        "UISDKWaterfallRowHeader",
                        [ROW_HEADER],
                        [
                            ("UISDKWaterfallIndicator", [INDICATOR], [CHEVRON]),
                            '"app.js"',
                        ],
                    ),
                    (
                        "UISDKWaterfallCell",
                        ["className:sx_7db199a71c_c"],
                        ['"212 kB"'],
                    ),
                    ("UISDKWaterfallBar", [BAR], []),
                ],
            ),
        ],
    )
    styles = declared_styles(component)
    root, row, bar = styles[0], styles[8], styles[-1]
    assert (
        root["--waterfall-row-height"],
        root["--waterfall-bar-inset"],
        row["gridTemplateColumns"],
        row["backgroundColor"],
        bar["insetInlineStart"],
        bar["width"],
        bar["--rx-waterfall-bar-fill"],
    ) == (
        "28px",
        "6px",
        "subgrid",
        {
            "default": "transparent",
            "@media (hover: hover)": {":hover": "var(--gray-a2)"},
            "[data-selected]": "var(--accent-a3)",
        },
        {"::before": "var(--waterfall-start)"},
        {"::before": "max(var(--waterfall-size), 2px)"},
        {"default": "var(--accent-9)", "[data-selected]": "var(--accent-10)"},
    )


def test_waterfall_of_a_list(ui_plugin: UIPlugin):
    """A list of spans renders a header with the axis, and a row for every span."""
    component = rx.ui.waterfall(TRACE, max_ticks=4, aria_label="Trace")
    assert tree(component.render()) == (
        "UISDKWaterfall",
        [
            '"aria-label":"Trace"',
            "className:sx_e796a19031_c",
            (
                'items:[({ ["value"] : "checkout", ["label"] : "POST /checkout", '
                '["start"] : 0, ["duration"] : 900, ["children"] : [({ ["value"] : '
                '"auth", ["label"] : "auth", ["start"] : 10, ["duration"] : 60 })] })]'
            ),
        ],
        [
            (
                "UISDKWaterfallHeaderRow",
                [HEADER_ROW],
                [
                    ("UISDKWaterfallColumnHeader", [COLUMN_HEADER], ['"Name"']),
                    (
                        "UISDKWaterfallColumnHeader",
                        ['"aria-label":"Timeline"', COLUMN_HEADER],
                        [
                            (
                                "UISDKWaterfallAxis",
                                [AXIS, '"data-rx-waterfall-axis":true', "maxTicks:4"],
                                [],
                            )
                        ],
                    ),
                ],
            ),
            _row('"checkout"', '"POST /checkout"'),
            _row('"auth"', '"auth"'),
        ],
    )


def test_waterfall_of_a_list_in_state(ui_plugin: UIPlugin):
    """A list in state renders a row for every span, its children flattened after it."""
    rendered = rx.ui.waterfall(WaterfallState.spans, header=None).render()
    spans = (
        "reflex___state____state__tests___units___reflex_components_ui___"
        "components___test_waterfall____waterfall_state.spans_rx_state_"
    )
    (loop,) = rendered["children"]
    (row,) = loop["children"]
    item = "item_rx_state_"
    assert (
        rendered["props"],
        str(loop["iterable"]),
        row["props"][0],
        row["props"][2],
        tree(row)[2],
    ) == (
        ["className:sx_e796a19031_c", f"items:{spans}"],
        (
            "((function rows(spans) { return (spans ?? []).flatMap((span) => "
            f"[span, ...rows(span.children)]); }})({spans}))"
        ),
        ROW,
        f'value:{item}?.["value"]',
        _row("", f'{item}?.["label"]')[2],
    )


def test_waterfall_events(ui_plugin: UIPlugin):
    """The selection, the expanded spans and the highlighted row reach their handlers."""
    component = rx.ui.waterfall(
        TRACE,
        header=None,
        on_value_change=WaterfallState.select,
        on_expanded_change=WaterfallState.expand,
        on_highlight=WaterfallState.highlight,
    )
    state = (
        "reflex___state____state.tests___units___reflex_components_ui___"
        "components___test_waterfall____waterfall_state"
    )
    assert component.render()["props"][2:] == [
        (
            # The details of a change follow its value.
            "onExpandedChange:((_ev_0, _ev_1) => (addEvents([(ReflexEvent("
            f'"{state}.expand", ({{ ["expanded"] : _ev_0 }}), ({{  }})))], '
            "[_ev_0, _ev_1], ({  }))))"
        ),
        (
            "onHighlight:((_value, _details) => (addEvents([(ReflexEvent("
            f'"{state}.highlight", ({{ ["value"] : _value, ["index"] : '
            '_details?.["index"] }), ({  })))], [_value, _details], ({  }))))'
        ),
        (
            "onValueChange:((_ev_0, _ev_1) => (addEvents([(ReflexEvent("
            f'"{state}.select", ({{ ["value"] : _ev_0 }}), ({{  }})))], '
            "[_ev_0, _ev_1], ({  }))))"
        ),
    ]


def test_waterfall_imports_ui_sdk(ui_plugin: UIPlugin):
    """A page with a waterfall imports the parts it renders from their own entry."""
    component = rx.ui.waterfall(TRACE)
    assert {
        module: names
        for module, names in component._get_all_imports().items()
        if "ui-sdk" in module
    } == {
        "@ui-sdk/core@0.1.0-beta.17": [ImportVar(tag=None, render=False)],
        WATERFALL: [
            ImportVar(tag="Waterfall", alias="UISDKWaterfall"),
            ImportVar(tag="WaterfallHeaderRow", alias="UISDKWaterfallHeaderRow"),
            ImportVar(tag="WaterfallColumnHeader", alias="UISDKWaterfallColumnHeader"),
            ImportVar(tag="WaterfallAxis", alias="UISDKWaterfallAxis"),
            ImportVar(tag="WaterfallRow", alias="UISDKWaterfallRow"),
            ImportVar(tag="WaterfallRowHeader", alias="UISDKWaterfallRowHeader"),
            ImportVar(tag="WaterfallIndicator", alias="UISDKWaterfallIndicator"),
            ImportVar(tag="WaterfallBar", alias="UISDKWaterfallBar"),
        ],
    }


def test_waterfall_refuses_a_size_it_does_not_have(ui_plugin: UIPlugin):
    """A value a prop does not take fails with the name of the component and the values."""
    with pytest.raises(StyleError) as error:
        rx.ui.waterfall.root(size="4")  # pyright: ignore[reportArgumentType]
    assert str(error.value) == (
        'rx.ui.waterfall.root: unknown size "4". The values are "1", "2", "3".'
    )


def test_waterfall_of_what_is_no_list_is_refused(ui_plugin: UIPlugin):
    """The one-call form takes a list of spans, and says how to build one otherwise."""
    with pytest.raises(TypeError) as error:
        rx.ui.waterfall("trace")  # pyright: ignore[reportArgumentType]
    assert str(error.value) == (
        "rx.ui.waterfall takes a list of spans, each a dict of value, label, start, "
        "duration and children. Build one part by part with rx.ui.waterfall.root."
    )


def test_waterfall_indicator_shows_on_a_branch_alone_under_every_look(
    monkeypatch: pytest.MonkeyPatch,
    declared_styles: Callable[[Any], list[dict[str, Any]]],
):
    """A span without children has no indicator to show, with no look as with Radix's."""
    monkeypatch.setattr(
        get_config(), "plugins", [UIPlugin(theme=rx.ui.Theme(look="none"))]
    )
    assert declared_styles(rx.ui.waterfall.indicator())[0] == {
        "visibility": {"default": "hidden", "[data-branch]": "visible"}
    }
