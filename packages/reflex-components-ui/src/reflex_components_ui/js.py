"""JavaScript written in Python, for the functions of a primitive of UI SDK.

A primitive is made of functions: ``state``, ``api``, a slot's ``attrs`` and
``press``. Written in Python, each is called once, with an `Expr` for each of
its parameters: what it returns is what the JavaScript function returns, and
the statements it makes on the way, with `const`, `do` and `if_`, come
before:

    lambda state, part: {"aria-checked": js.string(part.key == state.value)}

is ``(state, part) => ({ "aria-checked": String((part.key === state.value)) })``.

What is longer than a few lines is clearer in a JavaScript module of the app's
own, which `module` links into the app and whose exports a primitive reads.
"""

from __future__ import annotations

import dataclasses
import hashlib
import inspect
import itertools
import json
import re
import sys
from collections.abc import Callable, Iterator, Mapping
from contextlib import contextmanager
from pathlib import Path
from types import MappingProxyType
from typing import Any

from reflex_base.utils.format import format_library_name, to_camel_case
from reflex_base.utils.imports import ImportVar
from reflex_base.vars.base import Var, VarData
from reflex_base.vars.function import FunctionStringVar, FunctionVar

# The words a module's code cannot bind a name to: its reserved words, and
# the two names strict mode keeps.
_RESERVED = frozenset({
    "arguments",
    "await",
    "break",
    "case",
    "catch",
    "class",
    "const",
    "continue",
    "debugger",
    "default",
    "delete",
    "do",
    "else",
    "enum",
    "eval",
    "export",
    "extends",
    "false",
    "finally",
    "for",
    "function",
    "if",
    "implements",
    "import",
    "in",
    "instanceof",
    "interface",
    "let",
    "new",
    "null",
    "package",
    "private",
    "protected",
    "public",
    "return",
    "static",
    "super",
    "switch",
    "this",
    "throw",
    "true",
    "try",
    "typeof",
    "var",
    "void",
    "while",
    "with",
    "yield",
})


class JSError(TypeError):
    """A value or a function that cannot be written as JavaScript."""


def _binding(name: str) -> str:
    """Get the JavaScript name a parameter or a constant is bound to.

    Args:
        name: Its name in Python.

    Returns:
        The name, ending in ``$`` for a word JavaScript reserves. No Python
        name has a ``$``, so it is no other parameter's.
    """
    return f"{name}$" if name in _RESERVED else name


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
        return _expr(f"{_receiver(self)}.{to_camel_case(name)}", self)

    def __getitem__(self, key: Any) -> Expr:
        """Read a property by its name or an element by its index.

        Args:
            key: The name or the index, as written.

        Returns:
            The property.
        """
        key = to_expr(key)
        return _expr(f"{_receiver(self)}[{key!s}]", self, key)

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
            f"{_receiver(self)}({', '.join(str(value) for value in values)})",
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

    def __neg__(self) -> Expr:
        """Negate a number with ``-``.

        Returns:
            The negative, with a value that starts with a minus in parentheses,
            which would otherwise read as a decrement: ``(-(-1))``.
        """
        code = self._js_expr
        return _expr(f"(-({code}))" if code.startswith("-") else f"(-{code})", self)

    def __add__(self, other: Any) -> Expr:
        """Add with ``+``.

        Args:
            other: The other value.

        Returns:
            The sum.
        """
        return _binary(self, "+", other)

    def __radd__(self, other: Any) -> Expr:
        """Add to a value with ``+``.

        Args:
            other: The value on the left.

        Returns:
            The sum.
        """
        return _binary(other, "+", self)

    def __sub__(self, other: Any) -> Expr:
        """Subtract with ``-``.

        Args:
            other: The other value.

        Returns:
            The difference.
        """
        return _binary(self, "-", other)

    def __rsub__(self, other: Any) -> Expr:
        """Subtract from a value with ``-``.

        Args:
            other: The value on the left.

        Returns:
            The difference.
        """
        return _binary(other, "-", self)

    def __mul__(self, other: Any) -> Expr:
        """Multiply with ``*``.

        Args:
            other: The other value.

        Returns:
            The product.
        """
        return _binary(self, "*", other)

    def __rmul__(self, other: Any) -> Expr:
        """Multiply a value with ``*``.

        Args:
            other: The value on the left.

        Returns:
            The product.
        """
        return _binary(other, "*", self)

    def __truediv__(self, other: Any) -> Expr:
        """Divide with ``/``.

        Args:
            other: The other value.

        Returns:
            The quotient.
        """
        return _binary(self, "/", other)

    def __rtruediv__(self, other: Any) -> Expr:
        """Divide a value with ``/``.

        Args:
            other: The value on the left.

        Returns:
            The quotient.
        """
        return _binary(other, "/", self)

    def __mod__(self, other: Any) -> Expr:
        """Take the remainder with ``%``.

        Args:
            other: The other value.

        Returns:
            The remainder.
        """
        return _binary(self, "%", other)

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


