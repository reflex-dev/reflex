"""Formatting operations."""

from __future__ import annotations

import inspect
import json
import os
import re
import urllib.parse
import weakref
from collections.abc import Callable, Collection, Mapping
from functools import cache, lru_cache
from typing import TYPE_CHECKING, Any

from rich.markup import escape as escape_markup

from reflex_base import constants
from reflex_base.constants.state import FIELD_MARKER
from reflex_base.registry import DefaultNameResolver, RegistrationContext
from reflex_base.utils import console
from reflex_base.utils.types import is_non_string_sequence

if TYPE_CHECKING:
    from typing_extensions import deprecated

    from reflex.state import BaseState
    from reflex_base.components.component import ComponentStyle
    from reflex_base.event import EventChain, EventHandler, EventSpec, EventType
    from reflex_base.utils.types import ArgsSpec
    from reflex_base.vars import Var

WRAP_MAP = {
    "{": "}",
    "(": ")",
    "[": "]",
    "<": ">",
    '"': '"',
    "'": "'",
    "`": "`",
}


def length_of_largest_common_substring(str1: str, str2: str) -> int:
    """Find the length of the largest common substring between two strings.

    Args:
        str1: The first string.
        str2: The second string.

    Returns:
        The length of the largest common substring.
    """
    if not str1 or not str2:
        return 0

    # Create a matrix of size (len(str1) + 1) x (len(str2) + 1)
    dp = [[0] * (len(str2) + 1) for _ in range(len(str1) + 1)]

    # Variables to keep track of maximum length and ending position
    max_length = 0

    # Fill the dp matrix
    for i in range(1, len(str1) + 1):
        for j in range(1, len(str2) + 1):
            if str1[i - 1] == str2[j - 1]:
                dp[i][j] = dp[i - 1][j - 1] + 1
                if dp[i][j] > max_length:
                    max_length = dp[i][j]

    return max_length


def get_close_char(open: str, close: str | None = None) -> str:
    """Check if the given character is a valid brace.

    Args:
        open: The open character.
        close: The close character if provided.

    Returns:
        The close character.

    Raises:
        ValueError: If the open character is not a valid brace.
    """
    if close is not None:
        return close
    if open not in WRAP_MAP:
        msg = f"Invalid wrap open: {open}, must be one of {WRAP_MAP.keys()}"
        raise ValueError(msg)
    return WRAP_MAP[open]


def is_wrapped(text: str, open: str, close: str | None = None) -> bool:
    """Check if the given text is wrapped in the given open and close characters.

    "(a) + (b)" --> False
    "((abc))"   --> True
    "(abc)"     --> True

    Args:
        text: The text to check.
        open: The open character.
        close: The close character.

    Returns:
        Whether the text is wrapped.
    """
    close = get_close_char(open, close)
    if not (text.startswith(open) and text.endswith(close)):
        return False

    depth = 0
    for ch in text[:-1]:
        if ch == open:
            depth += 1
        if ch == close:
            depth -= 1
        if depth == 0:  # it shouldn't close before the end
            return False
    return True


def wrap(
    text: str,
    open: str,
    close: str | None = None,
    check_first: bool = True,
    num: int = 1,
) -> str:
    """Wrap the given text in the given open and close characters.

    Args:
        text: The text to wrap.
        open: The open character.
        close: The close character.
        check_first: Whether to check if the text is already wrapped.
        num: The number of times to wrap the text.

    Returns:
        The wrapped text.
    """
    close = get_close_char(open, close)

    # If desired, check if the text is already wrapped in braces.
    if check_first and is_wrapped(text=text, open=open, close=close):
        return text

    # Wrap the text in braces.
    return f"{open * num}{text}{close * num}"


def indent(text: str, indent_level: int = 2) -> str:
    """Indent the given text by the given indent level.

    Args:
        text: The text to indent.
        indent_level: The indent level.

    Returns:
        The indented text.
    """
    lines = text.splitlines()
    if len(lines) < 2:
        return text
    return os.linesep.join(f"{' ' * indent_level}{line}" for line in lines) + os.linesep


def to_snake_case(text: str) -> str:
    """Convert a string to snake case.

    The words in the text are converted to lowercase and
    separated by underscores.

    Args:
        text: The string to convert.

    Returns:
        The snake case string.
    """
    s1 = re.sub(r"(.)([A-Z][a-z]+)", r"\1_\2", text)
    return re.sub(r"([a-z0-9])([A-Z])", r"\1_\2", s1).lower().replace("-", "_")


