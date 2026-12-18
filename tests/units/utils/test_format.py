from __future__ import annotations

import datetime
import json
from typing import Any

import plotly.graph_objects as go
import pytest
from reflex_base import constants
from reflex_base.components.tags.tag import Tag
from reflex_base.constants.state import FIELD_MARKER
from reflex_base.event import (
    EventChain,
    EventHandler,
    EventSpec,
    JavascriptInputEvent,
    no_args_event_spec,
)
from reflex_base.style import Style
from reflex_base.utils import format
from reflex_base.utils.serializers import serialize_figure
from reflex_base.vars.base import LiteralVar, Var
from reflex_base.vars.function import FunctionStringVar
from reflex_base.vars.object import ObjectVar

pytest.importorskip("pydantic")


from tests.units.test_state import (
    ChildState,
    ChildState2,
    ChildState3,
    DateTimeState,
    GrandchildState,
    GrandchildState2,
    GrandchildState3,
    TestState,
)


def mock_event(arg):
    pass


def mock_event_two(arg):
    pass


def make_timeout_logger():
    return FunctionStringVar.create(
        "(...args) => { setTimeout(() => console.log('Timeout reached!', args), 1000); }"
    ).to(EventChain)


def test_format_prop_event_chain_pure_eventspec_grouped():
    """Pure EventSpec chains should preserve order with separate addEvents calls."""
    chain = EventChain(
        events=[
            EventSpec(handler=EventHandler(fn=mock_event)),
            EventSpec(handler=EventHandler(fn=mock_event_two)),
        ],
        args_spec=lambda e: [e],
    )

    assert format.format_prop(LiteralVar.create(chain)) == (
        '((_e) => {(addEvents([(ReflexEvent("mock_event", ({  }), ({  })))], '
        '[_e], ({  })));(addEvents([(ReflexEvent("mock_event_two", ({  }), '
        "({  })))], [_e], ({  })));})"
    )


def test_format_prop_event_chain_pure_function_var():
    """Pure FunctionVar chains should render as direct frontend calls."""
    log_after_timeout = make_timeout_logger()
    chain = EventChain(
        events=[log_after_timeout],
        args_spec=lambda e: [e],
    )

    assert format.format_prop(LiteralVar.create(chain)) == (
        "((_e) => (((...args) => { setTimeout(() => console.log('Timeout reached!', "
        "args), 1000); })(_e)))"
    )


def test_format_prop_event_chain_mixed_queue_and_function():
    """Mixed chains should alternate addEvents and direct calls in order."""
    log_after_timeout = make_timeout_logger()
    chain = EventChain(
        events=[
            EventSpec(handler=EventHandler(fn=mock_event)),
            log_after_timeout,
            EventSpec(handler=EventHandler(fn=mock_event_two)),
        ],
        args_spec=lambda e: [e],
    )

    assert format.format_prop(LiteralVar.create(chain)) == (
        '((_e) => {(addEvents([(ReflexEvent("mock_event", ({  }), ({  })))], '
        "[_e], ({  })));(((...args) => { setTimeout(() => console.log('Timeout reached!', "
        'args), 1000); })(_e));(addEvents([(ReflexEvent("mock_event_two", '
        "({  }), ({  })))], [_e], ({  })));})"
    )


def test_format_prop_event_chain_mixed_with_event_actions():
    """Mixed chains should preserve DOM event actions on the wrapper callback."""
    log_after_timeout = make_timeout_logger()
    chain = EventChain(
        events=[
            EventSpec(handler=EventHandler(fn=mock_event)),
            log_after_timeout,
        ],
        args_spec=lambda e: [e],
        event_actions={"preventDefault": True, "stopPropagation": True},
    )

    assert format.format_prop(LiteralVar.create(chain)) == (
        '((_e) => (applyEventActions((() => {(addEvents([(ReflexEvent("mock_event", '
        "({  }), ({  })))], [_e], ({  })));(((...args) => { setTimeout(() => "
        "console.log('Timeout reached!', args), 1000); })(_e));}), ({ "
        '["preventDefault"] : true, ["stopPropagation"] : true }), _e)))'
    )


