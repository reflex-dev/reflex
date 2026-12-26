"""Tests for reflex_base.vars.number."""

import enum
from decimal import Decimal

import pytest
from reflex_base.constants.base import Dirs
from reflex_base.vars.base import LiteralVar, Var
from reflex_base.vars.number import LiteralNumberVar, NumberVar
from wrapt import ObjectProxy

# toLocaleString spells Infinity and NaN differently from Python's float format.
_FLOAT_NON_FINITE = """.replace("\\u221e", "inf").replace("NaN", "nan")"""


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
        f""".replaceAll(',', ","){_FLOAT_NON_FINITE})"""
    )
    assert str(Var.create(f"{x:_}")) == (
        """((x)?.toLocaleString('en-US', {maximumSignificantDigits: 21})"""
        f""".replaceAll(',', "_"){_FLOAT_NON_FINITE})"""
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
        f""".replaceAll(',', ","){_FLOAT_NON_FINITE})"""
    )
    assert str(Var.create(f"{Var.create(1234):,}")) == (
        """((1234)?.toLocaleString('en-US', {maximumSignificantDigits: 21})"""
        """.replaceAll(',', ","))"""
    )
    assert str(Var.create(f"{-x:,.2f}")) == (
        """(pyRound(-(x), 2)?.toLocaleString('en-US', ((decimals) => """
        """({minimumFractionDigits: decimals, maximumFractionDigits: decimals}))(2))"""
        f""".replaceAll(',', ","){_FLOAT_NON_FINITE})"""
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
        f"""{{maximumSignificantDigits: 21}}).replaceAll(',', ","){_FLOAT_NON_FINITE})"""
    )
    assert str(Var.create(f"{balance:,.2f}")) == (
        """(pyRound(rows?.[0]?.["balance"], 2)?.toLocaleString('en-US', ((decimals) => """
        """({minimumFractionDigits: decimals, maximumFractionDigits: decimals}))(2))"""
        f""".replaceAll(',', ","){_FLOAT_NON_FINITE})"""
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
            f""".replaceAll(',', "{separator}"){_FLOAT_NON_FINITE})"""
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


_FIXED_2 = (
    "((decimals) => ({minimumFractionDigits: decimals, "
    "maximumFractionDigits: decimals}))(2)"
)


@pytest.mark.parametrize(
    ("var_type", "replacements"),
    [
        (float, _FLOAT_NON_FINITE),
        (float | None, _FLOAT_NON_FINITE),
        (int | float, _FLOAT_NON_FINITE),
        (Decimal | float, _FLOAT_NON_FINITE),
        (Decimal, """.replace("\\u221e", "Infinity")"""),
        (Decimal | int, """.replace("\\u221e", "Infinity")"""),
        (Decimal | int | None, """.replace("\\u221e", "Infinity")"""),
        (int, ""),
        (int | None, ""),
        (bool, ""),
    ],
)
def test_number_format_spells_non_finite_values_like_python(
    var_type: type, replacements: str
):
    """A number format shows inf, -inf and nan as Python's format does.

    toLocaleString renders Infinity as ``∞`` and NaN as ``NaN``, where Python's
    format gives ``inf`` and ``nan`` for a float and ``Infinity`` and ``NaN``
    for a Decimal. An int is never infinite, so its format is left as is, and
    a union of ints and Decimals is formatted as a Decimal.
    """
    x = Var(_js_expr="x").to(NumberVar, var_type)
    assert str(Var.create(f"{x:,}")) == (
        """((x)?.toLocaleString('en-US', {maximumSignificantDigits: 21})"""
        f""".replaceAll(',', ","){replacements})"""
    )
    assert str(Var.create(f"{x:_.2f}")) == (
        f"(pyRound(x, 2)?.toLocaleString('en-US', {_FIXED_2})"
        f""".replaceAll(',', "_"){replacements})"""
    )
