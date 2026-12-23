"""Tests for reflex_base.vars.number."""

from decimal import Decimal

import pytest
from reflex_base.constants.base import Dirs
from reflex_base.vars.base import Var
from reflex_base.vars.number import LiteralNumberVar, NumberVar


def test_exponent_parenthesizes_a_unary_base():
    """JavaScript rejects a unary expression as the base of `**` (`-2 ** 2` is a SyntaxError)."""
    x = Var(_js_expr="x").to(int)
    assert str(LiteralNumberVar.create(-2) ** 3) == "((-2) ** 3)"
    assert str(LiteralNumberVar.create(-2.5) ** x) == "((-2.5) ** x)"
    assert str((-x) ** 2) == "((-(x)) ** 2)"
    assert str(-(x**2)) == "-((x ** 2))"
    assert str(x**-1) == "(x ** -1)"
    assert str(2**-x) == "(2 ** -(x))"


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
