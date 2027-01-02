"""The calls whose literal arguments ``reflex i18n extract`` collects, beyond gettext.

``rx.t``, the functions and classes an app declares with :func:`messages` and
the :class:`ExtractKeyword` it lists as ``I18nPlugin(extract_keywords=[...])``
are matched by the full dotted name a call resolves to through its module's
imports, so a function of the same name from elsewhere is left alone.
"""

from __future__ import annotations

import ast
import dataclasses
import inspect
import sys
from collections.abc import Callable, Iterator, Mapping, Sequence
from pathlib import Path
from typing import Any, TypeVar

_T = TypeVar("_T")

# A matched call's message as Babel extraction methods report one: line,
# keyword, messages, comments.
KeywordResult = tuple[int, str, tuple[str, ...], list[str]]

# The Babel keywords matched messages are reported under, names no real call
# has. The context variant passes the context first, as pgettext does.
MESSAGE_KEYWORD = "extract-keyword"
CONTEXT_KEYWORD = "extract-keyword(context)"


@dataclasses.dataclass(frozen=True)
class Argument:
    """An argument of a call: its position (from 0), its keyword, or both.

    Both name a parameter a call may pass either way.
    """

    position: int | None = None
    keyword: str | None = None

    def __post_init__(self):
        """Validate the argument.

        Raises:
            TypeError: If the position is no integer or the keyword no string.
            ValueError: If neither is given, the position is negative or the
                keyword no identifier.
        """
        position, keyword = self.position, self.keyword
        if (position is not None and (type(position) is not int)) or (
            keyword is not None and not isinstance(keyword, str)
        ):
            msg = (
                "An Argument has an integer position and a string keyword; got "
                f"{self!r}."
            )
            raise TypeError(msg)
        if (
            (position is None and keyword is None)
            or (position is not None and position < 0)
            or (keyword is not None and not keyword.isidentifier())
        ):
            msg = (
                "An Argument has a position from 0, a keyword that is an "
                f"identifier, or both; got {self!r}."
            )
            raise ValueError(msg)


# A parameter as the arguments of a call fill it: the argument passing it,
# the position from which on a ``*args`` one takes every positional argument,
# or None for a ``**kwargs`` one.
Parameter = Argument | int | None


def _signature_arguments(
    target: object, owner: str, *, final: bool
) -> dict[str, Parameter]:
    """The parameters of a callable, or of a static or class method.

    Args:
        target: The callable or method.
        owner: How the error messages name what inspects it.
        final: Whether no decorator still to come, e.g. ``@dataclass``, can
            change the parameters of a class.

    Returns:
        Each parameter by its name.

    Raises:
        TypeError: If the object is none of those or has no signature to read.
    """
    skip = 0
    if isinstance(target, (classmethod, staticmethod)):
        skip = int(isinstance(target, classmethod))
        target = target.__func__
    msg = (
        f"{owner} takes a function, a class or a static or class method whose "
        f"signature it can read; got {target!r}."
    )
    if not callable(target):
        raise TypeError(msg)
    try:
        parameters = list(inspect.signature(target).parameters.values())[skip:]
    except (TypeError, ValueError):
        raise TypeError(msg) from None
    kinds = inspect.Parameter
    if (
        inspect.isclass(target)
        and not final
        and not {"__init__", "__dataclass_fields__"} & vars(target).keys()
    ):
        # A @dataclass applied after the declaration adds the body's fields.
        names = {parameter.name for parameter in parameters}
        parameters += [
            kinds(name, kinds.KEYWORD_ONLY)
            for name in _annotation_names(target)
            if name not in names
        ]
    arguments: dict[str, Parameter] = {}
    position = 0
    for parameter in parameters:
        name, kind = parameter.name, parameter.kind
        if kind is kinds.POSITIONAL_ONLY:
            arguments[name] = Argument(position)
        elif kind is kinds.POSITIONAL_OR_KEYWORD:
            arguments[name] = Argument(position, name)
        elif kind is kinds.VAR_POSITIONAL:
            arguments[name] = position
        elif kind is kinds.KEYWORD_ONLY:
            arguments[name] = Argument(keyword=name)
        else:
            arguments[name] = None
        position += kind in (kinds.POSITIONAL_ONLY, kinds.POSITIONAL_OR_KEYWORD)
    return arguments