@lru_cache(maxsize=4096)
def to_camel_case(text: str, treat_hyphens_as_underscores: bool = True) -> str:
    """Convert a string to camel case.

    The first word in the text is converted to lowercase and
    the rest of the words are converted to title case, removing underscores.

    Args:
        text: The string to convert.
        treat_hyphens_as_underscores: Whether to allow hyphens in the string.

    Returns:
        The camel case string.
    """
    if treat_hyphens_as_underscores:
        text = text.replace("-", "_")
    words = text.split("_")
    # Capitalize the first letter of each word except the first one
    if len(words) == 1:
        return words[0]
    return words[0] + "".join([w.capitalize() for w in words[1:]])


def to_title_case(text: str, sep: str = "") -> str:
    """Convert a string from snake case to title case.

    Args:
        text: The string to convert.
        sep: The separator to use to join the words.

    Returns:
        The title case string.
    """
    return sep.join(word.title() for word in text.split("_"))


def to_kebab_case(text: str) -> str:
    """Convert a string to kebab case.

    The words in the text are converted to lowercase and
    separated by hyphens.

    Args:
        text: The string to convert.

    Returns:
        The title case string.
    """
    return to_snake_case(text).replace("_", "-")


def make_default_page_title(app_name: str, route: str) -> str:
    """Make a default page title from a route.

    Args:
        app_name: The name of the app owning the page.
        route: The route to make the title from.

    Returns:
        The default page title.
    """
    route_parts = [
        part
        for part in route.split("/")
        if part and not (part.startswith("[") and part.endswith("]"))
    ]

    title = constants.DefaultPage.TITLE.format(
        app_name, route_parts[-1] if route_parts else constants.PageNames.INDEX_ROUTE
    )
    return to_title_case(title)


def _escape_js_string(string: str) -> str:
    """Escape the string for use as a JS string literal.

    Args:
        string: The string to escape.

    Returns:
        The escaped string.
    """

    # TODO: we may need to re-visit this logic after new Var API is implemented.
    def escape_outside_segments(segment: str):
        """Escape backticks in segments outside of `${}`.

        Args:
            segment: The part of the string to escape.

        Returns:
            The escaped or unescaped segment.
        """
        if segment.startswith("${") and segment.endswith("}"):
            # Return the `${}` segment unchanged
            return segment
        # Escape backticks in the segment
        return segment.replace(r"\`", "`").replace("`", r"\`")

    # Split the string into parts, keeping the `${}` segments
    parts = re.split(r"(\$\{.*?\})", string)
    escaped_parts = [escape_outside_segments(part) for part in parts]
    return "".join(escaped_parts)


def _wrap_js_string(string: str) -> str:
    """Wrap string so it looks like {`string`}.

    Args:
        string: The string to wrap.

    Returns:
        The wrapped string.
    """
    string = wrap(string, "`")
    return wrap(string, "{")


def format_string(string: str) -> str:
    """Format the given string as a JS string literal..

    Args:
        string: The string to format.

    Returns:
        The formatted string.
    """
    return _wrap_js_string(_escape_js_string(string))


def format_var(var: Var) -> str:
    """Format the given Var as a javascript value.

    Args:
        var: The Var to format.

    Returns:
        The formatted Var.
    """
    return str(var)


def format_route(route: str) -> str:
    """Format the given route.

    Args:
        route: The route to format.

    Returns:
        The formatted route.
    """
    route = route.strip("/")

    # If the route is empty, return the index route.
    if route == "":
        return constants.PageNames.INDEX_ROUTE

    return route


def format_match(
    cond: str | Var,
    match_cases: list[tuple[list[Var], Var]],
    default: Var,
) -> str:
    """Format a match expression whose return type is a Var.

    Args:
        cond: The condition.
        match_cases: The list of cases to match.
        default: The default case.

    Returns:
        The formatted match expression

    """
    switch_code = f"(() => {{ switch (JSON.stringify({cond})) {{"

    for case in match_cases:
        conditions, return_value = case

        case_conditions = " ".join([
            f"case JSON.stringify({condition!s}):" for condition in conditions
        ])
        case_code = f"{case_conditions}  return ({return_value!s});  break;"
        switch_code += case_code

    switch_code += f"default:  return ({default!s});  break;"
    switch_code += "};})()"

    return switch_code