def test_format_prop_event_chain_mixed_with_queueable_event_actions():
    """Mixed chains should forward non-DOM event actions to queued backend groups."""
    log_after_timeout = make_timeout_logger()
    chain = EventChain(
        events=[
            EventSpec(handler=EventHandler(fn=mock_event)),
            log_after_timeout,
        ],
        args_spec=lambda e: [e],
        event_actions={"preventDefault": True, "throttle": 250},
    )

    assert format.format_prop(LiteralVar.create(chain)) == (
        '((_e) => (applyEventActions((() => {(addEvents([(ReflexEvent("mock_event", '
        "({  }), ({  })))], [_e], ({  })));(((...args) => { setTimeout(() => "
        "console.log('Timeout reached!', args), 1000); })(_e));}), ({ "
        '["preventDefault"] : true, ["throttle"] : 250 }), _e)))'
    )


@pytest.mark.parametrize(
    ("input", "output"),
    [
        ("{", "}"),
        ("(", ")"),
        ("[", "]"),
        ("<", ">"),
        ('"', '"'),
        ("'", "'"),
    ],
)
def test_get_close_char(input: str, output: str):
    """Test getting the close character for a given open character.

    Args:
        input: The open character.
        output: The expected close character.
    """
    assert format.get_close_char(input) == output


@pytest.mark.parametrize(
    ("text", "open", "expected"),
    [
        ("", "{", False),
        ("{wrap}", "{", True),
        ("{wrap", "{", False),
        ("{wrap}", "(", False),
        ("(wrap)", "(", True),
        ("(abc)", "(", True),
        ("((abc))", "(", True),
        ("(a) + (b)", "(", False),
        ("(", "(", False),
        ('"abc"', '"', True),
        ("'abc'", "'", True),
        ("`abc`", "`", True),
        ('""', '"', True),
        ("''", "'", True),
        ("``", "`", True),
        ('"', '"', False),
        ("'", "'", False),
        ("`", "`", False),
        ('"abc', '"', False),
        ('abc"', '"', False),
        ('"a" + "b"', '"', False),
        ("'a' + 'b'", "'", False),
        ("`a` + `b`", "`", False),
        ('""""', '"', False),
        ('"a"b"', '"', False),
        ('"a\\"b"', '"', True),
        ("'a\\'b'", "'", True),
        ("`a\\`b`", "`", True),
        ('"a\\\\"', '"', True),
        ('"a\\\\" + "b"', '"', False),
        ('"a\\"', '"', False),
        ('"a" + "b\\"', '"', False),
        ('"{a}"', '"', True),
        ("'\"'", "'", True),
        ('"a" + "b"', "'", False),
    ],
)
def test_is_wrapped(text: str, open: str, expected: bool):
    """Test checking if a string is wrapped in the given open and close characters.

    Args:
        text: The text to check.
        open: The open character.
        expected: Whether the text is wrapped.
    """
    assert format.is_wrapped(text, open) == expected


@pytest.mark.parametrize(
    ("text", "open", "check_first", "num", "expected"),
    [
        ("", "{", True, 1, "{}"),
        ("wrap", "{", True, 1, "{wrap}"),
        ("wrap", "(", True, 1, "(wrap)"),
        ("wrap", "(", True, 2, "((wrap))"),
        ("(wrap)", "(", True, 1, "(wrap)"),
        ("{wrap}", "{", True, 2, "{wrap}"),
        ("(wrap)", "{", True, 1, "{(wrap)}"),
        ("(wrap)", "(", False, 1, "((wrap))"),
        ("((wrap))", "(", True, 1, "((wrap))"),
        ("(a) + (b)", "(", True, 1, "((a) + (b))"),
        ('"wrap"', '"', True, 1, '"wrap"'),
        ("'wrap'", "'", True, 1, "'wrap'"),
        ("`wrap`", "`", True, 1, "`wrap`"),
        ('""', '"', True, 1, '""'),
        ('"wrap"', '"', False, 1, '""wrap""'),
        ('"a" + "b"', '"', True, 1, '""a" + "b""'),
        ('"', '"', True, 1, '"""'),
        ('"a\\"b"', '"', True, 1, '"a\\"b"'),
        ('"a\\\\" + "b"', '"', True, 1, '""a\\\\" + "b""'),
        ("wrap", '"', True, 1, '"wrap"'),
    ],
)
def test_wrap(text: str, open: str, expected: str, check_first: bool, num: int):
    """Test wrapping a string.

    Args:
        text: The text to wrap.
        open: The open character.
        expected: The expected output string.
        check_first: Whether to check if the text is already wrapped.
        num: The number of times to wrap the text.
    """
    assert format.wrap(text, open, check_first=check_first, num=num) == expected


