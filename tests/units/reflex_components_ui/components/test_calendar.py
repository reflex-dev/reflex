"""Tests for reflex_components_ui.components.calendar."""

import datetime
from collections.abc import Callable
from typing import Any

import pytest
from reflex_base.utils.imports import ImportVar
from reflex_components_ui.components.calendar import CalendarWeeks
from reflex_components_ui.event import ChangeDetails
from reflex_components_ui.plugin import UIPlugin
from reflex_components_ui.style import StyleError

import reflex as rx

CALENDAR = "@ui-sdk/react@0.1.0-beta.17/calendar"

STEP_CLASS = "className:sx_d6b12f918d_c"
ICON_PROPS = [
    '"aria-hidden":true',
    "className:sx_8105933d97_c",
    'fill:"currentcolor"',
    'viewBox:"0 0 15 15"',
    'xmlns:"http://www.w3.org/2000/svg"',
]
LEFT = (
    "M8.84182 3.13514C9.04327 3.32401 9.05348 3.64042 8.86462 3.84188L5.43521 "
    "7.49991L8.86462 11.1579C9.05348 11.3594 9.04327 11.6758 8.84182 11.8647C"
    "8.64036 12.0535 8.32394 12.0433 8.13508 11.8419L4.38508 7.84188C4.20477 "
    "7.64955 4.20477 7.35027 4.38508 7.15794L8.13508 3.15794C8.32394 2.95648 "
    "8.64036 2.94628 8.84182 3.13514Z"
)
RIGHT = (
    "M6.1584 3.13508C6.35985 2.94621 6.67627 2.95642 6.86514 3.15788L10.6151 "
    "7.15788C10.7954 7.3502 10.7954 7.64949 10.6151 7.84182L6.86514 11.8418C"
    "6.67627 12.0433 6.35985 12.0535 6.1584 11.8646C5.95694 11.6757 5.94673 "
    "11.3593 6.1356 11.1579L9.565 7.49985L6.1356 3.84182C5.94673 3.64036 "
    "5.95694 3.32394 6.1584 3.13508Z"
)
WEEKDAYS = (
    "((rx_tpl_index) => ((jsx(UISDKCalendarWeekday, "
    "({className:sx_93799c6de3_c,index:rx_tpl_index})))))"
)
WEEKS = "((rx_tpl_cell) => ((jsx(UISDKCalendarDay, ({className:sx_73550efafc_c,value:rx_tpl_cell.date})))))"


def step(name: str, path: str) -> dict[str, Any]:
    """The render of Previous or Next: a button of UI SDK around a chevron.

    Args:
        name: The part of UI SDK.
        path: The outline of the chevron.

    Returns:
        The render.
    """
    return {
        "name": f"UISDK{name}",
        "props": [STEP_CLASS],
        "children": [
            {
                "name": '"svg"',
                "props": ICON_PROPS,
                "children": [
                    {
                        "name": '"path"',
                        "props": [
                            'clipRule:"evenodd"',
                            f'd:"{path}"',
                            'fillRule:"evenodd"',
                        ],
                        "children": [],
                    }
                ],
            }
        ],
    }


HEADER = {
    "name": '"div"',
    "props": ["className:sx_340b4e015c_c"],
    "children": [
        step("CalendarPrevious", LEFT),
        {
            "name": "UISDKCalendarHeading",
            "props": ["className:sx_1521fe52bc_c"],
            "children": [],
        },
        step("CalendarNext", RIGHT),
    ],
}


def grid(*props: str) -> dict[str, Any]:
    """The render of a grid given no children: its weekdays and its weeks.

    Args:
        *props: Its props besides its class names, in order.

    Returns:
        The render.
    """
    return {
        "name": "UISDKCalendarGrid",
        "props": ["className:sx_9b1f59c812_c", *props],
        "children": [
            {
                "name": "UISDKCalendarWeekdays",
                "props": [],
                "children": [{"contents": WEEKDAYS}],
            },
            {
                "name": "UISDKCalendarWeeks",
                "props": [],
                "children": [{"contents": WEEKS}],
            },
        ],
    }


