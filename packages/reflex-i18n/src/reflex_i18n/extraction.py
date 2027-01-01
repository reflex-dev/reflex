"""The calls whose literal arguments ``reflex i18n extract`` collects, beyond gettext.

``rx.t`` and the :class:`ExtractKeyword` an app lists as
``I18nPlugin(extract_keywords=[...])`` are matched by the full dotted name a
call resolves to through its module's imports, so a function of the same name
from elsewhere is left alone.
"""

from __future__ import annotations

import ast
import dataclasses
from collections.abc import Iterator, Sequence
from pathlib import Path

# An argument of a call: its position (from 0), its keyword, or both as
# (position, keyword) for a parameter a call may pass either way.
Argument = int | str | tuple[int, str]

# A matched call's message as Babel extraction methods report one: line,
# keyword, messages, comments.
KeywordResult = tuple[int, str, tuple[str, ...], list[str]]

# The Babel keywords matched messages are reported under, names no real call
# has. The context variant passes the context first, as pgettext does.
MESSAGE_KEYWORD = "extract-keyword"
CONTEXT_KEYWORD = "extract-keyword(context)"


def _parse_argument(argument: Argument, keyword: str) -> tuple[int | None, str | None]:
    """Split an argument into its position and its keyword.

    Args:
        argument: The argument as an :class:`ExtractKeyword` names it.
        keyword: The name of the keyword naming it, for the error message.

    Returns:
        The position, or None if a call passes it by keyword only, and the
        keyword, or None if a call passes it by position only.

    Raises:
        TypeError: If the argument is none of the accepted forms.
        ValueError: If its position is negative or its keyword no identifier.
    """
    parsed: tuple[int | None, str | None] | None
    match argument:
        case bool():
            parsed = None
        case int():
            parsed = argument, None
        case str():
            parsed = None, argument
        case tuple((int() as position, str() as name)) if not isinstance(
            position, bool
        ):
            parsed = position, name
        case _:
            parsed = None
    if parsed is None:
        msg = (
            f"ExtractKeyword {keyword!r} names an argument by its position, its "
            f"keyword, or both as (position, keyword); got {argument!r}."
        )
        raise TypeError(msg)
    position, name = parsed
    if (position is not None and position < 0) or (
        name is not None and not name.isidentifier()
    ):
        msg = (
            f"ExtractKeyword {keyword!r} names an argument by a position from 0 "
            f"or a keyword that is an identifier; got {argument!r}."
        )
        raise ValueError(msg)
    return position, name