@pytest.mark.parametrize(
    ("string", "expected_output"),
    [
        ("This is a random string", "This is a random string"),
        (
            "This is a random string with `backticks`",
            "This is a random string with \\`backticks\\`",
        ),
        (
            "This is a string with ${someValue[`string interpolation`]} unescaped",
            "This is a string with ${someValue[`string interpolation`]} unescaped",
        ),
        (
            "This is a string with `backticks` and ${someValue[`string interpolation`]} unescaped",
            "This is a string with \\`backticks\\` and ${someValue[`string interpolation`]} unescaped",
        ),
        (
            "This is a string with `backticks`, ${someValue[`the first string interpolation`]} and ${someValue[`the second`]}",
            "This is a string with \\`backticks\\`, ${someValue[`the first string interpolation`]} and ${someValue[`the second`]}",
        ),
    ],
)
def test_escape_js_string(string, expected_output):
    assert format._escape_js_string(string) == expected_output


@pytest.mark.parametrize(
    ("text", "indent_level", "expected"),
    [
        ("", 2, ""),
        ("hello", 2, "hello"),
        ("hello\nworld", 2, "  hello\n  world\n"),
        ("hello\nworld", 4, "    hello\n    world\n"),
        ("  hello\n  world", 2, "    hello\n    world\n"),
    ],
)
def test_indent(text: str, indent_level: int, expected: str, windows_platform: bool):
    """Test indenting a string.

    Args:
        text: The text to indent.
        indent_level: The number of spaces to indent by.
        expected: The expected output string.
        windows_platform: Whether the system is windows.
    """
    assert format.indent(text, indent_level) == (
        expected.replace("\n", "\r\n") if windows_platform else expected
    )


@pytest.mark.parametrize(
    ("input", "output"),
    [
        ("", ""),
        ("hello", "hello"),
        ("Hello", "hello"),
        ("camelCase", "camel_case"),
        ("camelTwoHumps", "camel_two_humps"),
        ("_start_with_underscore", "_start_with_underscore"),
        ("__start_with_double_underscore", "__start_with_double_underscore"),
        ("kebab-case", "kebab_case"),
        ("double-kebab-case", "double_kebab_case"),
        (":start-with-colon", ":start_with_colon"),
        (":-start-with-colon-dash", ":_start_with_colon_dash"),
    ],
)
def test_to_snake_case(input: str, output: str):
    """Test converting strings to snake case.

    Args:
        input: The input string.
        output: The expected output string.
    """
    assert format.to_snake_case(input) == output


@pytest.mark.parametrize(
    ("input", "output"),
    [
        ("", ""),
        ("hello", "hello"),
        ("Hello", "Hello"),
        ("snake_case", "snakeCase"),
        ("snake_case_two", "snakeCaseTwo"),
        ("kebab-case", "kebabCase"),
        ("kebab-case-two", "kebabCaseTwo"),
        ("snake_kebab-case", "snakeKebabCase"),
        ("_hover", "Hover"),
        ("-starts-with-hyphen", "StartsWithHyphen"),
        ("--starts-with-double-hyphen", "StartsWithDoubleHyphen"),
        ("_starts_with_underscore", "StartsWithUnderscore"),
        ("__starts_with_double_underscore", "StartsWithDoubleUnderscore"),
        (":start-with-colon", ":startWithColon"),
        (":-start-with-colon-dash", ":StartWithColonDash"),
    ],
)
def test_to_camel_case(input: str, output: str):
    """Test converting strings to camel case.

    Args:
        input: The input string.
        output: The expected output string.
    """
    assert format.to_camel_case(input) == output


