"""Tests for reflex_base.vars.number."""

import enum
from decimal import Decimal
from typing import Any

import pytest
from reflex_base.constants.base import Dirs
from reflex_base.utils.exceptions import VarTypeError
from reflex_base.utils.imports import ImportVar
from reflex_base.vars.base import LiteralVar, Var, VarData
from reflex_base.vars.number import LiteralNumberVar, NumberVar
from reflex_base.vars.sequence import StringVar
from wrapt import ObjectProxy


def test_exponent_parenthesizes_a_unary_base():
    """JavaScript rejects a unary expression as the base of `**` (`-2 ** 2` is a SyntaxError)."""
    x = Var(_js_expr="x").to(int)
    assert str(LiteralNumberVar.create(-2) ** 3) == "((-2) ** 3)"
    assert str(LiteralNumberVar.create(-2.5) ** x) == "((-2.5) ** x)"
    assert str((-x) ** 2) == "((-(x)) ** 2)"
    assert str(-(x**2)) == "-((x ** 2))"
    assert str(x**-1) == "(x ** -1)"
    assert str(2**-x) == "(2 ** -(x))"


def test_group_float_var_keeps_fraction_digits():
    """Grouping without a precision keeps every digit, as Python does.

    ``toLocaleString`` defaults to at most 3 fraction digits, which would
    render ``0.000123`` as ``0`` and ``1234.56789`` as ``1,234.568``. A
    significant-digit cap (rather than a fraction-digit cap) also keeps
    tiny values such as ``1e-21`` from rounding to ``0``, while large
    values such as ``13212312312.123123`` keep all their fraction digits.
    """
    x = Var(_js_expr="x").to(float)
    assert str(Var.create(f"{x:,}")) == (
        """((x)?.toLocaleString('en-US', {maximumSignificantDigits: 21})"""
        """.replaceAll(',', ","))"""
    )
    assert str(Var.create(f"{x:_}")) == (
        """((x)?.toLocaleString('en-US', {maximumSignificantDigits: 21})"""
        """.replaceAll(',', "_"))"""
    )


def test_group_negative_var_parenthesizes_the_value():
    """Grouping a negated or literal var must not negate the formatted string.

    Member access binds tighter than unary minus in JavaScript, so
    ``-(x).toLocaleString(...)`` negates the resulting string and renders
    ``NaN``, and a bare int literal (``1234.toLocaleString()``) is a
    SyntaxError. The grouping form parenthesizes the value before
    ``.toLocaleString``; the precision form (``:.2f``) passes it to
    ``pyRound`` as an argument, which needs no parentheses.
    """
    x = Var(_js_expr="x").to(float)
    assert str(Var.create(f"{-x:,}")) == (
        """((-(x))?.toLocaleString('en-US', {maximumSignificantDigits: 21})"""
        """.replaceAll(',', ","))"""
    )
    assert str(Var.create(f"{Var.create(1234):,}")) == (
        """((1234)?.toLocaleString('en-US', {maximumSignificantDigits: 21})"""
        """.replaceAll(',', ","))"""
    )
    assert str(Var.create(f"{-x:,.2f}")) == (
        """(pyRound(-(x), 2)?.toLocaleString('en-US', ((decimals) => """
        """({minimumFractionDigits: decimals, maximumFractionDigits: decimals}))(2))"""
        """.replaceAll(',', ","))"""
    )


def test_group_optional_chain_var_stays_undefined():
    """Grouping a possibly-undefined var must not throw in the browser.

    ``rows[0].balance`` on an empty list compiles to an optional chain
    that evaluates to ``undefined``. Parenthesizing the value for the
    negative/literal fix would end that chain, so ``.toLocaleString``
    would throw on ``undefined``; the call itself is optional-chained
    so the whole expression stays ``undefined``. The precision form
    (``:.2f``) gets the same result because ``pyRound`` returns ``undefined``
    for a missing value.
    """
    balance = Var(_js_expr='rows?.[0]?.["balance"]').to(float)
    assert str(Var.create(f"{balance:,}")) == (
        """((rows?.[0]?.["balance"])?.toLocaleString('en-US', """
        """{maximumSignificantDigits: 21}).replaceAll(',', ","))"""
    )
    assert str(Var.create(f"{balance:,.2f}")) == (
        """(pyRound(rows?.[0]?.["balance"], 2)?.toLocaleString('en-US', ((decimals) => """
        """({minimumFractionDigits: decimals, maximumFractionDigits: decimals}))(2))"""
        """.replaceAll(',', ","))"""
    )