def _annotation_names(cls: type) -> list[str]:
    """The names a class's own body annotates, without evaluating them.

    Args:
        cls: The class.

    Returns:
        The annotated names, in the order written.
    """
    if sys.version_info >= (3, 14):
        import annotationlib

        return list(
            annotationlib.get_annotations(cls, format=annotationlib.Format.FORWARDREF)
        )
    return list(inspect.get_annotations(cls))


@dataclasses.dataclass(frozen=True)
class ExtractKeyword:
    """A function or class whose literal string arguments are messages.

    ``reflex i18n extract`` collects them as it does the text of ``N_``, so
    its calls need no marker. Only string literals are collected, implicitly
    concatenated ones too; any other argument is left out. An app declares its
    own functions and classes with :func:`messages` instead; this names one it
    cannot decorate, best with :meth:`of`.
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
                integer, or an argument no :class:`Argument`.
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
        for argument in (*self.messages, self.plural, self.context):
            if argument is not None and not isinstance(argument, Argument):
                msg = (
                    f"ExtractKeyword {self.name!r} names its arguments as "
                    f"Argument(position, keyword); got {argument!r}."
                )
                raise TypeError(msg)
        start = self.messages_from
        if start is not None and type(start) is not int:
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
        arguments = [
            argument
            for argument in (*self.messages, self.plural, self.context)
            if argument is not None
        ]
        positions = [a.position for a in arguments if a.position is not None]
        keywords = [a.keyword for a in arguments if a.keyword is not None]
        if (
            len(set(positions)) != len(positions)
            or len(set(keywords)) != len(keywords)
            or (start is not None and any(position >= start for position in positions))
        ):
            msg = (
                f"ExtractKeyword {self.name!r} names an argument twice: its "
                "messages, plural and context are different arguments, and "
                "those given by position come before messages_from."
            )
            raise ValueError(msg)

    @classmethod
    def of(
        cls,
        target: Callable[..., Any]
        | classmethod[Any, ..., Any]
        | staticmethod[..., Any],
        *messages: str,
        plural: str | None = None,
        context: str | None = None,
    ) -> ExtractKeyword:
        """The keyword of a function or class, its arguments named by parameter.

        For one an app cannot decorate with :func:`messages`, e.g. a library's:
        the keyword's name and the arguments' positions come from the object.

        Args:
            target: The function or class, a method of a class, or a static or
                class method.
            messages: The names of the parameters holding a message each; a
                ``*texts`` parameter holds one in every positional argument.
            plural: The name of the parameter holding the plural of the one
                message.
            context: The name of the parameter holding the messages' context.

        Returns:
            The keyword.

        Raises:
            TypeError: If the object has no full dotted name, e.g. a function
                defined in another one, or no parameter of a name given.
        """
        declaration = _Declaration(messages, plural, context)
        function = (
            target.__func__
            if isinstance(target, (classmethod, staticmethod))
            else target
        )
        module = getattr(function, "__module__", None)
        qualname = getattr(function, "__qualname__", None)
        if (
            not isinstance(module, str)
            or not isinstance(qualname, str)
            or "<locals>" in qualname
        ):
            msg = (
                "ExtractKeyword.of takes a function or class defined at the top "
                f"level of a module, or a method of such a class; got {target!r}."
            )
            raise TypeError(msg)
        name = f"{module}.{qualname}"
        owner = f"ExtractKeyword.of({name})"
        arguments = declaration.check(target, owner, final=True)
        return declaration.keyword(name, arguments)


@dataclasses.dataclass(frozen=True)
class _Declaration:
    """The parameters of a function or class that hold messages, by name."""

    messages: tuple[str, ...]
    plural: str | None
    context: str | None

    def __post_init__(self):
        """Validate the names.

        Raises:
            TypeError: If no parameter is named, a name is no identifier, one
                is named twice, or a plural goes with other than one message.
        """
        names = [*self.messages, *(n for n in (self.plural, self.context) if n)]
        if (
            not self.messages
            or not all(isinstance(n, str) and n.isidentifier() for n in names)
            or len(set(names)) != len(names)
            or (self.plural is not None and len(self.messages) != 1)
        ):
            msg = (
                "messages() names the parameters holding a message, each once, "
                "and a plural only for exactly one of them; got "
                f"{self._spelled()}."
            )
            raise TypeError(msg)

    def _spelled(self) -> str:
        """The declaration as its decorator call reads.

        Returns:
            The call, e.g. ``messages('title', context='area')``.
        """
        parts = [repr(name) for name in self.messages]
        parts += [
            f"{option}={value!r}"
            for option, value in (("plural", self.plural), ("context", self.context))
            if value is not None
        ]
        return f"messages({', '.join(parts)})"

    def check(self, target: object, owner: str, *, final: bool) -> dict[str, Parameter]:
        """Check that the declared object has the parameters named.

        Args:
            target: The function, class, or static or class method.
            owner: How the error messages name the declaration.
            final: Whether no decorator still to come can change the
                parameters of a class.

        Returns:
            The object's parameters by name.

        Raises:
            TypeError: If a name is no parameter of it that holds one text: a
                ``**kwargs`` one, or a ``*args`` one for a plural, a context or
                the message of a plural.
        """
        arguments = _signature_arguments(target, owner, final=final)
        if (missing := self.unmatched(arguments)) is not None:
            msg = (
                f"{owner}: {self._spelled()} names {missing!r}, which is no "
                "parameter of it that holds one text: parameters are "
                f"{', '.join(arguments) or 'none'}."
            )
            raise TypeError(msg)
        return arguments

    def unmatched(self, arguments: Mapping[str, Parameter]) -> str | None:
        """The first name declared that no parameter holding a text has.

        Args:
            arguments: The declared object's parameters by name.

        Returns:
            The name, or None if every one has such a parameter.
        """
        for name in (*self.messages, self.plural, self.context):
            if name is None:
                continue
            argument = arguments.get(name)
            if argument is None or (
                isinstance(argument, int)
                and (name not in self.messages or self.plural is not None)
            ):
                return name
        return None

    def keyword(self, name: str, arguments: Mapping[str, Parameter]) -> ExtractKeyword:
        """The extraction keyword of the declared object.

        Args:
            name: The object's full dotted name.
            arguments: Its parameters by name, as :meth:`check` accepts them.

        Returns:
            The keyword.
        """
        messages: list[Argument] = []
        messages_from = None
        for message in self.messages:
            argument = arguments[message]
            if isinstance(argument, Argument):
                messages.append(argument)
            else:
                messages_from = argument
        plural, context = (
            arguments[option] if option is not None else None
            for option in (self.plural, self.context)
        )
        assert plural is None or isinstance(plural, Argument)
        assert context is None or isinstance(context, Argument)
        return ExtractKeyword(
            name,
            messages=messages,
            messages_from=messages_from,
            plural=plural,
            context=context,
        )


def messages(
    *parameters: str, plural: str | None = None, context: str | None = None
) -> Callable[[_T], _T]:
    """Declare the parameters of a function or class that hold messages.

    ``reflex i18n extract`` collects the literal text a call passes for them as
    it does the text of ``N_``, so the calls need no marker. It reads the
    declaration from the source, so nothing needs listing in ``rxconfig.py``;
    a subclass of a declared class is declared too.

    Args:
        parameters: The names of the parameters holding a message each; a
            ``*texts`` parameter holds one in every positional argument.
        plural: The name of the parameter holding the plural of the one message.
        context: The name of the parameter holding the messages' context.

    Returns:
        A decorator for a function, a class (a dataclass's fields are its
        parameters, whichever of the two decorators comes first), or a static
        or class method, returning it unchanged.

    Example:
        ```python
        @rx.i18n.messages("title", "text")
        def instruction(title: str, text: str) -> rx.Component: ...
        ```
    """
    declaration = _Declaration(parameters, plural, context)

    def declare(target: _T) -> _T:
        """Check that the object has the declared parameters.

        Args:
            target: The function, class, or static or class method.

        Returns:
            The object, unchanged.
        """
        declaration.check(
            target, f"{declaration._spelled()} on {target!r}", final=False
        )
        return target

    return declare


# rx.t under every module that exposes it.
BUILTIN_KEYWORDS = tuple(
    ExtractKeyword(
        name,
        messages=[Argument(0)],
        plural=Argument(keyword="plural"),
        context=Argument(keyword="context"),
    )
    for name in ("reflex.t", "reflex.i18n.t", "reflex_i18n.t", "reflex_i18n.vars.t")
)

# messages() under every module that exposes it.
DECLARATION_DECORATORS = frozenset({
    "reflex.i18n.messages",
    "reflex_i18n.messages",
    "reflex_i18n.extraction.messages",
})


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


def _argument(call: ast.Call, argument: Argument) -> ast.expr | None:
    """The expression a call passes for an argument.

    Args:
        call: The call.
        argument: The argument, as an :class:`ExtractKeyword` names it.

    Returns:
        The expression, or None if the call does not pass the argument.
    """
    for passed in call.keywords:
        if argument.keyword is not None and passed.arg == argument.keyword:
            return passed.value
    positional = _positional(call)
    if argument.position is not None and argument.position < len(positional):
        return positional[argument.position]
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
        node = None if argument is None else _argument(call, argument)
        if node is None:
            continue
        if (value := _string_literal(node)) is None:
            return []
        options[option] = value
    plural, context = options.get("plural"), options.get("context")
    nodes = [
        node
        for argument in keyword.messages
        if (node := _argument(call, argument)) is not None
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


# What a class body's names stand for, as the declarations' parameters read
# them; names no import binds stay bare (builtins).
_CLASSVAR = frozenset({"typing.ClassVar", "typing_extensions.ClassVar", "ClassVar"})
_KW_ONLY = frozenset({"dataclasses.KW_ONLY"})
_FIELD = frozenset({"dataclasses.field"})
_NAMED_TUPLE = frozenset({"typing.NamedTuple", "typing_extensions.NamedTuple"})
# Bases that add no parameters.
_NO_FIELDS = frozenset({
    "object",
    "abc.ABC",
    "typing.Generic",
    "typing.Protocol",
    "typing_extensions.Generic",
    "typing_extensions.Protocol",
})
_CLASSMETHOD = frozenset({"classmethod", "builtins.classmethod"})
_STATICMETHOD = frozenset({"staticmethod", "builtins.staticmethod"})


def _literal_declaration(call: ast.Call) -> _Declaration | None:
    """The declaration a messages() decorator's call spells.

    Args:
        call: The decorator's call.

    Returns:
        The declaration, or None if it passes anything but string literals
        (which its import would reject) or declares nothing valid.
    """
    names = [_string_literal(node) for node in call.args]
    options: dict[str, str | None] = {"plural": None, "context": None}
    for keyword in call.keywords:
        if keyword.arg not in options:
            return None
        if not (
            isinstance(keyword.value, ast.Constant) and keyword.value.value is None
        ):
            options[keyword.arg] = _string_literal(keyword.value)
            if options[keyword.arg] is None:
                return None
    if None in names:
        return None
    try:
        return _Declaration(tuple(n for n in names if n is not None), **options)
    except TypeError:
        return None


def _function_parameters(args: ast.arguments, skip: int = 0) -> dict[str, Parameter]:
    """The parameters of a function as its source declares them.

    Args:
        args: The function's arguments node.
        skip: How many leading positional parameters a call does not pass,
            e.g. 1 for a method's ``self`` or ``cls``.

    Returns:
        Each parameter by its name.
    """
    positional = [*args.posonlyargs, *args.args][skip:]
    only = max(len(args.posonlyargs) - skip, 0)
    parameters: dict[str, Parameter] = {
        arg.arg: Argument(index) if index < only else Argument(index, arg.arg)
        for index, arg in enumerate(positional)
    }
    if args.vararg is not None:
        parameters[args.vararg.arg] = len(positional)
    parameters.update({arg.arg: Argument(keyword=arg.arg) for arg in args.kwonlyargs})
    if args.kwarg is not None:
        parameters[args.kwarg.arg] = None
    return parameters


def _bool_keyword(call: ast.expr, name: str) -> bool | None:
    """The literal boolean a call passes as a keyword argument.

    Args:
        call: The expression, a call or not.
        name: The keyword.

    Returns:
        The value, or None if the call does not pass a literal one.
    """
    if isinstance(call, ast.Call):
        for keyword in call.keywords:
            if keyword.arg == name and isinstance(keyword.value, ast.Constant):
                value = keyword.value.value
                return value if isinstance(value, bool) else None
    return None


def _top_level(tree: ast.Module | ast.ClassDef, name: str) -> ast.stmt | None:
    """The last function or class of a name a module or class body defines.

    Args:
        tree: The module or class.
        name: The name.

    Returns:
        Its definition, or None if the body defines none of that name.
    """
    found = None
    for node in tree.body:
        if (
            isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef))
            and node.name == name
        ):
            found = node
    return found


# A field of a dataclass as its ``__init__`` takes it: keyword-only, taken at all.
_Field = tuple[bool, bool]


@dataclasses.dataclass
class KeywordScan:
    """Finds the calls of extraction keywords in the modules of a package.

    A call matches by the name it resolves to through its module's imports,
    or the name that one is imported from in the package's own modules (a
    package re-exporting a function of its submodule). Besides the configured
    keywords, a function or class of the package that :func:`messages`
    declares is one, read from its module's source.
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
    # Each of the package's modules parsed, and whether it is a package's
    # ``__init__``; None for a name that is no module of the package.
    _trees: dict[str, tuple[ast.Module, bool] | None] = dataclasses.field(
        default_factory=dict, init=False, repr=False
    )
    # The keyword each full dotted name's messages() declaration makes.
    _declared: dict[str, ExtractKeyword | None] = dataclasses.field(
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

    def _tree(self, module: str) -> tuple[ast.Module, bool] | None:
        """One of the package's modules, parsed.

        Args:
            module: A dotted name.

        Returns:
            The parsed module and whether it is a package's ``__init__``, or
            None if it names no module of the package.
        """
        if module in self._trees:
            return self._trees[module]
        found = None
        if module == self.package or module.startswith(f"{self.package}."):
            base = self.root.joinpath(*module.removeprefix(self.package).split(".")[1:])
            for path, is_package in (
                (base / "__init__.py", True),
                (base.with_suffix(".py"), False),
            ):
                if path.is_file() and (tree := _parse(path.read_bytes())) is not None:
                    found = tree, is_package
                    break
        self._trees[module] = found
        return found

    def _module_bindings(self, module: str) -> dict[str, str | None] | None:
        """The names one of the package's modules binds.

        Args:
            module: A dotted name.

        Returns:
            The names, or None if it names no module of the package.
        """
        if module not in self._bindings:
            found = self._tree(module)
            self._bindings[module] = (
                None if found is None else _module_bindings(found[0], module, found[1])
            )
        return self._bindings[module]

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
                (
                    keyword
                    for n in self._names(name)
                    if (keyword := self._keywords.get(n) or self._declaration(n))
                ),
                None,
            )
        return self._matches[name]

    def _resolve(self, module: str, node: ast.expr) -> Iterator[str]:
        """The names an expression of a module's top level stands for.

        Args:
            module: The module's dotted name.
            node: A decorator, base class or annotation; of a call, subscript
                or string annotation the name it calls, subscripts or holds.

        Yields:
            Its full dotted name, then the names that one is imported from in
            the package; a name no import binds as it is spelled.
        """
        if isinstance(node, ast.Constant) and isinstance(node.value, str):
            try:
                node = ast.parse(node.value, mode="eval").body
            except SyntaxError:
                return
        if isinstance(node, (ast.Call, ast.Subscript)):
            node = node.func if isinstance(node, ast.Call) else node.value
        dotted = _dotted_name(node)
        if dotted is None:
            return
        head, dot, rest = dotted.partition(".")
        target = (self._module_bindings(module) or {}).get(head)
        yield from self._names(dotted if target is None else target + dot + rest)

    def _stands_for(self, module: str, node: ast.expr, names: frozenset[str]) -> bool:
        """Whether an expression of a module's top level stands for one of some names.

        Args:
            module: The module's dotted name.
            node: The expression.
            names: The full dotted names.

        Returns:
            Whether it resolves to one of them.
        """
        return any(name in names for name in self._resolve(module, node))

    def _definition(self, name: str) -> tuple[str, ast.stmt, bool] | None:
        """Where the package defines a function, class, or method of a class.

        Args:
            name: A full dotted name.

        Returns:
            The defining module, the definition, and whether it is a method;
            None if the package defines no such function or class.
        """
        parts = name.split(".")
        for depth in (1, 2):
            found = self._tree(".".join(parts[:-depth])) if len(parts) > depth else None
            if found is None:
                continue
            node = _top_level(found[0], parts[-depth])
            if depth == 2 and isinstance(node, ast.ClassDef):
                node = _top_level(node, parts[-1])
            elif depth == 2:
                node = None
            if node is not None:
                return ".".join(parts[:-depth]), node, depth == 2
            return None
        return None

    def _declaration(self, name: str) -> ExtractKeyword | None:
        """The keyword a messages() declaration makes of a function or class.

        Args:
            name: The full dotted name a call resolved to.

        Returns:
            The keyword, or None if the package declares no such function or
            class.
        """
        if name in self._declared:
            return self._declared[name]
        # None while it is worked out, so a cycle of base classes ends.
        self._declared[name] = None
        keyword = None
        if (found := self._definition(name)) is not None:
            module, node, is_method = found
            declaration = self._declared_messages(module, node, set())
            parameters = self._parameters(module, node, is_method, set())
            if declaration is not None:
                if parameters is None:
                    # No known layout: the arguments a call passes by keyword.
                    parameters = {
                        n: Argument(keyword=n)
                        for n in (
                            *declaration.messages,
                            declaration.plural,
                            declaration.context,
                        )
                        if n is not None
                    }
                if declaration.unmatched(parameters) is None:
                    keyword = declaration.keyword(name, parameters)
        self._declared[name] = keyword
        return keyword

    def _declared_messages(
        self, module: str, node: ast.stmt, seen: set[tuple[str, str]]
    ) -> _Declaration | None:
        """The messages() declaration of a definition, a class's inherited too.

        Args:
            module: The defining module.
            node: The definition.
            seen: The classes already looked at, which end a cycle of bases.

        Returns:
            The declaration, or None if it has none or no literal one.
        """
        if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            return None
        for decorator in node.decorator_list:
            if isinstance(decorator, ast.Call) and self._stands_for(
                module, decorator, DECLARATION_DECORATORS
            ):
                return _literal_declaration(decorator)
        if not isinstance(node, ast.ClassDef) or (module, node.name) in seen:
            return None
        seen.add((module, node.name))
        for base in node.bases:
            if (found := self._class(module, base)) is not None:
                inherited = self._declared_messages(*found, seen)
                if inherited is not None:
                    return inherited
        return None

    def _class(self, module: str, node: ast.expr) -> tuple[str, ast.ClassDef] | None:
        """The class of the package a base class expression names.

        Args:
            module: The module holding the expression.
            node: The expression.

        Returns:
            The defining module and the class, or None if it names none of
            the package's classes.
        """
        for name in self._resolve(module, node):
            found = self._definition(name)
            if (
                found is not None
                and isinstance(found[1], ast.ClassDef)
                and not found[2]
            ):
                return found[0], found[1]
        return None

    def _parameters(
        self, module: str, node: ast.stmt, is_method: bool, seen: set[tuple[str, str]]
    ) -> dict[str, Parameter] | None:
        """The parameters a call of a function, class or method passes.

        Args:
            module: The defining module.
            node: The definition.
            is_method: Whether it is a method of a class.
            seen: The classes already looked at, which end a cycle of bases.

        Returns:
            Each parameter by its name, or None if the source does not show
            them: an instance method, or a class whose ``__init__`` comes from
            outside the package.
        """
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            if not is_method:
                return _function_parameters(node.args)
            for decorator in node.decorator_list:
                if self._stands_for(module, decorator, _CLASSMETHOD):
                    return _function_parameters(node.args, skip=1)
                if self._stands_for(module, decorator, _STATICMETHOD):
                    return _function_parameters(node.args)
            return None
        if not isinstance(node, ast.ClassDef) or (module, node.name) in seen:
            return None
        seen = seen | {(module, node.name)}
        init = _top_level(node, "__init__")
        if isinstance(init, (ast.FunctionDef, ast.AsyncFunctionDef)):
            return _function_parameters(init.args, skip=1)
        if self._dataclass(module, node) is not None or any(
            self._stands_for(module, base, _NAMED_TUPLE) for base in node.bases
        ):
            fields = self._fields(module, node, seen)
            if fields is None:
                return None
            positional = [
                name for name, (kw_only, init) in fields.items() if init and not kw_only
            ]
            parameters: dict[str, Parameter] = {
                name: Argument(index, name) for index, name in enumerate(positional)
            }
            parameters.update({
                name: Argument(keyword=name)
                for name, (kw_only, init) in fields.items()
                if init and kw_only
            })
            return parameters
        # An __init__ it inherits: its first base's.
        for base in node.bases[:1]:
            if (found := self._class(module, base)) is not None:
                return self._parameters(*found, False, seen)
        return None

    def _dataclass(self, module: str, node: ast.ClassDef) -> ast.expr | None:
        """A class's dataclass decorator.

        Args:
            module: The defining module.
            node: The class.

        Returns:
            The decorator, or None if the class is no dataclass.
        """
        for decorator in node.decorator_list:
            if any(
                name.rpartition(".")[2] == "dataclass"
                for name in self._resolve(module, decorator)
            ):
                return decorator
        return None

    def _fields(
        self, module: str, node: ast.ClassDef, seen: set[tuple[str, str]]
    ) -> dict[str, _Field] | None:
        """The fields of a dataclass or NamedTuple, its bases' first.

        Args:
            module: The defining module.
            node: The class.
            seen: The classes already looked at, which end a cycle of bases.

        Returns:
            Each field in order: keyword-only, taken by ``__init__``; None if
            a base from outside the package may add some.
        """
        fields: dict[str, _Field] = {}
        for base in reversed(node.bases):
            if self._stands_for(module, base, _NO_FIELDS | _NAMED_TUPLE):
                continue
            found = self._class(module, base)
            if found is None or (found[0], found[1].name) in seen:
                return None
            base_module, base_node = found
            base_fields = self._fields(
                base_module, base_node, seen | {(base_module, base_node.name)}
            )
            if base_fields is None:
                return None
            fields.update(base_fields)
        decorator = self._dataclass(module, node)
        if decorator is None and not any(
            self._stands_for(module, base, _NAMED_TUPLE) for base in node.bases
        ):
            # A plain class adds no fields, but passes on those it inherits.
            return fields
        kw_only = decorator is not None and bool(_bool_keyword(decorator, "kw_only"))
        for statement in node.body:
            if not isinstance(statement, ast.AnnAssign) or not isinstance(
                statement.target, ast.Name
            ):
                continue
            if self._stands_for(module, statement.annotation, _CLASSVAR):
                continue
            if self._stands_for(module, statement.annotation, _KW_ONLY):
                kw_only = True
                continue
            init, field_kw_only = True, None
            value = statement.value
            if value is not None and self._stands_for(module, value, _FIELD):
                init = _bool_keyword(value, "init") is not False
                field_kw_only = _bool_keyword(value, "kw_only")
            fields[statement.target.id] = (
                kw_only if field_kw_only is None else field_kw_only,
                init,
            )
        return fields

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
            self._trees[module] = tree, is_package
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
    "DECLARATION_DECORATORS",
    "MESSAGE_KEYWORD",
    "Argument",
    "ExtractKeyword",
    "KeywordResult",
    "KeywordScan",
    "messages",
]