@pytest.mark.parametrize(
    ("input", "output"),
    [
        ("", ""),
        ("hello", "Hello"),
        ("Hello", "Hello"),
        ("snake_case", "SnakeCase"),
        ("snake_case_two", "SnakeCaseTwo"),
    ],
)
def test_to_title_case(input: str, output: str):
    """Test converting strings to title case.

    Args:
        input: The input string.
        output: The expected output string.
    """
    assert format.to_title_case(input) == output


@pytest.mark.parametrize(
    ("input", "output"),
    [
        ("", ""),
        ("hello", "hello"),
        ("Hello", "hello"),
        ("snake_case", "snake-case"),
        ("snake_case_two", "snake-case-two"),
        (":startWithColon", ":start-with-colon"),
        (":StartWithColonDash", ":-start-with-colon-dash"),
        (":start_with_colon", ":start-with-colon"),
        (":_start_with_colon_dash", ":-start-with-colon-dash"),
    ],
)
def test_to_kebab_case(input: str, output: str):
    """Test converting strings to kebab case.

    Args:
        input: the input string.
        output: the output string.
    """
    assert format.to_kebab_case(input) == output


@pytest.mark.parametrize(
    ("input", "output"),
    [
        ("", "{``}"),
        ("hello", "{`hello`}"),
        ("hello world", "{`hello world`}"),
        ("hello=`world`", "{`hello=\\`world\\``}"),
    ],
)
def test_format_string(input: str, output: str):
    """Test formatting the input as JS string literal.

    Args:
        input: the input string.
        output: the output string.
    """
    assert format.format_string(input) == output


@pytest.mark.parametrize(
    ("input", "output"),
    [
        (LiteralVar.create(value="test"), '"test"'),
        (Var(_js_expr="test"), "test"),
    ],
)
def test_format_var(input: Var, output: str):
    assert str(input) == output


@pytest.mark.parametrize(
    ("route", "expected"),
    [
        ("", "index"),
        ("/", "index"),
        ("custom-route", "custom-route"),
        ("custom-route/", "custom-route"),
        ("/custom-route", "custom-route"),
        ("/custom_route", "custom_route"),
        ("/CUSTOM_route", "CUSTOM_route"),
    ],
)
def test_format_route(route: str, expected: str):
    """Test formatting a route.

    Args:
        route: The route to format.
        expected: The expected formatted route.
    """
    assert format.format_route(route) == expected


@pytest.mark.parametrize(
    ("condition", "match_cases", "default", "expected"),
    [
        (
            "state__state.value",
            [
                ([LiteralVar.create(1)], LiteralVar.create("red")),
                (
                    [LiteralVar.create(2), LiteralVar.create(3)],
                    LiteralVar.create("blue"),
                ),
                ([TestState.mapping], TestState.num1),
                (
                    [LiteralVar.create(f"{TestState.map_key}-key")],
                    LiteralVar.create("return-key"),
                ),
            ],
            LiteralVar.create("yellow"),
            (
                '(() => { switch (JSON.stringify(state__state.value)) {case JSON.stringify(1):  return ("red");  break;case JSON.stringify(2): case JSON.stringify(3):  '
                f'return ("blue");  break;case JSON.stringify({TestState.get_full_name()}.mapping{FIELD_MARKER}):  return '
                f'({TestState.get_full_name()}.num1{FIELD_MARKER});  break;case JSON.stringify(({TestState.get_full_name()}.map_key{FIELD_MARKER}+"-key")):  return ("return-key");'
                '  break;default:  return ("yellow");  break;};})()'
            ),
        )
    ],
)
def test_format_match(
    condition: str,
    match_cases: list[tuple[list[Var], Var]],
    default: Var,
    expected: str,
):
    """Test formatting a match statement.

    Args:
        condition: The condition to match.
        match_cases: List of match cases to be matched.
        default: Catchall case for the match statement.
        expected: The expected string output.
    """
    assert format.format_match(condition, match_cases, default) == expected


