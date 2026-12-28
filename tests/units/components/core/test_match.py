import dataclasses
import re
from typing import Any

import pytest
from reflex_base.components.component import Component
from reflex_base.constants.state import FIELD_MARKER
from reflex_base.utils.exceptions import MatchTypeError
from reflex_base.utils.imports import ImportVar
from reflex_base.vars.base import Var
from reflex_base.vars.object import ObjectVar
from reflex_components_core.core.match import Match

import reflex as rx
from reflex.state import BaseState


class MatchState(BaseState):
    """A test state."""

    value: int = 0
    num: int = 5
    string: str = "random string"
    tags: set[str] = {"c", "d"}


def test_match_components():
    """Test matching cases with return values as components."""
    match_case_tuples = (
        (1, rx.text("first value")),
        (2, 3, rx.text("second value")),
        ([1, 2], rx.text("third value")),
        ("random", rx.text("fourth value")),
        ({"foo": "bar"}, rx.text("fifth value")),
        (MatchState.num + 1, rx.text("sixth value")),
        rx.text("default value"),
    )
    match_comp = rx.match(MatchState.value, *match_case_tuples)

    assert isinstance(match_comp, Component)
    match_dict = match_comp.render()
    assert match_dict["name"] == "Fragment"

    [match_child] = match_dict["children"]

    assert str(match_child["cond"]) == f"{MatchState.get_name()}.value" + FIELD_MARKER

    match_cases = match_child["match_cases"]
    assert len(match_cases) == 6
    assert match_cases[0][0] == ["1"]
    first_return_value_render = match_cases[0][1]
    assert first_return_value_render["name"] == "RadixThemesText"
    assert first_return_value_render["children"][0]["contents"] == '"first value"'

    assert match_cases[1][0] == ["2", "3"]
    second_return_value_render = match_cases[1][1]
    assert second_return_value_render["name"] == "RadixThemesText"
    assert second_return_value_render["children"][0]["contents"] == '"second value"'

    assert match_cases[2][0] == ["[1, 2]"]
    third_return_value_render = match_cases[2][1]
    assert third_return_value_render["name"] == "RadixThemesText"
    assert third_return_value_render["children"][0]["contents"] == '"third value"'

    assert match_cases[3][0] == ['"random"']
    fourth_return_value_render = match_cases[3][1]
    assert fourth_return_value_render["name"] == "RadixThemesText"
    assert fourth_return_value_render["children"][0]["contents"] == '"fourth value"'

    assert match_cases[4][0] == ['({ ["foo"] : "bar" })']
    fifth_return_value_render = match_cases[4][1]
    assert fifth_return_value_render["name"] == "RadixThemesText"
    assert fifth_return_value_render["children"][0]["contents"] == '"fifth value"'

    assert match_cases[5][0] == [f"({MatchState.get_name()}.num{FIELD_MARKER} + 1)"]
    fifth_return_value_render = match_cases[5][1]
    assert fifth_return_value_render["name"] == "RadixThemesText"
    assert fifth_return_value_render["children"][0]["contents"] == '"sixth value"'

    default = match_child["default"]

    assert default["name"] == "RadixThemesText"
    assert default["children"][0]["contents"] == '"default value"'