# What a property, an index or a call would read from only in part: a
# negation, which would negate what it reads, or a number literal, whose dot
# is its decimal point.
_PARTIAL_RECEIVER = re.compile(r"!|-?[0-9]")


def _receiver(expr: Expr) -> str:
    """Write an expression that a property, an index or a call reads from.

    Args:
        expr: The expression.

    Returns:
        Its JavaScript, in parentheses when what follows would read from part
        of it: ``(1).toFixed(2)``, ``(!value).length``.
    """
    code = expr._js_expr
    return f"({code})" if _PARTIAL_RECEIVER.match(code) else code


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
    """The statements of a function or a block being written.

    Attributes:
        statements: The JavaScript of each statement.
        values: The values they are made of, for their imports.
        names: The names it declares, its function's parameters and its
            constants, as `_binding` spells them, each with the name it binds:
            the same, or one apart from a name an enclosing body binds.
    """

    statements: list[str] = dataclasses.field(default_factory=list)
    values: list[Var] = dataclasses.field(default_factory=list)
    names: dict[str, str] = dataclasses.field(default_factory=dict)

    def add(self, statement: str, *values: Var) -> None:
        """Add a statement.

        Args:
            statement: Its JavaScript.
            *values: What it is made of.
        """
        self.statements.append(statement)
        self.values.extend(values)


# The names of a block, which declares no parameters.
_NO_NAMES: Mapping[str, str] = MappingProxyType({})

# The bodies being written, innermost last.
_bodies: list[_Body] = []


@contextmanager
def _body(names: Mapping[str, str] = _NO_NAMES) -> Iterator[_Body]:
    """Collect the statements of a function or a block while it is written.

    Args:
        names: The parameters of a function, which no constant of its body
            may declare again, each with the name it binds.

    Yields:
        The body.
    """
    body = _Body(names=dict(names))
    _bodies.append(body)
    try:
        yield body
    finally:
        _bodies.pop()


def _apart(binding: str) -> str:
    """Get the name to bind a name to, apart from those the enclosing bodies bind.

    A function or a block that binds a name an enclosing one binds hides it:
    a value read from the enclosing one would read its own instead.

    Args:
        binding: The name, as `_binding` spells it.

    Returns:
        The name, or the first ``name$1``, ``name$2``... that no body binds.
    """
    taken = {name for body in _bodies for name in body.names.values()}
    if binding not in taken:
        return binding
    return next(
        name for n in itertools.count(1) if (name := f"{binding}${n}") not in taken
    )


def _current(what: str) -> _Body:
    """Get the body a statement goes into.

    Args:
        what: The statement, for the error.

    Returns:
        The innermost body being written.

    Raises:
        JSError: Outside a function being written.
    """
    if not _bodies:
        msg = f"{what}: a statement belongs to a function of a primitive."
        raise JSError(msg)
    return _bodies[-1]


def _block(fn: Callable[[], Any]) -> tuple[str, list[Var]]:
    """Write a block: the statements a function makes, then a return of its value.

    Args:
        fn: The function, without parameters. Returning None returns
            nothing, so the code after the block runs.

    Returns:
        The JavaScript of the statements, and what they are made of.
    """
    with _body() as body:
        returned = fn()
        if returned is not None:
            value = to_expr(returned)
            body.add(f"return {value!s};", value)
    return " ".join(body.statements), body.values