@pytest.mark.parametrize(
    ("prop", "formatted"),
    [
        ("string", '"string"'),
        ("{wrapped_string}", '"{wrapped_string}"'),
        (True, "true"),
        (False, "false"),
        (123, "123"),
        (3.15, "3.15"),
        ([1, 2, 3], "[1, 2, 3]"),
        (["a", "b", "c"], '["a", "b", "c"]'),
        ({"a": 1, "b": 2, "c": 3}, '({ ["a"] : 1, ["b"] : 2, ["c"] : 3 })'),
        ({"a": 'foo "bar" baz'}, r'({ ["a"] : "foo \"bar\" baz" })'),
        (
            {
                "a": 'foo "{ "bar" }" baz',
                "b": Var(_js_expr="val", _var_type=str).guess_type(),
            },
            r'({ ["a"] : "foo \"{ \"bar\" }\" baz", ["b"] : val })',
        ),
        (
            EventChain(
                events=[EventSpec(handler=EventHandler(fn=mock_event))],
                args_spec=no_args_event_spec,
            ),
            '((...args) => (addEvents([(ReflexEvent("mock_event", ({  }), ({  })))], args, ({  }))))',
        ),
        (
            EventChain(
                events=[
                    EventSpec(
                        handler=EventHandler(fn=mock_event),
                        args=(
                            (
                                Var(_js_expr="arg"),
                                Var(
                                    _js_expr="_e",
                                )
                                .to(ObjectVar, JavascriptInputEvent)
                                .target.value,
                            ),
                        ),
                    )
                ],
                args_spec=lambda e: [e.target.value],
            ),
            '((_e) => (addEvents([(ReflexEvent("mock_event", ({ ["arg"] : _e?.["target"]?.["value"] }), ({  })))], [_e], ({  }))))',
        ),
        (
            EventChain(
                events=[EventSpec(handler=EventHandler(fn=mock_event))],
                args_spec=no_args_event_spec,
                event_actions={"stopPropagation": True},
            ),
            '((...args) => (applyEventActions((() => {(addEvents([(ReflexEvent("mock_event", ({  }), ({  })))], args, ({  })));}), ({ ["stopPropagation"] : true }), ...args)))',
        ),
        (
            EventChain(
                events=[
                    EventSpec(
                        handler=EventHandler(fn=mock_event),
                        event_actions={"stopPropagation": True},
                    )
                ],
                args_spec=no_args_event_spec,
            ),
            '((...args) => (addEvents([(ReflexEvent("mock_event", ({  }), ({ ["stopPropagation"] : true })))], args, ({  }))))',
        ),
        (
            EventChain(
                events=[EventSpec(handler=EventHandler(fn=mock_event))],
                args_spec=no_args_event_spec,
                event_actions={"preventDefault": True},
            ),
            '((...args) => (applyEventActions((() => {(addEvents([(ReflexEvent("mock_event", ({  }), ({  })))], args, ({  })));}), ({ ["preventDefault"] : true }), ...args)))',
        ),
        ({"a": "red", "b": "blue"}, '({ ["a"] : "red", ["b"] : "blue" })'),
        (Var(_js_expr="var", _var_type=int).guess_type(), "var"),
        (
            Var(
                _js_expr="_",
                _var_type=Any,
            ),
            "_",
        ),
        (
            Var(_js_expr='state.colors["a"]', _var_type=str).guess_type(),
            'state.colors["a"]',
        ),
        (
            {"a": Var(_js_expr="val", _var_type=str).guess_type()},
            '({ ["a"] : val })',
        ),
        (
            {"a": Var(_js_expr='"val"', _var_type=str).guess_type()},
            '({ ["a"] : "val" })',
        ),
        (
            {"a": Var(_js_expr='state.colors["val"]', _var_type=str).guess_type()},
            '({ ["a"] : state.colors["val"] })',
        ),
        # tricky real-world case from markdown component
        (
            {
                "h1": Var(
                    _js_expr=f"(({{node, ...props}}) => <Heading {{...props}} {''.join(Tag(name='', props=Style({'as_': 'h1'})).format_props())} />)"
                ),
            },
            '({ ["h1"] : (({node, ...props}) => <Heading {...props} as:"h1" />) })',
        ),
    ],
)
def test_format_prop(prop: Var, formatted: str):
    """Test that the formatted value of an prop is correct.

    Args:
        prop: The prop to test.
        formatted: The expected formatted value.
    """
    assert format.format_prop(LiteralVar.create(prop)) == formatted