@pytest.mark.parametrize(
    ("cases", "expected"),
    [
        (
            (
                (1, "first"),
                (2, 3, "second value"),
                ([1, 2], "third-value"),
                ("random", "fourth_value"),
                ({"foo": "bar"}, "fifth value"),
                (MatchState.num + 1, "sixth value"),
                (f"{MatchState.value} - string", MatchState.string),
                (MatchState.string, f"{MatchState.value} - string"),
                "default value",
            ),
            (
                f'(() => {{ switch (JSON.stringify({MatchState.get_name()}.value{FIELD_MARKER})) {{case JSON.stringify(1):  return ("first");  break;case JSON.stringify(2): case JSON.stringify(3):  return '
                '("second value");  break;case JSON.stringify([1, 2]):  return ("third-value");  break;case JSON.stringify("random"):  '
                'return ("fourth_value");  break;case JSON.stringify(({ ["foo"] : "bar" })):  return ("fifth value");  '
                f'break;case JSON.stringify(({MatchState.get_name()}.num{FIELD_MARKER} + 1)):  return ("sixth value");  break;case JSON.stringify(({MatchState.get_name()}.value{FIELD_MARKER}+" - string")):  '
                f'return ({MatchState.get_name()}.string{FIELD_MARKER});  break;case JSON.stringify({MatchState.get_name()}.string{FIELD_MARKER}):  return (({MatchState.get_name()}.value{FIELD_MARKER}+" - string"));  break;default:  '
                'return ("default value");  break;};})()'
            ),
        ),
        (
            (
                (1, "first"),
                (2, 3, "second value"),
                ([1, 2], "third-value"),
                ("random", "fourth_value"),
                ({"foo": "bar"}, "fifth value"),
                (MatchState.num + 1, "sixth value"),
                (f"{MatchState.value} - string", MatchState.string),
                (MatchState.string, f"{MatchState.value} - string"),
                MatchState.string,
            ),
            (
                f'(() => {{ switch (JSON.stringify({MatchState.get_name()}.value{FIELD_MARKER})) {{case JSON.stringify(1):  return ("first");  break;case JSON.stringify(2): case JSON.stringify(3):  return '
                '("second value");  break;case JSON.stringify([1, 2]):  return ("third-value");  break;case JSON.stringify("random"):  '
                'return ("fourth_value");  break;case JSON.stringify(({ ["foo"] : "bar" })):  return ("fifth value");  '
                f'break;case JSON.stringify(({MatchState.get_name()}.num{FIELD_MARKER} + 1)):  return ("sixth value");  break;case JSON.stringify(({MatchState.get_name()}.value{FIELD_MARKER}+" - string")):  '
                f'return ({MatchState.get_name()}.string{FIELD_MARKER});  break;case JSON.stringify({MatchState.get_name()}.string{FIELD_MARKER}):  return (({MatchState.get_name()}.value{FIELD_MARKER}+" - string"));  break;default:  '
                f"return ({MatchState.get_name()}.string{FIELD_MARKER});  break;}};}})()"
            ),
        ),
    ],
)
def test_match_vars(cases, expected):
    """Test matching cases with return values as Vars.

    Args:
        cases: The match cases.
        expected: The expected var full name.
    """
    match_comp = Match.create(MatchState.value, *cases)
    assert isinstance(match_comp, Var)
    assert str(match_comp) == expected


def test_match_set_case_compares_by_elements():
    """A set case matches a set subject whatever order the subject arrives in.

    A state set is serialized in its hash-seed dependent iteration order, so the
    subject is swapped for the set case it equals before the JSON comparison.
    The cases themselves compile as before.
    """
    tags = f"{MatchState.get_name()}.tags{FIELD_MARKER}"
    match_var = Match.create(
        MatchState.tags, ({"d", "c"}, "cd"), (["c", "d"], "list"), "other"
    )
    assert isinstance(match_var, Var)
    assert str(match_var) == (
        f'(() => {{ switch (JSON.stringify(pySetMatch({tags}, [["c", "d"]]))) {{'
        'case JSON.stringify(["c", "d"]):  return ("cd");  break;'
        'case JSON.stringify(["c", "d"]):  return ("list");  break;'
        'default:  return ("other");  break;};})()'
    )
    var_data = match_var._get_all_var_data()
    assert var_data is not None
    assert (
        ImportVar(tag="pySetMatch", install=False)
        in dict(var_data.imports)["$/utils/helpers/set.js"]
    )

    match_comp = rx.match(
        MatchState.tags, ({"d", "c"}, rx.text("cd")), rx.text("other")
    )
    assert isinstance(match_comp, Component)
    match_child = match_comp.render()["children"][0]
    assert match_child["cond"] == f'pySetMatch({tags}, [["c", "d"]])'
    assert match_child["match_cases"][0][0] == ['["c", "d"]']
    assert (
        ImportVar(tag="pySetMatch", install=False)
        in (match_comp._get_all_imports()["$/utils/helpers/set.js"])
    )


def test_match_set_case_with_untyped_subject():
    """A subject not typed as a set still matches a set case it equals."""
    result = Match.create(
        Var(_js_expr="item", _var_type=Any),
        ("ready", "string"),
        ({1, 2}, "set"),
        (MatchState.tags, "state set"),
        "other",
    )
    tags = f"{MatchState.get_name()}.tags{FIELD_MARKER}"
    assert str(result) == (
        f"(() => {{ switch (JSON.stringify(pySetMatch(item, [[1, 2], {tags}]))) {{"
        'case JSON.stringify("ready"):  return ("string");  break;'
        'case JSON.stringify([1, 2]):  return ("set");  break;'
        f'case JSON.stringify({tags}):  return ("state set");  break;'
        'default:  return ("other");  break;};})()'
    )


def test_match_set_subject_without_set_case_is_unchanged():
    """Only a set case changes the compiled match; a set subject alone does not."""
    tags = f"{MatchState.get_name()}.tags{FIELD_MARKER}"
    assert str(Match.create(MatchState.tags, (["c", "d"], "list"), "other")) == (
        f"(() => {{ switch (JSON.stringify({tags})) {{"
        'case JSON.stringify(["c", "d"]):  return ("list");  break;'
        'default:  return ("other");  break;};})()'
    )