def format_prop(
    prop: Var | EventChain | ComponentStyle | str,
) -> str:
    """Format a prop.

    Args:
        prop: The prop to format.

    Returns:
        The formatted prop to display within a tag.

    Raises:
        TypeError: If the prop is not valid.
    """
    # import here to avoid circular import.
    from reflex_base.event import EventChain
    from reflex_base.vars import Var

    try:
        # Handle var props.
        if isinstance(prop, Var):
            return str(prop)

        # Handle event props.
        if isinstance(prop, EventChain):
            return str(Var.create(prop))

        # Handle other types.
        if isinstance(prop, str):
            if is_wrapped(prop, "{"):
                return prop
            return json_dumps(prop)

        # Dump the prop as JSON.
        prop = json_dumps(prop)
    except TypeError as e:
        msg = f"Could not format prop: {prop} of type {type(prop)}"
        raise TypeError(msg) from e

    # Wrap the variable in braces.
    return wrap(prop, "{", check_first=False)


def format_props(*single_props, **key_value_props) -> list[str]:
    """Format the tag's props.

    Args:
        single_props: Props that are not key-value pairs.
        key_value_props: Props that are key-value pairs.

    Returns:
        The formatted props list.
    """
    # Format all the props.
    from reflex_base.vars import LiteralStringVar, LiteralVar, Var

    return [
        (str(LiteralStringVar.create(name)) if "-" in name else name)
        + ":"
        + str(format_prop(prop if isinstance(prop, Var) else LiteralVar.create(prop)))
        for name, prop in sorted(key_value_props.items())
        if prop is not None
    ] + [(f"...{LiteralVar.create(prop)!s}") for prop in single_props]


def get_event_handler_parts(handler: EventHandler) -> tuple[str, str]:
    """Get the (state, function) name pair for an event handler.

    Both names pass through the active
    :class:`~reflex_base.registry.NameResolver`, so any installed rewrite
    (minification, prefixing, etc.) is applied transparently.

    Args:
        handler: The event handler.

    Returns:
        ``(state_full_name, handler_name)`` — both resolved.
    """
    name = handler.fn.__qualname__
    if handler.state is None:
        return ("", name)

    state_full_name = handler.state.get_full_name()
    func_name = name.rpartition(".")[2]
    ctx = RegistrationContext.try_get()
    if ctx is None or type(ctx.name_resolver) is DefaultNameResolver:
        return (state_full_name, func_name)
    return (state_full_name, ctx.get_handler_name(handler.state, func_name))


def _event_handler_full_name(handler: EventHandler) -> str:
    """Get the full name events address a handler by under the active resolver.

    Args:
        handler: The event handler.

    Returns:
        ``state.handler`` for a handler of a state, else its bare name.
    """
    state, name = get_event_handler_parts(handler)
    return name if handler.state is None else f"{state}.{name}"


def format_event_handler(handler: EventHandler) -> str:
    """Format an event handler.

    Cached on the handler instance under ``_formatted_name`` with the resolver
    it was formatted under, to skip the registry/resolver dispatch on every
    event while any copy of the handler still follows a resolver change. Each
    name it computes counts as handed out, see :func:`issued_event_handlers`.

    Args:
        handler: The event handler to format.

    Returns:
        The formatted function.
    """
    ctx = RegistrationContext.try_get()
    resolver = None if ctx is None else ctx.name_resolver
    cached = handler._formatted_name
    if cached is not None and cached[0] is resolver:
        return cached[1]
    full = _event_handler_full_name(handler)
    if handler.state is not None:
        if (issued := _issued_event_handlers.get(full)) is None:
            issued = _issued_event_handlers[full] = weakref.WeakKeyDictionary()
        issued.setdefault(handler.state, set()).add(
            handler.fn.__qualname__.rpartition(".")[2]
        )
    object.__setattr__(handler, "_formatted_name", (resolver, full))
    return full