@pytest.mark.parametrize(
    ("prop", "formatted"),
    [
        ({"a": 1}, '{{"a": 1}}'),
        ({"nested": {"b": [1, 2]}}, '{{"nested": {"b": [1, 2]}}}'),
        ({}, "{{}}"),
        ({"d": datetime.date(2026, 1, 2)}, '{{"d": "2026-01-02"}}'),
    ],
)
def test_format_prop_raw_dict(prop: dict, formatted: str):
    """Test that a raw dict prop is JSON-dumped and wrapped in braces.

    Args:
        prop: The dict prop to test.
        formatted: The expected formatted value.
    """
    assert format.format_prop(prop) == formatted


@pytest.mark.parametrize(
    ("single_props", "key_value_props", "output"),
    [
        (
            [Var(_js_expr="props")],
            {"key": 42},
            ["key:42", "...props"],
        ),
    ],
)
def test_format_props(single_props, key_value_props, output):
    """Test the result of formatting a set of props (both single and keyvalue).

    Args:
        single_props: the list of single props
        key_value_props: the dict of key value props
        output: the expected output
    """
    assert format.format_props(*single_props, **key_value_props) == output


@pytest.mark.parametrize(
    ("input", "output"),
    [
        (EventHandler(fn=mock_event), ("", "mock_event")),
    ],
)
def test_get_handler_parts(input, output):
    assert format.get_event_handler_parts(input) == output


@pytest.mark.parametrize(
    ("input", "output"),
    [
        (TestState.do_something, f"{TestState.get_full_name()}.do_something"),
        (
            ChildState.change_both,
            f"{ChildState.get_full_name()}.change_both",
        ),
        (
            GrandchildState.do_nothing,
            f"{GrandchildState.get_full_name()}.do_nothing",
        ),
    ],
)
def test_format_event_handler(input, output):
    """Test formatting an event handler.

    Args:
        input: The event handler input.
        output: The expected output.
    """
    assert format.format_event_handler(input) == output


@pytest.mark.parametrize(
    ("input", "output"),
    [
        (
            EventSpec(handler=EventHandler(fn=mock_event)),
            '(ReflexEvent("mock_event", ({  }), ({  })))',
        ),
    ],
)
def test_format_event(input, output):
    assert str(LiteralVar.create(input)) == output


@pytest.mark.parametrize(
    ("input", "output"),
    [
        ({"query": {"k1": 1, "k2": 2}}, {"k1": 1, "k2": 2}),
        ({"query": {"k1": 1, "k-2": 2}}, {"k1": 1, "k_2": 2}),
    ],
)
def test_format_query_params(input, output):
    assert format.format_query_params(input) == output


formatted_router_vars = {
    "rx_router_route_id" + FIELD_MARKER: "",
    "rx_router_url" + FIELD_MARKER: {
        "scheme": "",
        "netloc": "",
        "origin": "://",
        "path": "",
        "query": "",
        "query_parameters": {},
        "fragment": "",
        "href": "",
    },
    "rx_router_session" + FIELD_MARKER: {
        "client_token": "",
        "client_ip": "",
        "session_id": "",
        "backend_url": "",
    },
    "rx_router_headers" + FIELD_MARKER: {
        "host": "",
        "origin": "",
        "upgrade": "",
        "connection": "",
        "pragma": "",
        "cache_control": "",
        "user_agent": "",
        "sec_websocket_version": "",
        "sec_websocket_key": "",
        "sec_websocket_extensions": "",
        "accept_encoding": "",
        "accept_language": "",
        "raw_headers": {},
    },
    "rx_router_page" + FIELD_MARKER: {
        "host": "",
        "path": "",
        "raw_path": "",
        "full_path": "",
        "full_raw_path": "",
        "params": {},
    },
}