def function(fn: Callable[..., Any]) -> FunctionVar:
    """Write a Python function as a JavaScript arrow function.

    The function is called once, with an expression named after each of its
    parameters. What it returns is what the arrow function returns, and the
    statements it makes with `const`, `do` and `if_` come first. A function
    that returns None returns nothing.

    Args:
        fn: The function. Its parameters are positional, without ``*``.

    Returns:
        The arrow function, which an event trigger also takes as a handler:
        ``on_double_click=js.function(lambda event: js.do(...))``. A trigger
        calls it with Reflex's event data, not the DOM event: an object whose
        keys are in snake case. Read them as written, ``event["shift_key"]``:
        an attribute is read in camel case, ``event.shift_key`` as
        ``event.shiftKey``, which that object does not have.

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
    names = {
        binding: _apart(binding)
        for binding in (_binding(parameter.name) for parameter in parameters)
    }
    head = f"({', '.join(names.values())}) =>"
    with _body(names) as body:
        returned = fn(*(Expr(_js_expr=name) for name in names.values()))
        if returned is not None and not body.statements:
            value = to_expr(returned)
            return _function(f"{head} ({value!s})", value)
        if returned is not None:
            value = to_expr(returned)
            body.add(f"return {value!s};", value)
    statements = " ".join(body.statements)
    return _function(
        f"{head} {{ {statements} }}" if statements else f"{head} {{}}", *body.values
    )


def _function(code: str, *sources: Var) -> FunctionVar:
    """Make a function that carries the imports of what it is made of.

    A function is a Var of a function, so an event trigger takes it as its
    handler, as it does a function written in JavaScript: on a part, it
    can call a value `once` made for the same element.

    Args:
        code: The JavaScript of the arrow function.
        *sources: What it is made of.

    Returns:
        The function.
    """
    return FunctionStringVar.create(
        code,
        _var_data=VarData.merge(*(source._get_all_var_data() for source in sources)),
    )


def const(name: str, value: Any) -> Expr:
    """Declare a constant in the function being written, and name it.

    A value that is used more than once, such as a behaviour that ``api``
    creates and returns, is computed once:

        roving = js.const("roving", core.create_roving_focus(context, slot="star"))

    Args:
        name: The name of the constant.
        value: Its value.

    Returns:
        The constant.

    Raises:
        JSError: Outside a function being written, or for a name it
            declares already, as a constant or a parameter.
    """
    body = _current(f"js.const({name!r})")
    binding = _binding(name)
    if binding in body.names:
        msg = f"js.const({name!r}): the function declares {name} already."
        raise JSError(msg)
    body.names[binding] = bound = _apart(binding)
    value = to_expr(value)
    body.add(f"const {bound} = {value!s};", value)
    return Expr(_js_expr=bound)


def do(*expressions: Any) -> None:
    """Run expressions as statements of the function being written, in order.

    For a call whose value nothing uses, such as ``event.prevent_default()``.

    Args:
        *expressions: The expressions.
    """
    body = _current("js.do")
    for expression in expressions:
        value = to_expr(expression)
        body.add(f"{value!s};", value)


def if_(
    condition: Any,
    then: Callable[[], Any],
    otherwise: Callable[[], Any] | None = None,
) -> None:
    """Run statements of the function being written on a condition.

    Each branch is a Python function without parameters, called once: the
    statements it makes are the branch's, and a value it returns is returned
    from the function being written, as an early ``return``:

        js.if_(moved, lambda: js.do(change("value", js.number(moved.key))))

    Args:
        condition: The condition.
        then: What runs when it is truthy.
        otherwise: What runs when it is not.
    """
    body = _current("js.if_")
    condition = to_expr(condition)
    code, values = _block(then)
    statement = f"if ({condition!s}) {{ {code} }}"
    if otherwise is not None:
        other, other_values = _block(otherwise)
        statement += f" else {{ {other} }}"
        values = [*values, *other_values]
    body.add(statement, condition, *values)


# Numbers the values `once` makes, so each has a name of its own.
_ONCE = itertools.count(1)


def once(value: Any) -> Expr:
    """Make a value once for each element that renders it, as ``useState(() => value)``.

    For what a page holds on to between renders, such as a controller of
    UI SDK, or a function an element is given as its ``ref``:

        controller = js.once(rx.ui.core.entry("slider").create_slider_controller())

    Each call names a value of its own: two knobs make two controllers. The
    value belongs to the element whose props read it, made by the component
    Reflex renders that element in: read it in the props of one element,
    with the values made from it, as a root given both a controller and the
    ``ref`` that uses it. Two elements apart may each make their own.

    Args:
        value: What makes the value, evaluated the first time the element
            renders.

    Returns:
        The value, which a prop of the element, or a value that `once` makes
        after it, reads.
    """
    value = to_expr(value)
    name = f"rx_once_{next(_ONCE)}"
    return Expr(
        _js_expr=name,
        _var_data=VarData.merge(
            value._get_all_var_data(),
            VarData(
                hooks={f"const [{name}] = useState(() => ({value!s}));": None},
                imports={"react": [ImportVar(tag="useState")]},
            ),
        ),
    )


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

    An export in camel case is read in camel or snake case:
    ``rx.ui.core.create_change`` is ``createChange`` of ``@ui-sdk/core``,
    imported by the module of the primitive that uses it. The module binds
    each export to a name unique to the module it is exported by, so a
    ``default`` export, and one name two modules export, import without a
    clash.

    Attributes:
        specifier: What the module is imported by.
    """

    specifier: str

    def __getattr__(self, name: str) -> Expr:
        """Name an export of the module.

        Args:
            name: The name it is exported under, in camel or snake case.

        Returns:
            The export, with its import.

        Raises:
            AttributeError: For a private name.
        """
        if name.startswith("_"):
            raise AttributeError(name)
        tag = to_camel_case(name)
        # The version a page installs is no other module.
        digest = hashlib.sha256(format_library_name(self.specifier).encode())
        alias = f"{tag}_{digest.hexdigest()[:8]}"
        return Expr(
            _js_expr=alias,
            _var_data=VarData(
                imports={self.specifier: [ImportVar(tag=tag, alias=alias)]}
            ),
        )

    def entry(self, name: str) -> Module:
        """Name an entry point of the package, such as ``number`` of ``@ui-sdk/core``.

        Args:
            name: The entry point.

        Returns:
            Its module: ``rx.ui.core.entry("number").step_by``.
        """
        return Module(f"{self.specifier}/{name}")


