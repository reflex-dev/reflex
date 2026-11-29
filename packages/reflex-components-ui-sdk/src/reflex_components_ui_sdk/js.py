"""JavaScript expressions written in Python, for the functions of a primitive.

A primitive of UI SDK is made of functions: ``state``, ``api``, a slot's
``attrs`` and ``press``. Written in Python, each is a function that is called
once, with an `Expr` for each of its parameters, and whatever it returns is
the body of the JavaScript function:

    lambda state, part: {"aria-checked": js.string(part.key == state.value)}

is ``(state, part) => ({ "aria-checked": String((part.key === state.value)) })``.
"""

from __future__ import annotations

import dataclasses
import inspect
import json
import operator
from collections.abc import Callable, Iterator, Mapping
from contextlib import contextmanager
from typing import Any

from reflex_base.utils.format import to_camel_case
from reflex_base.utils.imports import ImportVar
from reflex_base.vars.base import Var, VarData


class JSError(TypeError):
    """A value or a function that cannot be written as JavaScript."""


@dataclasses.dataclass(eq=False, frozen=True)
class Expr(Var):
    """A JavaScript expression, built by reading, calling and comparing it.

    An attribute in snake case is read in camel case, as Reflex writes props:
    ``options.default_value`` is ``options.defaultValue``. A name that is a
    method of a Var, such as ``to``, is read with ``expr["to"]``.
    """

    def __getattr__(self, name: str) -> Expr:
        """Read a property.

        Args:
            name: The name of the property, in snake or camel case.

        Returns:
            The property.

        Raises:
            AttributeError: For a private name, which no expression has.
        """
        if name.startswith("_"):
            raise AttributeError(name)
        return _expr(f"{self._js_expr}.{to_camel_case(name)}", self)

    def __getitem__(self, key: Any) -> Expr:
        """Read a property by its name or an element by its index.

        Args:
            key: The name or the index, as written.

        Returns:
            The property.
        """
        key = to_expr(key)
        return _expr(f"{self._js_expr}[{key!s}]", self, key)

    def __call__(self, *args: Any, **options: Any) -> Expr:
        """Call the expression as a function.

        Args:
            *args: The arguments.
            **options: The properties of one more argument, an object, under
                their camel case names: ``change("value", 3, reason="press")``
                is ``change("value", 3, { reason: "press" })``.

        Returns:
            The call.
        """
        values = [to_expr(value) for value in ([*args, options] if options else args)]
        return _expr(
            f"{self._js_expr}({', '.join(str(value) for value in values)})",
            self,
            *values,
        )

    def __eq__(self, other: Any) -> Expr:  # pyright: ignore[reportIncompatibleMethodOverride]
        """Compare with ``===``.

        Args:
            other: The other value.

        Returns:
            The comparison.
        """
        return _binary(self, "===", other)

    def __ne__(self, other: Any) -> Expr:  # pyright: ignore[reportIncompatibleMethodOverride]
        """Compare with ``!==``.

        Args:
            other: The other value.

        Returns:
            The comparison.
        """
        return _binary(self, "!==", other)

    def __lt__(self, other: Any) -> Expr:
        """Compare with ``<``.

        Args:
            other: The other value.

        Returns:
            The comparison.
        """
        return _binary(self, "<", other)

    def __le__(self, other: Any) -> Expr:
        """Compare with ``<=``.

        Args:
            other: The other value.

        Returns:
            The comparison.
        """
        return _binary(self, "<=", other)

    def __gt__(self, other: Any) -> Expr:
        """Compare with ``>``.

        Args:
            other: The other value.

        Returns:
            The comparison.
        """
        return _binary(self, ">", other)

    def __ge__(self, other: Any) -> Expr:
        """Compare with ``>=``.

        Args:
            other: The other value.

        Returns:
            The comparison.
        """
        return _binary(self, ">=", other)

    def __and__(self, other: Any) -> Expr:
        """Join with ``&&``.

        Args:
            other: The other value.

        Returns:
            The conjunction.
        """
        return _binary(self, "&&", other)

    def __or__(self, other: Any) -> Expr:
        """Join with ``||``.

        Args:
            other: The other value.

        Returns:
            The disjunction.
        """
        return _binary(self, "||", other)

    def __invert__(self) -> Expr:
        """Negate with ``!``.

        Returns:
            The negation.
        """
        return _expr(f"!{self._js_expr}", self)

    def __add__(self, other: Any) -> Expr:
        """Add with ``+``.

        Args:
            other: The other value.

        Returns:
            The sum.
        """
        return _binary(self, "+", other)

    def __sub__(self, other: Any) -> Expr:
        """Subtract with ``-``.

        Args:
            other: The other value.

        Returns:
            The difference.
        """
        return _binary(self, "-", other)

    def __hash__(self) -> int:
        """Hash the expression by its code.

        Returns:
            The hash.
        """
        return hash(self._js_expr)