def format_event(event_spec: EventSpec) -> str:
    """Format an event.

    Args:
        event_spec: The event to format.

    Returns:
        The compiled event.
    """
    args = ",".join([
        ":".join((
            name._js_expr,
            (
                wrap(
                    json.dumps(val._js_expr).strip('"').replace("`", "\\`"),
                    "`",
                )
                if val._var_is_string
                else str(val)
            ),
        ))
        for name, val in event_spec.args
    ])
    event_args = [
        wrap(format_event_handler(event_spec.handler), '"'),
    ]
    event_args.append(wrap(args, "{"))

    if event_spec.client_handler_name:
        event_args.extend((
            json.dumps(event_spec.event_actions),
            wrap(event_spec.client_handler_name, '"'),
        ))
    return f"ReflexEvent({', '.join(event_args)})"


if TYPE_CHECKING:
    from reflex_base.vars import Var


def format_queue_events(
    events: EventType[Any] | None = None,
    args_spec: ArgsSpec | None = None,
) -> Var[EventChain]:
    """Format a list of event handler / event spec as a javascript callback.

    The resulting code can be passed to interfaces that expect a callback
    function and when triggered it dispatches the events through `addEvents`.
    The name resolves via the attached imports in compiled modules and via an
    explicit environment in the `applyResultCallback` execution context.

    Args:
        events: The events to queue.
        args_spec: The argument spec for the callback.

    Returns:
        The compiled javascript callback to queue the given events on the frontend.

    Raises:
        ValueError: If a lambda function is given which returns a Var.
    """
    from reflex_base.event import (
        EventChain,
        EventHandler,
        EventSpec,
        call_event_fn,
        call_event_handler,
    )
    from reflex_base.vars import FunctionVar, Var, VarData

    if not events:
        return Var("(() => null)").to(FunctionVar, EventChain)

    # If no spec is provided, the function will take no arguments.
    def _default_args_spec():
        return []

    # Construct the arguments that the function accepts.
    sig = inspect.signature(args_spec or _default_args_spec)
    if sig.parameters:
        arg_def = ",".join(f"_{p}" for p in sig.parameters)
        arg_def = f"({arg_def})"
    else:
        arg_def = "()"

    payloads = []
    if not is_non_string_sequence(events):
        events = [events]

    # Process each event/spec/lambda (similar to Component._create_event_chain).
    for spec in events:
        specs: list[EventSpec] = []
        if isinstance(spec, (EventHandler, EventSpec)):
            specs = [call_event_handler(spec, args_spec or _default_args_spec)]
        elif isinstance(spec, type(lambda: None)):
            specs = call_event_fn(spec, args_spec or _default_args_spec)  # pyright: ignore [reportAssignmentType, reportArgumentType]
            if isinstance(specs, Var):
                msg = f"Invalid event spec: {specs}. Expected a list of EventSpecs."
                raise ValueError(msg)
        payloads.extend(format_event(s) for s in specs)

    return Var(
        f"{arg_def} => {{{constants.CompileVars.ADD_EVENTS}([{','.join(payloads)}])}}",
        _var_data=VarData(imports=constants.Imports.EVENTS),
    ).to(FunctionVar, EventChain)


def format_query_params(router_data: dict[str, Any]) -> dict[str, str]:
    """Convert back query params name to python-friendly case.

    Args:
        router_data: the router_data dict containing the query params

    Returns:
        The reformatted query params
    """
    params = router_data.get(constants.RouteVar.QUERY, {})
    return {k.replace("-", "_"): v for k, v in params.items()}


def sanitize_client_log_value(value: Any, max_length: int = 500) -> str:
    """Make a client-supplied value safe to write to backend logs.

    Args:
        value: The client-supplied value.
        max_length: Maximum length of the returned string.

    Returns:
        The value as a printable, length-bounded string with control characters
        (newlines, ANSI escapes) replaced by spaces and rich markup escaped, so
        a client cannot forge log lines, style backend output, or raise
        ``MarkupError`` when the value is printed through the console helpers.
    """
    text = value if isinstance(value, str) else str(value)
    # Slice before the per-character walk: clients can send arbitrarily long
    # values, and everything past max_length is discarded anyway.
    truncated = len(text) > max_length
    text = escape_markup(
        "".join(char if char.isprintable() else " " for char in text[:max_length])
    )
    if len(text) > max_length:
        # Escaping markup can push a value that just fit over the limit.
        truncated = True
    if truncated:
        suffix = "... (truncated)"
        text = text[: max_length - len(suffix)] + suffix
    return text


# Longest backend url a browser may report.
MAX_BACKEND_URL_LENGTH = 2048