def imports_of(expr: Var) -> dict[str, list[str]]:
    """Get the names a module imports for an expression, by what it imports them from.

    Args:
        expr: The expression.

    Returns:
        The names of each module, as an import of it lists them (``tag as
        alias`` for an export bound to another name), sorted, the modules
        sorted too, each by what a module imports it by: without the version
        a page installs.
    """
    data = expr._get_all_var_data()
    if data is None:
        return {}
    names: dict[str, set[str]] = {}
    for specifier, tags in data.imports:
        names.setdefault(format_library_name(specifier), set()).update(
            tag.name for tag in tags if tag.tag
        )
    return {specifier: sorted(names[specifier]) for specifier in sorted(names)}


# What the plugin writes into the web directory for the primitives: a function
# that writes each file, by its path there.
FILES: dict[str, Callable[[], str]] = {}


# What a module of an app's own may import beside it.
MODULE_FILES = frozenset((
    ".js",
    ".jsx",
    ".mjs",
    ".cjs",
    ".ts",
    ".tsx",
    ".mts",
    ".css",
    ".json",
))


def _link(path: str, stack_level: int) -> str:
    """Link a module of the app's own, and every file it may import, into the app.

    The module, and every script, style and JSON file in its directory and
    the directories under it (but ``node_modules`` and hidden ones), are
    linked as shared assets, at the same places relative to each other: the
    module's relative imports resolve.

    Args:
        path: The module, relative to the python file that names it, such as
            ``js/knob.jsx``.
        stack_level: How many frames above this function's caller that file is:
            1 when the caller is the function the app calls.

    Returns:
        The path a page or a module imports the module by.
    """
    # Reflex runs every app that renders rx.ui, but is no dependency of
    # this package.
    from reflex.assets import asset

    caller = Path(sys._getframe(stack_level + 1).f_code.co_filename).parent
    module = caller / path
    for file in sorted(module.parent.rglob("*")):
        parts = file.relative_to(module.parent).parts
        if (
            file.suffix in MODULE_FILES
            and file != module
            and not any(p == "node_modules" or p.startswith(".") for p in parts)
        ):
            asset(
                file.relative_to(caller).as_posix(),
                shared=True,
                _stack_level=stack_level + 2,
            )
    return asset(path, shared=True, _stack_level=stack_level + 2).importable_path


def module(path: str) -> Module:
    """Use functions of a JavaScript module of the app's own in a primitive.

    The module is linked into the app with every script, style and JSON file
    of its directory, so its relative imports resolve. It imports packages,
    such as ``@ui-sdk/core``, as any page does. A React component it exports
    is wrapped with its ``specifier`` as the ``library`` of an
    `rx.ui.SDKComponent`.

    Args:
        path: The module, relative to the Python file that calls this, such
            as ``"js/knob.js"``.

    Returns:
        The module, whose exports a primitive reads:
        ``rx.ui.js.module("js/knob.js").knob_api``, and whose ``specifier``
        a component it exports is imported by.
    """
    return Module(_link(path, stack_level=1))


__all__ = [
    "Expr",
    "JSError",
    "Module",
    "coalesce",
    "cond",
    "const",
    "do",
    "function",
    "if_",
    "module",
    "number",
    "once",
    "raw",
    "string",
    "to_expr",
    "to_js",
    "undefined",
]