@pytest.mark.parametrize(
    ("input", "output"),
    [
        (
            TestState(_reflex_internal_init=True).dict(),  # pyright: ignore [reportCallIssue]
            {
                TestState.get_full_name(): {
                    "array" + FIELD_MARKER: [1, 2, 3.15],
                    "complex" + FIELD_MARKER: {
                        1: {"prop1": 42, "prop2": "hello"},
                        2: {"prop1": 42, "prop2": "hello"},
                    },
                    "dt" + FIELD_MARKER: "1989-11-09 18:53:00+01:00",
                    "fig" + FIELD_MARKER: serialize_figure(go.Figure()),
                    "key" + FIELD_MARKER: "",
                    "map_key" + FIELD_MARKER: "a",
                    "mapping" + FIELD_MARKER: {"a": [1, 2, 3], "b": [4, 5, 6]},
                    "mixin" + FIELD_MARKER: "mixin_value",
                    "num1" + FIELD_MARKER: 0,
                    "num2" + FIELD_MARKER: 3.15,
                    "obj" + FIELD_MARKER: {"prop1": 42, "prop2": "hello"},
                    "sum" + FIELD_MARKER: 3.15,
                    "upper" + FIELD_MARKER: "",
                    **formatted_router_vars,
                    "asynctest" + FIELD_MARKER: 0,
                },
                ChildState.get_full_name(): {
                    "count" + FIELD_MARKER: 23,
                    "value" + FIELD_MARKER: "",
                },
                ChildState2.get_full_name(): {"value" + FIELD_MARKER: ""},
                ChildState3.get_full_name(): {"value" + FIELD_MARKER: ""},
                GrandchildState.get_full_name(): {"value2" + FIELD_MARKER: ""},
                GrandchildState2.get_full_name(): {"cached" + FIELD_MARKER: ""},
                GrandchildState3.get_full_name(): {"computed" + FIELD_MARKER: ""},
            },
        ),
        (
            DateTimeState(_reflex_internal_init=True).dict(),  # pyright: ignore [reportCallIssue]
            {
                DateTimeState.get_full_name(): {
                    "d" + FIELD_MARKER: "1989-11-09",
                    "dt" + FIELD_MARKER: "1989-11-09 18:53:00+01:00",
                    "t" + FIELD_MARKER: "18:53:00+01:00",
                    "td" + FIELD_MARKER: "11 days, 0:11:00",
                    **formatted_router_vars,
                },
            },
        ),
    ],
)
def test_format_state(input, output):
    """Test that the format state is correct.

    Args:
        input: The state to format.
        output: The expected formatted state.
    """
    assert json.loads(format.json_dumps(input)) == json.loads(format.json_dumps(output))


@pytest.mark.parametrize(
    ("input", "output"),
    [
        ("input1", "ref_input1"),
        ("input 1", "ref_input_1"),
        ("input-1", "ref_input_1"),
        ("input_1", "ref_input_1"),
        ("a long test?1! name", "ref_a_long_test_1_name"),
    ],
)
def test_format_ref(input, output):
    """Test formatting a ref.

    Args:
        input: The name to format.
        output: The expected formatted name.
    """
    assert format.format_ref(input) == output


@pytest.mark.parametrize("var_type", [str, int])
def test_format_ref_names_an_f_string_var_by_its_expression(var_type: type):
    """A Var in an f-string id gives a ref name free of its run-dependent hash.

    Args:
        var_type: The type of the Var, which does not change the name.
    """
    var = Var(_js_expr="item", _var_type=var_type)

    assert format.format_ref(f"zone-{var}") == "ref_zone_item"