@dataclasses.dataclass(frozen=True)
class ExtractKeyword:
    """A function or class whose literal string arguments are messages.

    ``reflex i18n extract`` collects them as it does the text of ``N_``, so
    its calls need no marker. Only string literals are collected, implicitly
    concatenated ones too; any other argument is left out.
    """

    # The function's or class's full dotted name: the module defining it and
    # its name there, e.g. "my_app.help.blocks.instruction".
    name: str
    _: dataclasses.KW_ONLY
    # The arguments holding one message each.
    messages: Sequence[Argument] = ()
    # Every positional argument from this position on holds a message, as for
    # a ``*texts`` parameter.
    messages_from: int | None = None
    # The argument holding the plural of the one message.
    plural: Argument | None = None
    # The argument holding the context (msgctxt) of the call's messages.
    context: Argument | None = None

    def __post_init__(self):
        """Validate the keyword.

        Raises:
            TypeError: If ``messages`` is a string, ``messages_from`` no
                integer, or an argument none of the accepted forms.
            ValueError: If the name is not a full dotted name, no argument
                holds a message, a plural goes with other than one message, or
                an argument is named twice.
        """
        parts = self.name.split(".")
        if len(parts) < 2 or not all(part.isidentifier() for part in parts):
            msg = (
                "ExtractKeyword.name must be the full dotted name of a function "
                f"or class, e.g. 'my_app.blocks.instruction'; got {self.name!r}."
            )
            raise ValueError(msg)
        if isinstance(self.messages, str):
            msg = (
                f"ExtractKeyword {self.name!r}: messages is a sequence of "
                f"arguments; got the string {self.messages!r}."
            )
            raise TypeError(msg)
        object.__setattr__(self, "messages", tuple(self.messages))
        start = self.messages_from
        if start is not None and (
            not isinstance(start, int) or isinstance(start, bool)
        ):
            msg = (
                f"ExtractKeyword {self.name!r}: messages_from is a position; "
                f"got {start!r}."
            )
            raise TypeError(msg)
        if start is not None and start < 0:
            msg = (
                f"ExtractKeyword {self.name!r}: messages_from is a position "
                f"from 0; got {start}."
            )
            raise ValueError(msg)
        if not self.messages and start is None:
            msg = (
                f"ExtractKeyword {self.name!r} names no argument holding a "
                "message: give messages or messages_from."
            )
            raise ValueError(msg)
        if self.plural is not None and (len(self.messages) != 1 or start is not None):
            msg = (
                f"ExtractKeyword {self.name!r}: a plural goes with exactly one "
                "message argument and no messages_from."
            )
            raise ValueError(msg)
        parsed = [
            _parse_argument(argument, self.name)
            for argument in (*self.messages, self.plural, self.context)
            if argument is not None
        ]
        positions = [position for position, _ in parsed if position is not None]
        names = [name for _, name in parsed if name is not None]
        if (
            len(set(positions)) != len(positions)
            or len(set(names)) != len(names)
            or (start is not None and any(position >= start for position in positions))
        ):
            msg = (
                f"ExtractKeyword {self.name!r} names an argument twice: its "
                "messages, plural and context are different arguments, and "
                "those given by position come before messages_from."
            )
            raise ValueError(msg)


# rx.t under every module that exposes it.
BUILTIN_KEYWORDS = tuple(
    ExtractKeyword(name, messages=[0], plural="plural", context="context")
    for name in ("reflex.t", "reflex.i18n.t", "reflex_i18n.t", "reflex_i18n.vars.t")
)


def _dotted_name(node: ast.expr) -> str | None:
    """The dotted name a call target spells, e.g. ``rx.i18n.t``.

    Args:
        node: The call's ``func`` expression.

    Returns:
        The dotted name, or None if it is not a plain (attribute) name.
    """
    parts: list[str] = []
    while isinstance(node, ast.Attribute):
        parts.append(node.attr)
        node = node.value
    if not isinstance(node, ast.Name):
        return None
    parts.append(node.id)
    return ".".join(reversed(parts))


def _string_literal(node: ast.expr) -> str | None:
    """The value of a string literal.

    Args:
        node: The expression.

    Returns:
        The string, or None if the expression is not a string literal.
    """
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value
    return None


def _positional(call: ast.Call) -> list[ast.expr]:
    """A call's positional arguments whose position is known.

    Args:
        call: The call.

    Returns:
        Its positional arguments up to the first unpacked one (``*rest``).
    """
    for index, node in enumerate(call.args):
        if isinstance(node, ast.Starred):
            return call.args[:index]
    return call.args


def _argument(call: ast.Call, argument: Argument, keyword: str) -> ast.expr | None:
    """The expression a call passes for an argument.

    Args:
        call: The call.
        argument: The argument, as an :class:`ExtractKeyword` names it.
        keyword: The name of that keyword.

    Returns:
        The expression, or None if the call does not pass the argument.
    """
    position, name = _parse_argument(argument, keyword)
    for passed in call.keywords:
        if name is not None and passed.arg == name:
            return passed.value
    positional = _positional(call)
    if position is not None and position < len(positional):
        return positional[position]
    return None