def test_modulo_takes_the_sign_of_the_divisor():
    """Python's `%` takes the sign of the divisor (`-7 % 3` is 2), JavaScript's the dividend's."""
    x = Var(_js_expr="x").to(int)
    assert str(LiteralNumberVar.create(-7) % 3) == "pyMod(-7, 3)"
    assert str(x % -2.5) == "pyMod(x, -2.5, true)"
    assert str(Var(_js_expr="y").to(float) % x) == "pyMod(y, x, true)"
    modulo = 5 % x
    assert str(modulo) == "pyMod(5, x)"
    var_data = modulo._get_all_var_data()
    assert var_data is not None
    assert [
        import_var.tag for import_var in dict(var_data.imports)[f"$/{Dirs.STATE_PATH}"]
    ] == ["pyMod"]


def test_decimal_modulo_keeps_the_sign_of_the_dividend():
    """Python's Decimal `%` keeps the dividend's sign (`Decimal(-7) % 3` is -1), which plain `%` computes."""
    d = Var(_js_expr="d").to(NumberVar, Decimal)
    assert str(LiteralNumberVar.create(Decimal(-7)) % 3) == "(-7 % 3)"
    assert str(d % Var(_js_expr="x").to(int)) == "(d % x)"
    assert str(7 % d) == "(7 % d)"


def test_round_uses_python_semantics():
    """`round` rounds half to even and accepts negative digits, unlike Math.round and toFixed."""
    x = Var(_js_expr="x").to(float)
    assert str(round(x)) == "pyRound(x, 0)"
    assert str(round(x, 2)) == "pyRound(x, 2)"
    assert str(round(x, -1)) == "pyRound(x, -1)"
    assert round(x)._var_type is int
    assert round(x, 0)._var_type is float
    flag = Var(_js_expr="flag").to(bool)
    assert str(round(flag, 0)) == "pyRound(Number(flag), 0)"
    assert round(flag, 0)._var_type is int
    rounded = round(x)
    var_data = rounded._get_all_var_data()
    assert var_data is not None
    assert [
        import_var.tag for import_var in dict(var_data.imports)[f"$/{Dirs.STATE_PATH}"]
    ] == ["pyRound"]


@pytest.mark.parametrize(
    ("spec", "decimals", "separator"),
    [(".0f", 0, ""), (".2f", 2, ""), (",.2f", 2, ","), ("_.1f", 1, "_")],
)
def test_decimal_format_rounds_like_python(spec: str, decimals: int, separator: str):
    """A decimal format rounds with pyRound, as toLocaleString shows 0.125 as 0.13, not 0.12."""
    options = (
        "((decimals) => ({minimumFractionDigits: decimals, "
        f"maximumFractionDigits: decimals}}))({decimals})"
    )
    x = Var(_js_expr="x").to(float)
    for value, js in ((x, "x"), (-x, "-(x)")):
        formatted = Var.create(f"{value:{spec}}")
        assert str(formatted) == (
            f"(pyRound({js}, {decimals})?.toLocaleString('en-US', {options})"
            f""".replaceAll(',', "{separator}"))"""
        )
        var_data = formatted._get_all_var_data()
        assert var_data is not None
        assert [
            import_var.tag
            for import_var in dict(var_data.imports)[f"$/{Dirs.STATE_PATH}"]
        ] == ["pyRound"]


class _Priority(int, enum.Enum):
    LOW = 1
    NEGATIVE = -2


class _Rate(float, enum.Enum):
    HALF = 0.5


class _Shifted(int):
    @property
    def real(self) -> int:
        return 99


class _Price(Decimal, enum.Enum):
    BASE = "1.10"


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        (_Priority.LOW, "1"),
        (_Priority.NEGATIVE, "-2"),
        (_Rate.HALF, "0.5"),
        (_Price.BASE, "1.10"),
        (_Shifted(3), "3"),
        ([_Priority.LOW], "[1]"),
        ({_Priority.LOW: _Rate.HALF}, "({ [1] : 0.5 })"),
    ],
)
def test_numeric_enum_member_renders_as_its_number(value: object, expected: str):
    """The name of a member of `class Priority(int, Enum)` is not defined in the browser."""
    assert str(LiteralVar.create(value)) == expected


@pytest.mark.parametrize(
    ("value", "expected"), [(1, "1"), (0.5, "0.5"), (Decimal("1.10"), "1.10")]
)
def test_proxied_numeric_literal(value: object, expected: str):
    """Numeric proxies render like the underlying number."""
    assert str(LiteralVar.create(ObjectProxy(value))) == expected