# Written as `undefined`, which leaves an attribute off an element.
undefined = Expr(_js_expr="undefined")


def _expr(code: str, *sources: Var) -> Expr:
    """Make an expression that carries the imports of its sources.

    Args:
        code: The JavaScript.
        *sources: The expressions it is made of.

    Returns:
        The expression.
    """
    return Expr(
        _js_expr=code,
        _var_data=VarData.merge(*(source._get_all_var_data() for source in sources)),
    )


def _binary(left: Any, operator: str, right: Any) -> Expr:
    """Join two values with an operator.

    Args:
        left: The value on the left.
        operator: The operator.
        right: The value on the right.

    Returns:
        The expression, in parentheses.
    """
    left, right = to_expr(left), to_expr(right)
    return _expr(f"({left!s} {operator} {right!s})", left, right)


def _key(key: str) -> str:
    """Write the key of a property: in camel case when it is in snake case.

    Args:
        key: The key. One with a hyphen, such as ``"aria-checked"``, is
            written as it is.

    Returns:
        The key, quoted unless it is an identifier.
    """
    key = to_camel_case(key, treat_hyphens_as_underscores=False)
    return key if key.isidentifier() else json.dumps(key)


def to_expr(value: Any) -> Var:
    """Make a Python value a JavaScript expression.

    Args:
        value: An expression or another Var; a function, written as an arrow
            function; a mapping, an object whose keys in snake case are in
            camel case; a list or tuple; a string, a number, a boolean or
            None (``null``).

    Returns:
        The expression, with the imports of the expressions inside it.

    Raises:
        JSError: For a value of another type.
    """
    if isinstance(value, Var):
        return value
    if value is None or isinstance(value, (bool, str, int, float)):
        return Expr(_js_expr=json.dumps(value))
    if isinstance(value, Mapping):
        entries = {_key(key): to_expr(item) for key, item in value.items()}
        code = ", ".join(f"{key}: {item!s}" for key, item in entries.items())
        return _expr(f"{{ {code} }}" if code else "{}", *entries.values())
    if isinstance(value, (list, tuple)):
        items = [to_expr(item) for item in value]
        return _expr(f"[{', '.join(str(item) for item in items)}]", *items)
    if callable(value):
        return function(value)
    msg = f"Cannot write {type(value).__name__} {value!r} as JavaScript."
    raise JSError(msg)


def to_js(value: Any) -> str:
    """Write a Python value as JavaScript.

    Args:
        value: The value, as `to_expr` takes it.

    Returns:
        The JavaScript.
    """
    return str(to_expr(value))


@dataclasses.dataclass
class _Body:
    """The statements of a function being written.

    Attributes:
        statements: The JavaScript of each statement.
        values: The values they declare, for their imports.
    """

    statements: list[str] = dataclasses.field(default_factory=list)
    values: list[Var] = dataclasses.field(default_factory=list)


# The bodies of the functions being written, innermost last.
_bodies: list[_Body] = []


@contextmanager
def _body() -> Iterator[_Body]:
    """Collect the statements of a function while it is written.

    Yields:
        The body.
    """
    body = _Body()
    _bodies.append(body)
    try:
        yield body
    finally:
        _bodies.pop()