def reported_backend_url(value: object) -> str:
    """Keep a backend url the browser reported only if it is shaped like one.

    The browser reports the ``URL.href`` of a directory: absolute, ASCII, free
    of whitespace, and with a path ending in ``/``, so an endpoint appends to
    it. A raw client can report anything, but only for its own connection or
    upload, so the shape is all there is to check.

    Args:
        value: The backend url the browser reported.

    Returns:
        The url, or "" when it is not an absolute http(s) directory url without
        credentials, query or fragment, of at most ``MAX_BACKEND_URL_LENGTH``
        characters.
    """
    if (
        not isinstance(value, str)
        or len(value) > MAX_BACKEND_URL_LENGTH
        or not value.isascii()
        or not value.isprintable()
        or any(char in value for char in " ?#")
    ):
        return ""
    try:
        parts = urllib.parse.urlsplit(value)
        parts.port  # noqa: B018 - raises for a port out of range.
    except ValueError:
        return ""
    if (
        parts.scheme not in ("http", "https")
        or not parts.hostname
        or "@" in parts.netloc
        or not parts.path.endswith("/")
    ):
        return ""
    return value


def format_state_name(state_name: str) -> str:
    """Format a state name, replacing dots with double underscore.

    This allows individual substates to be accessed independently as javascript vars
    without using dot notation.

    Args:
        state_name: The state name to format.

    Returns:
        The formatted state name.
    """
    return state_name.replace(".", "__")


# Every state local, var key and event name handed out under any resolver
# installed so far, so code built under an earlier one can be told from
# look-alike text.
_issued_state_locals: dict[str, weakref.WeakSet[type[BaseState]]] = {}
_issued_var_keys: weakref.WeakKeyDictionary[type[BaseState], dict[str, str]] = (
    weakref.WeakKeyDictionary()
)
_issued_event_handlers: dict[
    str, weakref.WeakKeyDictionary[type[BaseState], set[str]]
] = {}
# Whether an install may have changed a name after any was handed out; until
# then, compiled code cannot hold a stale one.
_renamed_after_issue = False


# The prefix of a renamed state's local; see ``format_state_local``.
_RENAMED_STATE_LOCAL_PREFIX = "$rx_"

# A state's local, in either shape ``format_state_local`` gives it, and the
# member read off it; a built-in ``module___ClassName`` name has the ``___``.
STATE_MEMBER_READ = re.compile(
    rf"(?<![\w$.])({re.escape(_RENAMED_STATE_LOCAL_PREFIX)}[\w$]+|[\w$]*___[\w$]*)"
    r"(?:\.([\w$]+))?"
)


def issued_states(local: str) -> Collection[type[BaseState]]:
    """Get every state a local was handed out for, under any resolver.

    Args:
        local: The local, as :func:`format_state_local` returns it.

    Returns:
        The states, none if the local was never handed out.
    """
    return _issued_state_locals.get(local, ())


def issued_var_keys(state_cls: type[BaseState]) -> Mapping[str, str]:
    """Get every key a state's vars were handed out under, by any resolver.

    Args:
        state_cls: The state.

    Returns:
        ``{key: var name}``, the name the key was last handed out for.
    """
    return _issued_var_keys.get(state_cls, {})


def issued_event_handlers(name: str) -> Mapping[type[BaseState], Collection[str]]:
    """Get every handler an event name was handed out for, under any resolver.

    Only :func:`format_event_handler` hands names out, to compiled code and to
    the wire; the registry's own keys do not count.

    Args:
        name: The full event name, as :func:`format_event_handler` returns it.

    Returns:
        ``{state: handler names}``, empty if the name was never handed out.
    """
    return _issued_event_handlers.get(name, {})


def _note_names_changed() -> None:
    """Record an install that may change names; see :func:`names_may_be_stale`."""
    global _renamed_after_issue
    if _issued_state_locals or _issued_var_keys or _issued_event_handlers:
        _renamed_after_issue = True


def names_may_be_stale() -> bool:
    """Whether an install may have changed a name after it was handed out.

    Returns:
        ``False`` while every name handed out is still the one in use.
    """
    return _renamed_after_issue


