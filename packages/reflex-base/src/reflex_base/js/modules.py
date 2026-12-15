"""Register app scripts and build events that call their exported functions."""

from __future__ import annotations

import dataclasses
import importlib
import sys
from pathlib import Path
from typing import Any, Self

from reflex_base.config import get_config
from reflex_base.event import EventHandler, EventSpec
from reflex_base.event.context import EventContext
from reflex_base.utils.exceptions import ReflexRuntimeError
from reflex_base.utils.format import format_event_handler
from reflex_base.vars.base import LiteralVar, Var

# The attribute of the app package that holds its registered JavaScript modules,
# so they outlive a compilation context.
_SCRIPTS_ATTR = "__reflex_scripts__"
# Specifiers, other than relative paths, that do not name an npm package:
# absolute paths, the app's own modules (`$/`), subpath imports (`#`) and a
# common path alias (`@/`). A specifier with a scheme, such as `virtual:` or
# `https:`, does not either.
_NOT_PACKAGE_PREFIXES = ("/", "$/", "#", "@/")
# Node.js built-in modules that no browser provides and no npm package of the
# same name stands in for.
_NODE_BUILTINS = frozenset({
    "async_hooks",
    "child_process",
    "cluster",
    "crypto",
    "dgram",
    "diagnostics_channel",
    "dns",
    "fs",
    "http",
    "http2",
    "https",
    "inspector",
    "module",
    "net",
    "os",
    "perf_hooks",
    "readline",
    "repl",
    "tls",
    "trace_events",
    "tty",
    "v8",
    "vm",
    "wasi",
    "worker_threads",
    "zlib",
})


def _strip_query(specifier: str) -> str:
    """Remove the query and fragment of an import specifier.

    Args:
        specifier: The specifier, such as ``pkg/a.css?inline``.

    Returns:
        The path part, such as ``pkg/a.css``.
    """
    return specifier.split("?", 1)[0].split("#", 1)[0]


def _package_imports(file: Path, imports: list[str]) -> list[str]:
    """Find the npm packages a JavaScript file imports, to install them.

    Args:
        file: The file.
        imports: The specifiers it imports, other than relative paths.

    Returns:
        The specifiers that name a package, such as ``canvas-confetti`` or
        ``@scope/pkg/sub``, without query or fragment, without duplicates.

    Raises:
        ReflexRuntimeError: If it imports a Node.js built-in module, which
            cannot run in the browser.
    """
    packages: dict[str, None] = {}
    for specifier in imports:
        if (
            specifier.startswith("node:")
            or specifier.partition("/")[0] in _NODE_BUILTINS
        ):
            msg = (
                f"The JavaScript file {file} imports {specifier!r}, a Node.js "
                "built-in module, which does not exist in the browser. Remove "
                "the import, and do the work that needs it in a backend event "
                "handler instead."
            )
            raise ReflexRuntimeError(msg)
        if not specifier.startswith(_NOT_PACKAGE_PREFIXES) and ":" not in specifier:
            packages[_strip_query(specifier)] = None
    return list(packages)


def _call_js(module: str, function: str, args: list) -> None:
    """The frontend event that calls a function of a module, named after it.

    Args:
        module: The Python name of the module.
        function: The exported name.
        args: The arguments.
    """


_CALL_JS = EventHandler(fn=_call_js)


def _js_function(*args: Any) -> None:
    """Take any number of arguments, as a JavaScript function does.

    The parameters of each function of a module, which an event trigger checks
    its arguments against.

    Args:
        *args: The arguments.
    """


def _js_argument(value: Any) -> Any:
    """Convert an argument of a function to the value the function receives.

    Args:
        value: The argument.

    Returns:
        For an event handler, its full name; for a bound event, the event
        ``{name, payload}``, with its ``event_actions`` if it has any; for a
        list, tuple or dict, a list or dict of its items converted; else the
        argument.
    """
    if isinstance(value, EventHandler):
        return format_event_handler(value)
    if isinstance(value, EventSpec):
        event = {
            "name": format_event_handler(value.handler),
            "payload": {key._js_expr: arg for key, arg in value.args},
        }
        if value.event_actions:
            event["event_actions"] = value.event_actions
        return event
    if type(value) in (list, tuple):
        return [_js_argument(item) for item in value]
    if type(value) is dict:
        return {key: _js_argument(item) for key, item in value.items()}
    return value