def _call_messages(
    call: ast.Call, keyword: ExtractKeyword
) -> list[tuple[ast.expr, tuple[str, ...], str | None]]:
    """The literal messages a call of an extraction keyword passes.

    Args:
        call: The call.
        keyword: The keyword its target resolved to.

    Returns:
        Each non-empty message's expression, its forms (singular, plural) and
        its context; none if the call passes a computed plural or context,
        which cannot be extracted reliably.
    """
    options: dict[str, str | None] = {}
    for option, argument in (("plural", keyword.plural), ("context", keyword.context)):
        node = None if argument is None else _argument(call, argument, keyword.name)
        if node is None:
            continue
        if (value := _string_literal(node)) is None:
            return []
        options[option] = value
    plural, context = options.get("plural"), options.get("context")
    nodes = [
        node
        for argument in keyword.messages
        if (node := _argument(call, argument, keyword.name)) is not None
    ]
    if keyword.messages_from is not None:
        nodes += _positional(call)[keyword.messages_from :]
    # An empty string is no message but the absence of one, e.g. a step
    # without a title.
    return [
        (node, (message,) if plural is None else (message, plural), context or None)
        for node in nodes
        if (message := _string_literal(node))
    ]


def _import_base(
    node: ast.ImportFrom, module: str | None, is_package: bool
) -> str | None:
    """The module a ``from ... import`` statement imports from.

    Args:
        node: The statement.
        module: The dotted name of the module holding it, if known.
        is_package: Whether that module is a package's ``__init__``.

    Returns:
        The absolute dotted name, or None for a relative import that cannot
        be resolved.
    """
    if not node.level:
        return node.module
    if module is None:
        return None
    parts = module.split(".") if is_package else module.split(".")[:-1]
    if node.level - 1 >= len(parts):
        return None
    base = ".".join(parts[: len(parts) - node.level + 1])
    return f"{base}.{node.module}" if node.module else base


def _import_bindings(
    node: ast.Import | ast.ImportFrom, module: str | None, is_package: bool
) -> Iterator[tuple[str, str]]:
    """The names an import statement binds.

    Args:
        node: The statement.
        module: The dotted name of the module holding it, if known.
        is_package: Whether that module is a package's ``__init__``.

    Yields:
        Each bound name and the full dotted name it stands for.
    """
    if isinstance(node, ast.Import):
        for alias in node.names:
            # `import a.b as x` binds the submodule; `import a.b` binds `a`.
            top = alias.name.partition(".")[0]
            yield (alias.asname, alias.name) if alias.asname else (top, top)
        return
    base = _import_base(node, module, is_package)
    if base is None:
        return
    for alias in node.names:
        if alias.name != "*":
            yield alias.asname or alias.name, f"{base}.{alias.name}"


_COMPREHENSIONS = (ast.ListComp, ast.SetComp, ast.DictComp, ast.GeneratorExp)
_FUNCTIONS = (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda)
_NESTED_SCOPES = (*_FUNCTIONS, ast.ClassDef, *_COMPREHENSIONS)


def _arguments(args: ast.arguments) -> list[ast.arg]:
    """Every parameter of a function or lambda.

    Args:
        args: Its arguments node.

    Returns:
        The positional-only, positional, keyword-only and variadic parameters.
    """
    variadic = [arg for arg in (args.vararg, args.kwarg) if arg is not None]
    return [*args.posonlyargs, *args.args, *args.kwonlyargs, *variadic]


def _enclosing_parts(node: ast.AST) -> list[ast.AST]:
    """The parts of a nested scope's node its enclosing scope evaluates.

    Args:
        node: A function, lambda, class or comprehension.

    Returns:
        Its decorators, type parameters, base classes, default values and
        annotations, or a comprehension's first iterable.
    """
    if isinstance(node, _COMPREHENSIONS):
        return [node.generators[0].iter]
    parts: list[ast.AST] = []
    if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
        # type_params exists from Python 3.12 on.
        parts += [*node.decorator_list, *getattr(node, "type_params", ())]
    if isinstance(node, ast.ClassDef):
        parts += [*node.bases, *node.keywords]
    if isinstance(node, _FUNCTIONS):
        args = node.args
        parts += [*args.defaults, *(value for value in args.kw_defaults if value)]
        parts += [arg.annotation for arg in _arguments(args) if arg.annotation]
    if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.returns:
        parts.append(node.returns)
    return parts