class CalendarState(rx.State):
    """What a calendar is bound to."""

    day: datetime.date | None = datetime.date(2026, 10, 16)
    months: int = 2
    month: str = "2026-10"
    stay: list[datetime.datetime] = []
    either: datetime.date | datetime.datetime = datetime.date(2026, 10, 16)
    maybe: datetime.datetime | None = None

    @rx.event
    def set_day(self, day: datetime.date | None, details: ChangeDetails):
        """Follow the calendar.

        Args:
            day: The selected date.
            details: Why it changed, and from what.
        """
        self.day = day

    @rx.event
    def show(self, month: str):
        """Hear the month shown.

        Args:
            month: The first month shown.
        """


def test_calendar_renders_the_parts_of_ui_sdk(ui_plugin: UIPlugin):
    """A calendar given no parts renders a heading between its buttons, over a grid.

    A date is an ISO string; a day takes the date of the cell its weeks render
    it for, and a weekday its column.
    """
    component = rx.ui.calendar(
        default_value=datetime.date(2026, 10, 16),
        locale="de-DE",
        week_starts_on=1,
        read_only=True,
        id="cal",
    )
    assert component.render() == {
        "name": "UISDKCalendar",
        "props": [
            "className:sx_acdfdbaa84_c",
            'defaultValue:"2026-10-16"',
            'id:"cal"',
            'locale:"de-DE"',
            "readOnly:true",
            "ref:ref_cal",
            "weekStartsOn:1",
        ],
        "children": [HEADER, grid()],
    }


def test_calendar_shows_a_grid_for_each_month(ui_plugin: UIPlugin):
    """Several months are grids side by side, each with its offset; a number bound to state maps them."""
    component = rx.ui.calendar(months=2, mode="range")
    assert component.render()["children"][1] == {
        "name": '"div"',
        "props": ["className:sx_bdacc5999c_c"],
        "children": [grid("offset:0"), grid("offset:1")],
    }
    bound = rx.ui.calendar(months=CalendarState.months).render()["children"][1]
    grids = bound["children"][0]
    assert (
        bound["props"],
        str(grids["iterable"]),
        grids["children"][0]["props"][2],
    ) == (
        ["className:sx_bdacc5999c_c"],
        (
            "Array.from({ length: Math.ceil((reflex___state____state__tests___"
            "units___reflex_components_ui___components___test_calendar____"
            "calendar_state.months_rx_state_ - 0) / (1 || 1)) }, (_, i) => 0 + "
            "i * (1 || 1))"
        ),
        "offset:offset_rx_state_",
    )


def test_weeks_render_a_template_or_a_function(ui_plugin: UIPlugin):
    """The weeks render the day they are given, or the one a function makes, for each cell.

    The function is called with the cell as a Var. A day given a date keeps it.
    """
    template = rx.ui.calendar.weeks(rx.ui.calendar.day(id="d"))
    function = rx.ui.calendar.weeks(
        lambda cell: rx.ui.calendar.day(
            rx.ui.text(cell.date), value=cell.date, data_testid="day"
        )
    )
    day = rx.ui.calendar.day(lambda state: rx.el.span(state.label))
    assert (
        template.render()["children"],
        function.render()["children"],
        day.render(),
    ) == (
        [
            {
                "contents": (
                    "((rx_tpl_cell) => ((jsx(UISDKCalendarDay, ({className:sx_73550efafc_c,"
                    'id:"d",ref:ref_d,value:rx_tpl_cell.date})))))'
                )
            }
        ],
        [
            {
                "contents": (
                    "((rx_tpl_cell) => ((jsx(UISDKCalendarDay, ({className:sx_73550efafc_c,"
                    '"data-testid":"day",value:rx_tpl_cell?.["date"]}), (jsx("p", '
                    '({className:sx_af8fa2456e_c}), rx_tpl_cell?.["date"]))))))'
                )
            }
        ],
        {
            "name": "UISDKCalendarDay",
            "props": ["className:sx_73550efafc_c", "value:rx_tpl_cell.date"],
            "children": [
                {
                    "contents": (
                        '((rx_tpl_state) => ((jsx("span", ({}), rx_tpl_state?.["label"]))))'
                    )
                }
            ],
        },
    )