@pytest.mark.parametrize("key", ["xyz", "123"])
def test_format_ref_drops_a_marker_of_no_known_var(key: str):
    """A ref string can hold a marker that no Var in this process wrote.

    Args:
        key: The marker content: not a hash, or a hash of no known Var.
    """
    ref = (
        f"a-{constants.REFLEX_VAR_OPENING_TAG}{key}{constants.REFLEX_VAR_CLOSING_TAG}b"
    )

    assert format.format_ref(ref) == "ref_a_b"


@pytest.mark.parametrize(
    ("input", "output"),
    [
        (("my_array", None), "refs_my_array"),
        (("my_array", LiteralVar.create(0)), "refs_my_array[0]"),
        (("my_array", LiteralVar.create(1)), "refs_my_array[1]"),
        (("item_{}".format(Var(_js_expr="someVar")), None), "refs_item_someVar"),
        (
            ("item_{}".format(Var(_js_expr="someVar")), LiteralVar.create(0)),
            "refs_item_someVar[0]",
        ),
    ],
)
def test_format_array_ref(input, output):
    assert format.format_array_ref(input[0], input[1]) == output


@pytest.mark.parametrize(
    ("input", "output"),
    [
        ("library@^0.1.2", "library"),
        ("library", "library"),
        ("@library@^0.1.2", "@library"),
        ("@library", "@library"),
    ],
)
def test_format_library_name(input: str, output: str):
    """Test formatting a library name to remove the @version part.

    Args:
        input: the input string.
        output: the output string.
    """
    assert format.format_library_name(input) == output


@pytest.mark.parametrize(
    ("input", "output"),
    [
        (None, "null"),
        (True, "true"),
        (1, "1"),
        (1.0, "1.0"),
        ([], "[]"),
        ([1, 2, 3], "[1, 2, 3]"),
        ({}, "{}"),
        ({"k1": False, "k2": True}, '{"k1": false, "k2": true}'),
        (
            [datetime.timedelta(1, 1, 1), datetime.timedelta(1, 1, 2)],
            '["1 day, 0:00:01.000001", "1 day, 0:00:01.000002"]',
        ),
        (
            {"key1": datetime.timedelta(1, 1, 1), "key2": datetime.timedelta(1, 1, 2)},
            '{"key1": "1 day, 0:00:01.000001", "key2": "1 day, 0:00:01.000002"}',
        ),
    ],
)
def test_json_dumps(input, output):
    assert format.json_dumps(input) == output


def test_sanitize_client_log_value_respects_max_length():
    """The sanitized value never exceeds max_length, even when truncated."""
    out = format.sanitize_client_log_value("A" * 5000, max_length=500)
    assert len(out) <= 500
    assert out.endswith("... (truncated)")


def test_sanitize_client_log_value_strips_control_characters():
    """Control characters cannot be used to forge extra backend log lines."""
    out = format.sanitize_client_log_value("\x1b[31mred\x1b[0m\nFAKE LOG LINE\tx")
    assert "\x1b" not in out
    assert "\n" not in out
    assert "\t" not in out


@pytest.mark.parametrize(
    "payload",
    [
        "x[/bold]y",
        "x[/]y",
        "[blink bold red]FAKE",
        "[link=https://evil.example]z[/link]",
    ],
)
def test_sanitize_client_log_value_escapes_markup(payload: str):
    """Client-supplied rich markup is escaped so printing it cannot raise.

    Args:
        payload: The markup payload a client could send.
    """
    from reflex_base.utils import console

    # Must not raise MarkupError when parsed by rich.
    console.print(f"[Frontend Error] {format.sanitize_client_log_value(payload)}")


def test_sanitize_client_log_value_bounds_work_before_scanning():
    """Only max_length characters are scanned, however long the input is."""
    scanned = 0

    class CountingStr(str):
        def __getitem__(self, item: Any):
            nonlocal scanned
            result = super().__getitem__(item)
            if isinstance(item, slice):
                scanned = len(result)
            return result

    format.sanitize_client_log_value(CountingStr("A" * 100_000), max_length=500)
    assert scanned == 500