@cache
def format_state_local(state_cls: type[BaseState]) -> str:
    """Get the local JavaScript variable a component reads a state's context into.

    A resolver's names (e.g. minified ``a``) are short enough to clash with
    other identifiers in the component, so they get a prefix; the built-in
    ``module___ClassName`` names cannot clash and are used as they are.
    Cleared by :meth:`reflex_base.registry.RegistrationContext.set_name_resolver`.

    Args:
        state_cls: The state.

    Returns:
        The name of the local variable.
    """
    full_name = state_cls.get_full_name()
    local = format_state_name(full_name)
    if full_name != state_cls._get_default_full_name():
        local = f"{_RENAMED_STATE_LOCAL_PREFIX}{local}"
    _issued_state_locals.setdefault(local, weakref.WeakSet()).add(state_cls)
    return local


@cache
def format_var_key(state_cls: type[BaseState], var_name: str) -> str:
    """Get the key a state var goes by in deltas and in the compiled frontend.

    The one place a var's wire key is built. Cleared by
    :meth:`reflex_base.registry.RegistrationContext.set_name_resolver`.

    Args:
        state_cls: The state the var belongs to.
        var_name: The var's Python name.

    Returns:
        The var's resolved name, else ``var_name`` with the field marker.
    """
    ctx = RegistrationContext.try_get()
    resolved = (
        None if ctx is None else ctx.name_resolver.resolve_var_name(state_cls, var_name)
    )
    key = var_name + FIELD_MARKER if resolved is None else resolved
    _issued_var_keys.setdefault(state_cls, {})[key] = var_name
    return key


def var_key_order(key: str) -> tuple[str, str]:
    """Get the sort key that orders a state's values by the keys they go by.

    The key without its field marker, so the vars no resolver renamed sort by
    name. Code holding only the keys, like the compile cache, orders by it too.
    A renamed var's key can be the name of a var the resolver left alone, so the
    key itself breaks the tie.

    Args:
        key: The var's key, as :func:`format_var_key` returns it.

    Returns:
        The sort key.
    """
    return key.removesuffix(FIELD_MARKER), key


def format_state_var(state_cls: type[BaseState], var_name: str) -> str:
    """Get the JavaScript expression reading a state var in the compiled frontend.

    Args:
        state_cls: The state the var belongs to.
        var_name: The var's Python name.

    Returns:
        The var's key on the local its state's context value is read into.
    """
    return f"{format_state_local(state_cls)}.{format_var_key(state_cls, var_name)}"


# The marker Var.__format__ puts before a Var's expression in an f-string.
_VAR_MARKER = re.compile(
    re.escape(constants.REFLEX_VAR_OPENING_TAG)
    + ".*?"
    + re.escape(constants.REFLEX_VAR_CLOSING_TAG),
    flags=re.DOTALL,
)


def format_ref(ref: str) -> str:
    """Format a ref.

    A Var formatted into an f-string leaves a marker holding its hash, which
    changes from one run to the next; the marker is dropped and the Var's
    expression after it names the ref, so the name is the same in every build.

    Args:
        ref: The ref to format.

    Returns:
        The formatted ref.
    """
    ref = _VAR_MARKER.sub("", ref)
    # Replace all non-word characters with underscores.
    clean_ref = re.sub(r"[^\w]+", "_", ref)
    return f"ref_{clean_ref}"


def format_library_name(library_fullname: str | dict[str, Any]) -> str:
    """Format the name of a library.

    Args:
        library_fullname: The library reference, either as a string or a dictionary with a 'name' key.

    Returns:
        The name without the @version if it was part of the name

    Raises:
        KeyError: If library_fullname is a dictionary without a 'name' key.
        TypeError: If library_fullname or its 'name' value is not a string.
    """
    # If input is a dictionary, extract the 'name' key
    if isinstance(library_fullname, dict):
        if "name" not in library_fullname:
            msg = "Dictionary input must contain a 'name' key"
            raise KeyError(msg)
        library_fullname = library_fullname["name"]

    # Process the library name as a string
    if not isinstance(library_fullname, str):
        msg = "Library name must be a string"
        raise TypeError(msg)

    if library_fullname.startswith("https://"):
        return library_fullname

    lib, at, version = library_fullname.rpartition("@")
    if not lib:
        lib = at + version

    return lib


_serialize: Callable[[Any], Any] | None = None


def _get_serialize() -> Callable[[Any], Any]:
    """Get ``serializers.serialize``, importing it on first use.

    The import cannot live at module scope (``serializers`` imports this
    module), and repeating it per call is measurable on the compile path,
    so the resolved function is cached.

    Returns:
        The ``serializers.serialize`` callable.
    """
    global _serialize
    if _serialize is None:
        from reflex_base.utils import serializers

        _serialize = serializers.serialize
    return _serialize