def test_weeks_refuse_more_than_one_template():
    """Weeks render one element for each cell: two are an error that says so."""
    with pytest.raises(StyleError) as error:
        rx.ui.calendar.weeks(rx.ui.calendar.day(), rx.ui.calendar.day())
    assert str(error.value) == (
        "rx.ui.calendar.weeks: it renders one element for each item, so it takes "
        "that element, or a function that makes it."
    )


def test_calendar_bound_to_state(ui_plugin: UIPlugin):
    """A date of state is the value; a change hands the handler the value and its details.

    Bound to state, the calendar renders through its scope, which shows the
    value it last reported until state sends one back. A handler may take
    the month alone.
    """
    component = rx.ui.calendar.root(
        value=CalendarState.day,
        on_value_change=CalendarState.set_day,
        on_month_change=CalendarState.show,
    )
    state = (
        "reflex___state____state.tests___units___reflex_components_ui___"
        "components___test_calendar____calendar_state"
    )
    rendered = component.render()
    assert (rendered["name"], rendered["props"]) == (
        "ReflexUIScoped",
        [
            "className:sx_acdfdbaa84_c",
            (
                "onMonthChange:((_ev_0, _ev_1) => (addEvents([(ReflexEvent("
                f'"{state}.show", ({{ ["month"] : _ev_0 }}), ({{  }})))], '
                "[_ev_0, _ev_1], ({  }))))"
            ),
            (
                "onValueChange:((_ev_0, _ev_1) => (addEvents([(ReflexEvent("
                f'"{state}.set_day", ({{ ["day"] : _ev_0, ["details"] : '
                "({ reason: _ev_1?.reason, source: _ev_1?.source }) }), "
                "({  })))], [_ev_0, _ev_1], ({  }))))"
            ),
            "rxAs:UISDKCalendar",
            'rxChange:"onValueChange"',
            'rxValue:"value"',
            (
                "value:reflex___state____state__tests___units___reflex_components_ui"
                "___components___test_calendar____calendar_state.day_rx_state_"
            ),
        ],
    )


def test_calendar_keeps_its_value_and_month_each_on_its_own(ui_plugin: UIPlugin):
    """A value and a month bound to state with handlers are each kept until state answers.

    A month bound to state without a handler of its change is the state's
    alone.
    """
    both = rx.ui.calendar.root(
        value=CalendarState.day,
        on_value_change=CalendarState.set_day,
        month=CalendarState.month,
        on_month_change=CalendarState.show,
    )
    unheard = rx.ui.calendar.root(
        value=CalendarState.day,
        on_value_change=CalendarState.set_day,
        month=CalendarState.month,
    )
    assert (
        [prop for prop in both.render()["props"] if prop.startswith("rx")],
        [prop for prop in unheard.render()["props"] if prop.startswith("rx")],
    ) == (
        [
            "rxAs:UISDKCalendar",
            'rxBound:[["value", "onValueChange"], ["month", "onMonthChange"]]',
        ],
        ["rxAs:UISDKCalendar", 'rxChange:"onValueChange"', 'rxValue:"value"'],
    )


def test_calendar_imports_its_entry_alone(ui_plugin: UIPlugin):
    """A page with a calendar imports the parts it renders from the calendar's entry, pinned."""
    imports = rx.ui.calendar()._get_all_imports()
    assert {
        module: names for module, names in imports.items() if "ui-sdk" in module
    } == {
        "@ui-sdk/core@0.1.0-beta.17": [ImportVar(tag=None, render=False)],
        CALENDAR: [
            ImportVar(tag="Calendar", alias="UISDKCalendar"),
            ImportVar(tag="CalendarPrevious", alias="UISDKCalendarPrevious"),
            ImportVar(tag="CalendarHeading", alias="UISDKCalendarHeading"),
            ImportVar(tag="CalendarNext", alias="UISDKCalendarNext"),
            ImportVar(tag="CalendarGrid", alias="UISDKCalendarGrid"),
            ImportVar(tag="CalendarWeekdays", alias="UISDKCalendarWeekdays"),
            ImportVar(tag="CalendarWeekday", alias="UISDKCalendarWeekday"),
            ImportVar(tag="CalendarWeeks", alias="UISDKCalendarWeeks"),
            ImportVar(tag="CalendarDay", alias="UISDKCalendarDay"),
        ],
    }