def _own_parts(node: ast.AST) -> list[ast.AST]:
    """The parts of a scope's node it evaluates itself.

    Args:
        node: A module, function, lambda, class or comprehension.

    Returns:
        Its body, or a comprehension's targets, conditions, further iterables
        and elements.
    """
    if isinstance(node, _COMPREHENSIONS):
        parts: list[ast.AST] = []
        for index, generator in enumerate(node.generators):
            parts += [generator.target, *generator.ifs]
            if index:
                parts.append(generator.iter)
        if isinstance(node, ast.DictComp):
            # an unpacking comprehension, {**mapping for ...}, has no value (3.15+)
            return [*parts, node.key, *([node.value] if node.value else [])]
        return [*parts, node.elt]
    if isinstance(node, ast.Lambda):
        return [node.body]
    if isinstance(
        node, (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)
    ):
        return list(node.body)
    return []


def _parameters(node: ast.AST) -> list[str]:
    """The names a function's or lambda's parameters bind.

    Args:
        node: A scope's node.

    Returns:
        The parameter names, none for any other node.
    """
    if not isinstance(node, _FUNCTIONS):
        return []
    return [arg.arg for arg in _arguments(node.args)]


def _scope_nodes(parts: list[ast.AST]) -> Iterator[ast.AST]:
    """The nodes of one scope, in source order.

    Args:
        parts: The parts of the scope's node it evaluates itself.

    Yields:
        Each node down to the nested scopes' nodes, whose enclosing parts
        follow them, but not their own.
    """
    stack = list(reversed(parts))
    while stack:
        node = stack.pop()
        yield node
        if isinstance(node, _NESTED_SCOPES):
            stack.extend(reversed(_enclosing_parts(node)))
        else:
            stack.extend(reversed(list(ast.iter_child_nodes(node))))


@dataclasses.dataclass
class _Scope:
    """The names a module, class, function or comprehension binds."""

    # The enclosing scope, None for the module's.
    parent: _Scope | None
    # Whether it is a class body, whose names its nested scopes do not see.
    is_class: bool
    # Each bound name's full dotted name, None for a local value.
    bindings: dict[str, str | None] = dataclasses.field(default_factory=dict)
    # The names it declares global or nonlocal, bound outside it.
    globals: set[str] = dataclasses.field(default_factory=set)
    nonlocals: set[str] = dataclasses.field(default_factory=set)

    def lookup(self, name: str) -> str | None:
        """The full dotted name a name stands for here, as Python resolves it.

        Args:
            name: The name.

        Returns:
            The full dotted name, or None for a local value or an unbound name.
        """
        scope = self
        while True:
            if name in scope.globals:
                while scope.parent is not None:
                    scope = scope.parent
                return scope.bindings.get(name)
            visible = scope is self or not scope.is_class
            if visible and name not in scope.nonlocals and name in scope.bindings:
                return scope.bindings[name]
            if scope.parent is None:
                return None
            scope = scope.parent


def _node_bindings(
    node: ast.AST, module: str | None, is_package: bool
) -> Iterator[tuple[str, str | None]]:
    """The names a node of a scope binds.

    Args:
        node: The node.
        module: The module's dotted name, if known.
        is_package: Whether the module is a package's ``__init__``.

    Yields:
        Each name, with the full dotted name an import binds it to, or None
        for a value of the scope's own.
    """
    match node:
        case ast.Import() | ast.ImportFrom():
            yield from _import_bindings(node, module, is_package)
        case ast.FunctionDef(name=name) | ast.AsyncFunctionDef(name=name):
            yield name, None
        case ast.ClassDef(name=name) | ast.Name(id=name, ctx=ast.Store() | ast.Del()):
            yield name, None
        case ast.ExceptHandler(name=str() as name) | ast.MatchAs(name=str() as name):
            yield name, None
        case ast.MatchStar(name=str() as name) | ast.MatchMapping(rest=str() as name):
            yield name, None