def test_numeric_literal_ignores_overridden_class():
    """Formatting a number should use its native type without reading __class__."""

    class Number(int):
        @property
        def __class__(self) -> type:
            raise AssertionError

    assert str(LiteralNumberVar.create(Number(3))) == "3"


@pytest.mark.parametrize(
    ("lhs", "rhs", "expected"),
    [
        (
            Var(_js_expr="n").to(int),
            "ab",
            '"ab".repeat(Math.max(0, n))',
        ),
        (
            "ab",
            Var(_js_expr="n").to(int),
            '"ab".repeat(Math.max(0, n))',
        ),
        (
            Var(_js_expr="n").to(int),
            Var(_js_expr="s").to(str),
            "s.repeat(Math.max(0, n))",
        ),
        (
            Var(_js_expr="n").to(int),
            Var(_js_expr="maybe", _var_type=str | None).guess_type(),
            '(maybe ?? "").repeat(Math.max(0, n))',
        ),
        (
            Var(_js_expr="flag").to(bool),
            "ab",
            '"ab".repeat(Math.max(0, flag))',
        ),
        (
            "ab",
            Var(_js_expr="flag").to(bool),
            '"ab".repeat(Math.max(0, flag))',
        ),
        (
            Var(_js_expr="flag").to(bool),
            Var(_js_expr="s").to(str),
            "s.repeat(Math.max(0, flag))",
        ),
        (
            LiteralNumberVar.create(3),
            "ab",
            '"ab".repeat(Math.max(0, 3))',
        ),
        (
            "ab",
            LiteralNumberVar.create(3),
            '"ab".repeat(Math.max(0, 3))',
        ),
    ],
)
def test_number_var_string_repetition(lhs: Any, rhs: Any, expected: str):
    """Multiplying an integer or boolean NumberVar with a string repeats the string.

    Args:
        lhs: The left operand.
        rhs: The right operand.
        expected: The compiled JavaScript expression.
    """
    result = lhs * rhs
    assert isinstance(result, StringVar)
    assert result._var_type is str
    assert str(result) == expected


def test_number_var_fstring_repetition():
    """Multiplying a NumberVar with an f-string containing a Var preserves VarData."""
    n_data = VarData(imports={"mod_n": [ImportVar(tag="n")]})
    s_data = VarData(imports={"mod_s": [ImportVar(tag="s")]})
    n = Var(_js_expr="n", _var_data=n_data).to(int)
    s = Var(_js_expr="s", _var_data=s_data).to(str)
    fstr = f"{s}!"

    for result in (n * fstr, fstr * n):
        assert isinstance(result, StringVar)
        assert result._var_type is str
        assert str(result) == '(s+"!").repeat(Math.max(0, n))'
        var_data = result._get_all_var_data()
        assert var_data is not None
        assert dict(var_data.imports) == {
            "mod_s": (ImportVar(tag="s"),),
            "mod_n": (ImportVar(tag="n"),),
        }


@pytest.mark.parametrize(
    ("lhs", "rhs", "expected_message"),
    [
        (
            Var(_js_expr="x").to(float),
            "ab",
            "Unsupported Operand type(s) for *: NumberCastedVar, LiteralStringVar",
        ),
        (
            "ab",
            Var(_js_expr="x").to(float),
            "Unsupported Operand type(s) for *: LiteralStringVar, NumberCastedVar",
        ),
        (
            Var(_js_expr="x").to(float),
            Var(_js_expr="s").to(str),
            "Unsupported Operand type(s) for *: NumberCastedVar, StringCastedVar",
        ),
        (
            LiteralNumberVar.create(2.5),
            "ab",
            "Unsupported Operand type(s) for *: LiteralNumberVar, LiteralStringVar",
        ),
        (
            "ab",
            LiteralNumberVar.create(2.5),
            "Unsupported Operand type(s) for *: LiteralStringVar, LiteralNumberVar",
        ),
    ],
)
def test_float_var_string_repetition_raises(lhs: Any, rhs: Any, expected_message: str):
    """Multiplying a float NumberVar with a string raises VarTypeError.

    Args:
        lhs: The left operand.
        rhs: The right operand.
        expected_message: The exact VarTypeError message.
    """
    with pytest.raises(VarTypeError) as exc_info:
        _ = lhs * rhs
    assert str(exc_info.value) == expected_message