def test_day_draws_its_states(
    ui_plugin: UIPlugin, declared_styles: Callable[[Any], list[dict[str, Any]]]
):
    """A day is a square of the root's cell, filled by the selection the root hands it.

    UI SDK's state attributes select each look: selected, inside a range,
    today, outside the month, unavailable and disabled.
    """
    weeks = rx.ui.calendar.weeks()
    assert isinstance(weeks, CalendarWeeks)
    # The stub of the base class leaves its private members out.
    template = weeks._template  # pyright: ignore[reportAttributeAccessIssue]
    style = declared_styles(template)[0]
    assert {
        key: style[key]
        for key in ("width", "height", "color", "backgroundColor", "textDecorationLine")
    } == {
        "width": "var(--rx-calendar-cell-size)",
        "height": "var(--rx-calendar-cell-size)",
        "color": {
            "default": "var(--gray-12)",
            ":is([data-outside]:not([data-selected]))": "var(--gray-a10)",
            ":is([data-today]:not([data-selected]))": "var(--accent-a11)",
            "[data-disabled]": "var(--gray-a8)",
            ":is([data-range-middle], :is([data-preview]:not([data-selected])))": (
                "var(--rx-calendar-range-color)"
            ),
            ":is([data-selected]:not([data-range-middle]))": (
                "var(--rx-calendar-selected-color)"
            ),
        },
        "backgroundColor": {
            "default": "transparent",
            "@media (hover: hover)": {
                (
                    ":hover:not([data-disabled], [data-selected], "
                    ":is([data-preview]:not([data-selected])))"
                ): "var(--accent-a3)",
                (
                    ":hover:is([data-selected]:not([data-range-middle]))"
                    ":not([data-disabled])"
                ): "var(--rx-calendar-selected-hover-background)",
            },
            ":is([data-range-middle], :is([data-preview]:not([data-selected])))": (
                "var(--rx-calendar-range-background)"
            ),
            ":is([data-selected]:not([data-range-middle]))": (
                "var(--rx-calendar-selected-background)"
            ),
        },
        "textDecorationLine": {"default": "none", "[data-unavailable]": "line-through"},
    }


def test_calendar_writes_dates_of_python_and_state_as_dates(ui_plugin: UIPlugin):
    """A date and time is a date to a calendar: its own date, as ISO, alone or in a list."""
    component = rx.ui.calendar.root(
        value=CalendarState.stay,
        mode="range",
        default_month="2026-10",
        min=datetime.datetime(2026, 10, 16, 9, 0),
        today=datetime.datetime(2026, 10, 20, 23, 0, tzinfo=datetime.UTC),
        default_value=[
            datetime.datetime(2026, 10, 12, 8, 0),
            datetime.date(2026, 10, 15),
        ],
    )
    assert [
        prop
        for prop in component.render()["props"]
        if prop.startswith(("min", "today", "value", "defaultValue"))
    ] == [
        'defaultValue:["2026-10-12", "2026-10-15"]',
        'min:"2026-10-16"',
        'today:"2026-10-20"',
        (
            "value:reflex___state____state__tests___units___reflex_components_ui"
            "___components___test_calendar____calendar_state.stay_rx_state_?.map"
            "((date) => date?.slice(0, 10))"
        ),
    ]


def test_weeks_call_a_function_with_the_whole_cell(ui_plugin: UIPlugin):
    """A cell has its date, whether it is outside the month, and whether it is hidden."""
    weeks = rx.ui.calendar.weeks(
        lambda cell: rx.ui.calendar.day(
            data_outside=cell.outside, data_hidden=cell.hidden, value=cell.date
        )
    )
    assert weeks.render()["children"] == [
        {
            "contents": (
                "((rx_tpl_cell) => ((jsx(UISDKCalendarDay, ({className:sx_73550efafc_c,"
                '"data-hidden":rx_tpl_cell?.["hidden"],"data-outside":rx_tpl_cell?.["outside"],'
                'value:rx_tpl_cell?.["date"]})))))'
            )
        }
    ]