def _scope(
    node: ast.AST, parent: _Scope | None, module: str | None, is_package: bool
) -> tuple[_Scope, list[ast.AST]]:
    """Collect the names a scope binds, the later of two for the same name.

    A module's own values stand for ``<module>.<name>``; a function's or
    class's hide the enclosing names they repeat.

    Args:
        node: The scope's node.
        parent: The enclosing scope, None for the module's.
        module: The module's dotted name, if known.
        is_package: Whether the module is a package's ``__init__``.

    Returns:
        The scope, and its nodes.
    """
    scope = _Scope(parent, isinstance(node, ast.ClassDef))
    nodes = list(_scope_nodes(_own_parts(node)))
    scope.bindings = dict.fromkeys(_parameters(node))
    for child in nodes:
        if isinstance(child, ast.Global):
            scope.globals.update(child.names)
        elif isinstance(child, ast.Nonlocal):
            scope.nonlocals.update(child.names)
        else:
            scope.bindings.update(_node_bindings(child, module, is_package))
    if parent is None and module is not None:
        scope.bindings = {
            name: f"{module}.{name}" if target is None else target
            for name, target in scope.bindings.items()
        }
    return scope, nodes


def _module_bindings(
    tree: ast.Module, module: str | None, is_package: bool
) -> dict[str, str | None]:
    """The full dotted names a module's own names stand for.

    Args:
        tree: The parsed module.
        module: Its dotted name, if known.
        is_package: Whether it is a package's ``__init__``.

    Returns:
        Each name its module scope binds, with the full dotted name it stands
        for (None for a value of a module whose name is unknown).
    """
    return _scope(tree, None, module, is_package)[0].bindings


def _resolved_calls(
    scope: _Scope, nodes: list[ast.AST], module: str | None, is_package: bool
) -> Iterator[tuple[ast.Call, str]]:
    """The calls of a scope and the scopes nested in it, with their targets' names.

    Args:
        scope: The scope.
        nodes: Its nodes.
        module: The module's dotted name, if known.
        is_package: Whether the module is a package's ``__init__``.

    Yields:
        Each call whose target resolves to a full dotted name, and that name.
    """
    for node in nodes:
        if isinstance(node, ast.Call):
            head, dot, rest = (_dotted_name(node.func) or "").partition(".")
            if head and (target := scope.lookup(head)) is not None:
                yield node, target + dot + rest
        elif isinstance(node, _NESTED_SCOPES):
            nested, nested_nodes = _scope(node, scope, module, is_package)
            yield from _resolved_calls(nested, nested_nodes, module, is_package)


def _parse(source: bytes) -> ast.Module | None:
    """Parse a module's source.

    Args:
        source: The source.

    Returns:
        The parsed module, or None if Python cannot parse it.
    """
    try:
        return ast.parse(source)
    except (SyntaxError, ValueError):
        return None


def _package_name(directory: Path) -> str:
    """The dotted name of the package in a directory.

    Args:
        directory: The package's directory.

    Returns:
        Its name, below the packages (directories with an ``__init__.py``)
        holding it.
    """
    parts = [directory.name]
    parent = directory.parent
    while parent != parent.parent and (parent / "__init__.py").is_file():
        parts.append(parent.name)
        parent = parent.parent
    return ".".join(reversed(parts))