def test_match_on_component_without_default():
    """Test that matching cases with return values as components returns a Fragment
    as the default case if not provided.
    """
    from reflex_components_core.base.fragment import Fragment

    match_case_tuples = (
        (1, rx.text("first value")),
        (2, 3, rx.text("second value")),
    )

    match_comp = rx.match(MatchState.value, *match_case_tuples)
    assert isinstance(match_comp, Component)
    default = match_comp.render()["children"][0]["default"]

    assert isinstance(default, dict)
    assert default["name"] == Fragment.__name__


def test_match_on_var_no_default():
    """Test that an error is thrown when cases with return Values as Var do not have a default case."""
    match_case_tuples = (
        (1, "red"),
        (2, 3, "blue"),
        ([1, 2], "green"),
    )

    with pytest.raises(
        ValueError,
        match="For cases with return types as Vars, a default case must be provided",
    ):
        Match.create(MatchState.value, *match_case_tuples)


@pytest.mark.parametrize(
    "match_case",
    [
        (
            (1, "red"),
            (2, 3, "blue"),
            "black",
            ([1, 2], "green"),
        ),
        (
            (1, rx.text("first value")),
            (2, 3, rx.text("second value")),
            ([1, 2], rx.text("third value")),
            rx.text("default value"),
            ("random", rx.text("fourth value")),
            ({"foo": "bar"}, rx.text("fifth value")),
            (MatchState.num + 1, rx.text("sixth value")),
        ),
    ],
)
def test_match_default_not_last_arg(match_case):
    """Test that an error is thrown when the default case is not the last arg.

    Args:
        match_case: The cases to match.
    """
    with pytest.raises(
        ValueError,
        match=r"rx\.match should have tuples of cases and one default case as the last argument\.",
    ):
        Match.create(MatchState.value, *match_case)


@pytest.mark.parametrize(
    "match_case",
    [
        (
            (1, "red"),
            (2, 3, "blue"),
            ("green",),
            "black",
        ),
        (
            (1, rx.text("first value")),
            (2, 3, rx.text("second value")),
            ([1, 2],),
            rx.text("default value"),
        ),
    ],
)
def test_match_case_tuple_elements(match_case):
    """Test that a match has at least 2 elements(a condition and a return value).

    Args:
        match_case: The cases to match.
    """
    with pytest.raises(
        ValueError,
        match=r"A case tuple should have at least a match case element and a return value\.",
    ):
        Match.create(MatchState.value, *match_case)


@pytest.mark.parametrize(
    ("cases", "error_msg"),
    [
        (
            (
                (1, rx.text("first value")),
                (2, 3, rx.text("second value")),
                ([1, 2], rx.text("third value")),
                ("random", "red"),
                ({"foo": "bar"}, "green"),
                (MatchState.num + 1, "black"),
                rx.text("default value"),
            ),
            (
                'Match cases should have the same return types. Case 3 with return value `"red"` of type '
                "<class 'reflex_base.vars.sequence.LiteralStringVar'> is not <class 'reflex_base.components.component.BaseComponent'>"
            ),
        ),
        (
            (
                ("random", "red"),
                ({"foo": "bar"}, "green"),
                (MatchState.num + 1, "black"),
                (1, rx.text("first value")),
                (2, 3, rx.text("second value")),
                ([1, 2], rx.text("third value")),
                rx.text("default value"),
            ),
            (
                'Match cases should have the same return types. Case 3 with return value `jsx(RadixThemesText,{as:"p"},"first value")` '
                "of type <class 'reflex_components_radix.themes.typography.text.Text'> is not <class 'reflex_base.vars.base.Var'>"
            ),
        ),
    ],
)
def test_match_different_return_types(cases: tuple, error_msg: str):
    """Test that an error is thrown when the return values are of different types.

    Args:
        cases: The match cases.
        error_msg: Expected error message.
    """
    with pytest.raises(MatchTypeError, match=re.escape(error_msg)):
        Match.create(MatchState.value, *cases)


@pytest.mark.parametrize(
    "match_case",
    [
        (
            (1, "red"),
            (2, 3, "blue"),
            ([1, 2], "green"),
            "black",
            "white",
        ),
        (
            (1, rx.text("first value")),
            (2, 3, rx.text("second value")),
            ([1, 2], rx.text("third value")),
            ("random", rx.text("fourth value")),
            ({"foo": "bar"}, rx.text("fifth value")),
            (MatchState.num + 1, rx.text("sixth value")),
            rx.text("default value"),
            rx.text("another default value"),
        ),
    ],
)
def test_match_multiple_default_cases(match_case):
    """Test that there is only one default case.

    Args:
        match_case: the cases to match.
    """
    with pytest.raises(
        ValueError,
        match=r"rx\.match should have tuples of cases and one default case as the last argument\.",
    ):
        Match.create(MatchState.value, *match_case)