def test_a_date_of_state_is_cut_by_its_shape(ui_plugin: UIPlugin):
    """A field that may hold a date and time is cut as one value; a list of them, each."""
    state = (
        "reflex___state____state__tests___units___reflex_components_ui___"
        "components___test_calendar____calendar_state"
    )
    assert [
        rx.ui.calendar.root(value=value).render()["props"][-1]
        for value in (CalendarState.either, CalendarState.maybe, CalendarState.stay)
    ] == [
        f"value:({state}.either_rx_state_)?.slice(0, 10)",
        f"value:({state}.maybe_rx_state_)?.slice(0, 10)",
        f"value:{state}.stay_rx_state_?.map((date) => date?.slice(0, 10))",
    ]


def test_weeks_refuse_a_hook_that_reads_the_cell(ui_plugin: UIPlugin):
    """A hook of a day the weeks render runs once for the calendar, where no cell is.

    So a day that runs one reading its cell, such as ``on_mount`` with its
    date, is an error that says what to do instead. A day that reads its
    cell in props alone is no error.
    """
    with pytest.raises(StyleError) as error:
        rx.ui.calendar.weeks(
            lambda cell: rx.ui.calendar.day(
                value=cell.date, on_mount=CalendarState.show(cell.date)
            )
        )
    rx.ui.calendar.weeks(
        lambda cell: rx.ui.calendar.day(value=cell.date, data_outside=cell.outside)
    )
    assert str(error.value) == (
        "rx.ui.calendar.weeks: the element it renders for each cell runs a hook "
        "that reads the cell, such as an on_mount handler given it. UI SDK renders "
        "the element inside a function, where a hook cannot run: handle an event "
        "of the component instead, such as on_value_change."
    )


class _Counter(rx.Component):
    """An element whose own hook names a thing ``state``."""

    tag = "span"

    def add_hooks(self) -> list[str]:
        """Count, in a variable of its own named as a template's argument.

        Returns:
            The hook.
        """
        return ["const [state, setState] = useState(0);"]


def test_a_template_may_hold_a_hook_that_names_a_thing_as_its_argument(
    ui_plugin: UIPlugin,
):
    """A hook of a child that names a variable ``state`` does not read the day's state.

    The argument is named in JavaScript by a name of its own, so only a hook
    that reads it is refused.
    """
    day = rx.ui.calendar.day(lambda state: rx.el.span(state.label, _Counter.create()))
    assert day.render()["children"] == [
        {
            "contents": (
                '((rx_tpl_state) => ((jsx("span", ({}), rx_tpl_state?.["label"], '
                "(jsx(span, ({})))))))"
            )
        }
    ]


def test_a_template_may_name_its_argument_in_a_string(ui_plugin: UIPlugin):
    """A hook that only says the argument's name in a string does not read the cell.

    Neither the word ``cell`` nor the argument's name in JavaScript, inside
    a string a handler is given, is a read of it.
    """
    weeks = [
        rx.ui.calendar.weeks(
            lambda cell, word=word: rx.ui.calendar.day(
                value=cell.date, on_mount=CalendarState.show(word)
            )
        )
        for word in ("cell", "rx_tpl_cell")
    ]
    assert [part.render()["name"] for part in weeks] == [
        "UISDKCalendarWeeks",
        "UISDKCalendarWeeks",
    ]


def test_a_function_inside_another_names_its_arguments_apart(ui_plugin: UIPlugin):
    """A day's function inside a grid's reads the grid's state, and its own, by names of their own.

    Both are called with a state: were the two named the same in JavaScript,
    the day's would hide the grid's, and the month would read the day's state.
    The day of the cell keeps the name of the cell of the weeks it is in.
    """
    grid = rx.ui.calendar.grid(
        lambda grid: rx.ui.calendar.weeks(
            lambda cell: rx.ui.calendar.day(
                lambda day: rx.el.span(grid.month, day.label, cell.date)
            )
        )
    )
    assert grid.render()["children"] == [
        {
            "contents": (
                "((rx_tpl_state) => ((jsx(UISDKCalendarWeeks, ({}), ((rx_tpl_cell) => "
                "((jsx(UISDKCalendarDay, ({className:sx_73550efafc_c,value:rx_tpl_cell.date}), "
                '((rx_tpl_state_1) => ((jsx("span", ({}), rx_tpl_state?.["month"], '
                'rx_tpl_state_1?.["label"], rx_tpl_cell?.["date"]))))))))))))'
            )
        }
    ]