@lru_cache
def _get_json_encoder(separators: tuple[str, str] | None) -> json.JSONEncoder:
    """Get the JSON encoder that serializes values with the Reflex serializers.

    ``json.dumps`` builds a new encoder on every call when given any option, which
    dominates the cost of small payloads. Encoders keep no state between calls, so
    one is shared per set of separators.

    Args:
        separators: The item and key separators, or None for the default ones.

    Returns:
        The shared encoder.
    """
    return json.JSONEncoder(
        ensure_ascii=False, default=_get_serialize(), separators=separators
    )


def json_dumps(obj: Any, separators: tuple[str, str] | None = None, **kwargs) -> str:
    """Takes an object and returns a jsonified string.

    Args:
        obj: The object to be serialized.
        separators: The item and key separators, as for json.dumps.
        kwargs: Additional keyword arguments to pass to json.dumps.

    Returns:
        A string
    """
    if not kwargs and (separators is None or isinstance(separators, tuple)):
        return _get_json_encoder(separators).encode(obj)

    kwargs.setdefault("ensure_ascii", False)
    kwargs.setdefault("default", _get_serialize())

    return json.dumps(obj, separators=separators, **kwargs)


def collect_form_dict_names(form_dict: dict[str, Any]) -> dict[str, Any]:
    """Collapse keys with consecutive suffixes into a single list value.

    Separators dash and underscore are removed, unless this would overwrite an existing key.

    Args:
        form_dict: The dict to collapse.

    Returns:
        The collapsed dict.
    """
    ending_digit_regex = re.compile(r"^(.*?)[_-]?(\d+)$")
    collapsed = {}
    for k in sorted(form_dict):
        m = ending_digit_regex.match(k)
        if m:
            collapsed.setdefault(m.group(1), []).append(form_dict[k])
    # collapsing never overwrites valid data from the form_dict
    collapsed.update(form_dict)
    return collapsed


def format_array_ref(refs: str, idx: Var | None) -> str:
    """Format a ref accessed by array.

    A Var formatted into an f-string leaves a marker holding its hash; like
    `format_ref`, the marker is dropped so the name is the same in every
    build.

    Args:
        refs : The ref array to access.
        idx : The index of the ref in the array.

    Returns:
        The formatted ref.
    """
    refs = _VAR_MARKER.sub("", refs)
    clean_ref = re.sub(r"[^\w]+", "_", refs)
    if idx is not None:
        return f"refs_{clean_ref}[{idx!s}]"
    return f"refs_{clean_ref}"


if TYPE_CHECKING:

    @deprecated("rx.data_editor fills in its column defaults itself.")
    def format_data_editor_column(col: str | dict) -> dict | Var:
        """Format a given column into the proper format (deprecated).

        Args:
            col: The column.

        Returns:
            The formatted column.
        """
        ...

else:

    def format_data_editor_column(col: str | dict):
        """Format a given column into the proper format (deprecated).

        Args:
            col: The column.

        Returns:
            The formatted column.

        Raises:
            ValueError: invalid type provided for column.
        """
        from reflex_base.vars import Var

        console.deprecate(
            feature_name="format_data_editor_column",
            reason="Upgrade reflex-components-dataeditor; rx.data_editor now fills in its column defaults itself.",
            deprecation_version="0.10.1",
            removal_version="1.0",
        )

        if isinstance(col, str):
            return {"title": col, "id": col.lower(), "type": "str"}

        if isinstance(col, (dict,)):
            if "id" not in col:
                col["id"] = col["title"].lower()
            if "type" not in col:
                col["type"] = "str"
            if "overlayIcon" not in col:
                col["overlayIcon"] = None
            return col

        if isinstance(col, Var):
            return col

        msg = f"unexpected type ({(type(col).__name__)}: {col}) for column header in data_editor"
        raise ValueError(msg)


def format_data_editor_cell(cell: Any):
    """Format a given data into a renderable cell for data_editor.

    Args:
        cell: The data to format.

    Returns:
        The formatted cell.
    """
    from reflex_base.vars.base import Var

    return {
        "kind": Var(_js_expr="GridCellKind.Text"),
        "data": cell,
    }