def test_match_no_cond():
    with pytest.raises(ValueError):
        _ = Match.create(None)  # pyright: ignore [reportCallIssue]


def test_match_dict_case_compares_like_python():
    """A dict case matches a dict subject it equals, whatever its key order.

    ``rx.match`` compares JSON, which follows key order, so a subject that
    equals a dict case is swapped for that case before the comparison, as a
    set subject is. The cases themselves compile as before.
    """
    scores = Var(_js_expr="scores").to(dict[str, int])
    match_var = Match.create(scores, ({"a": 1, "b": 2}, "ab"), ("x", "x"), "other")
    assert isinstance(match_var, Var)
    assert str(match_var) == (
        "(() => { switch (JSON.stringify("
        'pyDictMatch(scores, [(() => ({ ["a"] : 1, ["b"] : 2 })), (() => "x")]))) {'
        'case JSON.stringify(({ ["a"] : 1, ["b"] : 2 })):  return ("ab");  break;'
        'case JSON.stringify("x"):  return ("x");  break;'
        'default:  return ("other");  break;};})()'
    )
    var_data = match_var._get_all_var_data()
    assert var_data is not None
    assert (
        ImportVar(tag="pyDictMatch", install=False)
        in dict(var_data.imports)["$/utils/helpers/array.js"]
    )

    match_comp = rx.match(scores, ({"b": 2, "a": 1}, rx.text("ab")), rx.text("other"))
    assert isinstance(match_comp, Component)
    match_child = match_comp.render()["children"][0]
    assert match_child["cond"] == (
        'pyDictMatch(scores, [(() => ({ ["b"] : 2, ["a"] : 1 }))])'
    )
    assert (
        ImportVar(tag="pyDictMatch", install=False)
        in match_comp._get_all_imports()["$/utils/helpers/array.js"]
    )


def test_match_without_dict_case_is_unchanged():
    """A match without a dict case keeps comparing the subject directly."""
    assert str(Match.create(Var(_js_expr="x").to(int), (1, "one"), "other")) == (
        "(() => { switch (JSON.stringify(x)) {"
        'case JSON.stringify(1):  return ("one");  break;'
        'default:  return ("other");  break;};})()'
    )


@dataclasses.dataclass
class _Point:
    a: int
    b: int


def test_match_dict_case_keeps_python_case_order_and_types():
    """Every case goes to the helper in order, so the first equal case wins.

    A dataclass case serializes like a dict but never equals one in Python, so
    it stands in as None, and a dataclass subject is compared as before.
    """
    item = Var(_js_expr="item", _var_type=Any)
    earlier = Var(_js_expr="earlier", _var_type=Any)
    assert str(
        Match.create(
            item, (earlier, "earlier"), (_Point(1, 2), "point"), ({"a": 1}, "a"), "o"
        )
    ) == (
        "(() => { switch (JSON.stringify("
        "pyDictMatch(item, [(() => earlier), (() => null), "
        '(() => ({ ["a"] : 1 }))]))) {'
        'case JSON.stringify(earlier):  return ("earlier");  break;'
        'case JSON.stringify(({ ["a"] : 1, ["b"] : 2 })):  return ("point");  break;'
        'case JSON.stringify(({ ["a"] : 1 })):  return ("a");  break;'
        'default:  return ("o");  break;};})()'
    )
    point = Var(_js_expr="point").to(_Point)
    assert str(Match.create(point, ({"a": 1, "b": 2}, "dict"), "o")) == (
        "(() => { switch (JSON.stringify(point)) {"
        'case JSON.stringify(({ ["a"] : 1, ["b"] : 2 })):  return ("dict");  break;'
        'default:  return ("o");  break;};})()'
    )


def test_match_optional_dict_case_and_subject():
    """A dict var typed as optional counts as a dict, as a subject and a case."""
    maybe = Var(_js_expr="maybe").to(ObjectVar, dict[str, int] | None)
    assert str(Match.create(maybe, (maybe, "same"), "o")) == (
        "(() => { switch (JSON.stringify(pyDictMatch(maybe, [(() => maybe)]))) {"
        'case JSON.stringify(maybe):  return ("same");  break;'
        'default:  return ("o");  break;};})()'
    )