@dataclasses.dataclass(frozen=True)
class _JsFunction(EventHandler):
    """An exported function of a registered JavaScript module.

    An event handler whose event runs the function in the browser, so it works
    wherever an event handler does: an event trigger or a ``callback`` passes
    it its arguments, and ``rx.cond`` or an event handler that returns it calls
    it with none.
    """

    # The dotted name of the module.
    module: str
    # The exported name.
    name: str
    # The parameters, which take any number of arguments.
    fn: Any = dataclasses.field(default=_js_function, kw_only=True, repr=False)

    def __hash__(self) -> int:
        """Hash the function by its module, name and event actions.

        Returns:
            The hash.
        """
        return hash((self.module, self.name, tuple(self.event_actions.items())))

    def __set_name__(self, owner: type, name: str) -> None:
        """Stay unbound on a class: the function belongs to its module.

        Args:
            owner: The class.
            name: The attribute name.
        """

    def __get__(self, instance: Any, owner: type | None = None) -> Self:
        """Read back as the function from a class or its instances.

        Args:
            instance: The instance it is read on, or None.
            owner: The class it is read through.

        Returns:
            This function.
        """
        return self

    def __call__(self, *args: Any) -> EventSpec:
        """Build the event that calls the function in the browser.

        An event handler argument arrives as its full name, which the function
        can dispatch with ``reflex.addEvents([reflex.event(name, payload)])``,
        and a bound event as the event, which it can dispatch with
        ``reflex.addEvents([event])``, also inside a list or a dict.

        Args:
            *args: The arguments: values, Vars, event handlers or bound events.
                Values are sent as JSON.

        Returns:
            The event, with the function's event actions.
        """
        return EventSpec(
            handler=_CALL_JS,
            args=(
                (Var(_js_expr="module"), LiteralVar.create(self.module)),
                (Var(_js_expr="function"), LiteralVar.create(self.name)),
                (
                    Var(_js_expr="args"),
                    LiteralVar.create([_js_argument(arg) for arg in args]),
                ),
            ),
            event_actions=self.event_actions.copy(),
        )


@dataclasses.dataclass(frozen=True, slots=True)
class _ScriptModule:
    """A JavaScript module registered by the app."""

    # The JavaScript file.
    path: Path
    # The names looked up on the module, which the compiler checks it exports.
    names: set[str] = dataclasses.field(default_factory=set)


class _Module:
    """A handle whose attributes are named JavaScript exports."""

    def __init__(self, name: str, script: _ScriptModule):
        """Bind the handle to a registered script.

        Args:
            name: The module name sent to the frontend.
            script: The file and exports to check during compilation.
        """
        self.__name = name
        self.__script = script

    def __getattr__(self, name: str) -> _JsFunction:
        """Record the export for the compiler when it is first accessed.

        Args:
            name: The exported function.

        Returns:
            The event handler that calls the export.

        Raises:
            AttributeError: For special names or invalid identifiers.
        """
        if name.startswith("__") or not name.isidentifier():
            msg = f"module {self.__name!r} has no attribute {name!r}"
            raise AttributeError(msg)
        function = _JsFunction(self.__name, name)
        self.__script.names.add(name)
        setattr(self, name, function)
        return function


def module(path: str) -> _Module:
    """Register a JavaScript module before the app compiles.

    Args:
        path: A .js, .ts, .jsx or .tsx file relative to the app package.

    Returns:
        A handle whose named exports work as event handlers.

    Raises:
        ReflexRuntimeError: For an invalid file, conflicting name or late registration.
    """
    package = importlib.import_module(get_config().module.partition(".")[0])
    root = Path(package.__path__[0]).resolve()
    relative = Path(path)
    file = root / relative
    if (
        relative.is_absolute()
        or relative.suffix not in {".js", ".ts", ".jsx", ".tsx"}
        or "." in str(relative.with_suffix(""))
        or not file.resolve().is_relative_to(root)
        or not file.is_file()
    ):
        msg = f"Expected a .js, .ts, .jsx or .tsx file inside {root}, got {path!r}."
        raise ReflexRuntimeError(msg)
    name = ".".join((package.__name__, *relative.with_suffix("").parts))
    scripts = vars(package).setdefault(_SCRIPTS_ATTR, {})
    if name in scripts:
        if scripts[name].path != file:
            msg = f"JavaScript module {name} already refers to {scripts[name].path}."
            raise ReflexRuntimeError(msg)
        return _Module(name, scripts[name])
    try:
        in_event = bool(EventContext.get().txid)
    except LookupError:
        in_event = False
    if in_event:
        msg = (
            f"The JavaScript module {name} was first registered inside an event "
            "handler. Call rx.js.module at module level so the frontend includes it."
        )
        raise ReflexRuntimeError(msg)
    scripts[name] = _ScriptModule(file)
    return _Module(name, scripts[name])


def _app_modules() -> dict[str, _ScriptModule]:
    """Get registered JavaScript modules in deterministic order.

    Returns:
        The loaded app package's scripts, keyed by dotted name.
    """
    package = sys.modules.get(get_config().module.partition(".")[0])
    if package is None:
        return {}
    return dict(sorted(vars(package).get(_SCRIPTS_ATTR, {}).items()))