@dataclasses.dataclass
class KeywordScan:
    """Finds the calls of extraction keywords in the modules of a package.

    A call matches by the name it resolves to through its module's imports,
    or the name that one is imported from in the package's own modules (a
    package re-exporting a function of its submodule).
    """

    # The package's directory.
    root: Path
    # The app's extraction keywords.
    keywords: Sequence[ExtractKeyword] = ()
    # The package's dotted name.
    package: str = dataclasses.field(init=False)
    # Every keyword by its full dotted name, rx.t's included.
    _keywords: dict[str, ExtractKeyword] = dataclasses.field(init=False, repr=False)
    # The names each of the package's modules binds, None for a name that is
    # no module of the package.
    _bindings: dict[str, dict[str, str | None] | None] = dataclasses.field(
        default_factory=dict, init=False, repr=False
    )
    # The keyword a resolved name matches, if any.
    _matches: dict[str, ExtractKeyword | None] = dataclasses.field(
        default_factory=dict, init=False, repr=False
    )

    def __post_init__(self):
        """Resolve the package's directory and name, and index the keywords."""
        self.root = self.root.resolve()
        self.package = _package_name(self.root)
        # rx.t's keywords last, so a configured one of the same name cannot
        # replace them.
        self._keywords = {
            keyword.name: keyword for keyword in (*self.keywords, *BUILTIN_KEYWORDS)
        }

    def _module(self, path: Path) -> tuple[str, bool] | None:
        """The dotted name of the package's module in a file.

        Args:
            path: The module's file.

        Returns:
            Its name and whether it is a package's ``__init__``, or None for a
            file outside the package.
        """
        try:
            parts = list(path.resolve().relative_to(self.root).with_suffix("").parts)
        except ValueError:
            return None
        is_package = parts[-1:] == ["__init__"]
        if is_package:
            parts.pop()
        return ".".join([self.package, *parts]), is_package

    def _module_bindings(self, module: str) -> dict[str, str | None] | None:
        """The names one of the package's modules binds.

        Args:
            module: A dotted name.

        Returns:
            The names, or None if it names no module of the package.
        """
        if module in self._bindings:
            return self._bindings[module]
        bindings = None
        if module == self.package or module.startswith(f"{self.package}."):
            base = self.root.joinpath(*module.removeprefix(self.package).split(".")[1:])
            for path, is_package in (
                (base / "__init__.py", True),
                (base.with_suffix(".py"), False),
            ):
                if path.is_file() and (tree := _parse(path.read_bytes())) is not None:
                    bindings = _module_bindings(tree, module, is_package)
                    break
        self._bindings[module] = bindings
        return bindings

    def _names(self, name: str) -> Iterator[str]:
        """A name, then the names it is imported from in the package's modules.

        Args:
            name: A full dotted name a call resolved to.

        Yields:
            The name, then each one the module it names imports it from.
        """
        seen: set[str] = set()
        # The names resolved through a module's bindings. One resolved again is
        # a cycle the names themselves do not show: a re-exported submodule the
        # scan cannot read names itself once more with each step.
        resolved: set[str] = set()
        while name not in seen:
            seen.add(name)
            yield name
            parts = name.split(".")
            for index in range(len(parts) - 1, 0, -1):
                bindings = self._module_bindings(".".join(parts[:index]))
                if bindings is not None:
                    prefix = ".".join(parts[: index + 1])
                    target = bindings.get(parts[index])
                    if target is None or prefix in resolved:
                        return
                    resolved.add(prefix)
                    name = ".".join([target, *parts[index + 1 :]])
                    break
            else:
                return

    def _keyword(self, name: str) -> ExtractKeyword | None:
        """The extraction keyword a call's resolved name matches.

        Args:
            name: The full dotted name the call resolved to.

        Returns:
            The keyword, or None if the call is none.
        """
        if name not in self._matches:
            self._matches[name] = next(
                (self._keywords[n] for n in self._names(name) if n in self._keywords),
                None,
            )
        return self._matches[name]

    def calls(self, path: Path, tree: ast.Module) -> Iterator[KeywordResult]:
        """Find the literal messages a module's keyword calls pass.

        Args:
            path: The module's file.
            tree: The parsed module.

        Yields:
            Babel extraction results, in source order.
        """
        module, is_package = self._module(path) or (None, False)
        scope, nodes = _scope(tree, None, module, is_package)
        if module is not None:
            self._bindings[module] = scope.bindings
        found = []
        for node, name in _resolved_calls(scope, nodes, module, is_package):
            if (keyword := self._keyword(name)) is not None:
                found.extend(_call_messages(node, keyword))
        found.sort(key=lambda item: (item[0].lineno, item[0].col_offset))
        for node, forms, context in found:
            if context:
                yield node.lineno, CONTEXT_KEYWORD, (context, *forms), []
            else:
                yield node.lineno, MESSAGE_KEYWORD, forms, []


__all__ = [
    "BUILTIN_KEYWORDS",
    "CONTEXT_KEYWORD",
    "MESSAGE_KEYWORD",
    "ExtractKeyword",
    "KeywordResult",
    "KeywordScan",
]