def function(fn: Callable[..., Any]) -> Expr:
    """Write a Python function as a JavaScript arrow function.

    The function is called once, with an expression named after each of its
    parameters. What it returns is the body; a `const` it declares on the way
    is a statement before it.

    Args:
        fn: The function. Its parameters are positional, without ``*``.

    Returns:
        The arrow function.

    Raises:
        JSError: If a parameter is variadic or keyword-only.
    """
    parameters = list(inspect.signature(fn).parameters.values())
    for parameter in parameters:
        if parameter.kind not in (
            parameter.POSITIONAL_ONLY,
            parameter.POSITIONAL_OR_KEYWORD,
        ):
            msg = (
                f"{getattr(fn, '__qualname__', fn)}: parameter {parameter.name} "
                "must be positional: a JavaScript function takes its arguments "
                "in order."
            )
            raise JSError(msg)
    names = [parameter.name for parameter in parameters]
    with _body() as body:
        returned = to_expr(fn(*(Expr(_js_expr=name) for name in names)))
    head = f"({', '.join(names)}) =>"
    if not body.statements:
        return _expr(f"{head} ({returned!s})", returned)
    return _expr(
        f"{head} {{ {' '.join(body.statements)} return {returned!s}; }}",
        returned,
        *body.values,
    )


def const(name: str, value: Any) -> Expr:
    """Declare a constant in the function being written, and name it.

    A value that is used more than once, such as a behaviour that ``api``
    creates and returns, is computed once:

        roving = js.const("roving", core.createRovingFocus(context, slot="star"))

    Args:
        name: The name of the constant.
        value: Its value.

    Returns:
        The constant.

    Raises:
        JSError: Outside a function being written, or for a name declared
            twice in it.
    """
    if not _bodies:
        msg = f"js.const({name!r}): a constant belongs to a function of a primitive."
        raise JSError(msg)
    body = _bodies[-1]
    declaration = f"const {name} ="
    if any(statement.startswith(declaration) for statement in body.statements):
        msg = f"js.const({name!r}): the function declares {name} already."
        raise JSError(msg)
    value = to_expr(value)
    body.statements.append(f"{declaration} {value!s};")
    body.values.append(value)
    return Expr(_js_expr=name)


def cond(condition: Any, then: Any, otherwise: Any = undefined) -> Expr:
    """Choose between two values.

    Args:
        condition: The condition.
        then: The value when it is truthy.
        otherwise: The value when it is not, by default ``undefined``.

    Returns:
        ``(condition ? then : otherwise)``.
    """
    condition, then, otherwise = to_expr(condition), to_expr(then), to_expr(otherwise)
    return _expr(
        f"({condition!s} ? {then!s} : {otherwise!s})", condition, then, otherwise
    )


def coalesce(*values: Any) -> Expr:
    """Take the first value that is neither null nor undefined.

    Args:
        *values: The values, in order.

    Returns:
        ``(a ?? b ?? c)``.
    """
    exprs = [to_expr(value) for value in values]
    return _expr(f"({' ?? '.join(str(expr) for expr in exprs)})", *exprs)


def number(value: Any) -> Expr:
    """Convert a value to a number, as a slot's string prop to the value it is.

    Args:
        value: The value.

    Returns:
        ``Number(value)``.
    """
    value = to_expr(value)
    return _expr(f"Number({value!s})", value)


def string(value: Any) -> Expr:
    """Convert a value to a string, as a boolean to an ARIA state.

    Args:
        value: The value.

    Returns:
        ``String(value)``.
    """
    value = to_expr(value)
    return _expr(f"String({value!s})", value)


def raw(code: str) -> Expr:
    """Write JavaScript as it is, for what the expressions cannot say.

    Args:
        code: A JavaScript expression.

    Returns:
        The expression.
    """
    return Expr(_js_expr=code)


@dataclasses.dataclass(frozen=True)
class Module:
    """A JavaScript module, whose exports are read as attributes.

    ``Module("@ui-sdk/core").createChange`` is the function, imported by the
    module of the primitive that uses it.

    Attributes:
        specifier: What the module is imported by.
    """

    specifier: str

    def __getattr__(self, name: str) -> Expr:
        """Name an export of the module.

        Args:
            name: The name it is exported under, as written.

        Returns:
            The export, with its import.

        Raises:
            AttributeError: For a private name.
        """
        if name.startswith("_"):
            raise AttributeError(name)
        return Expr(
            _js_expr=name,
            _var_data=VarData(imports={self.specifier: [ImportVar(tag=name)]}),
        )


def imports_of(expr: Var) -> dict[str, list[str]]:
    """Get the names a module imports for an expression, by what it imports them from.

    Args:
        expr: The expression.

    Returns:
        The names of each module, sorted, the modules sorted too.
    """
    data = expr._get_all_var_data()
    if data is None:
        return {}
    return {
        specifier: sorted({tag.tag for tag in tags if tag.tag})
        for specifier, tags in sorted(data.imports, key=operator.itemgetter(0))
    }
