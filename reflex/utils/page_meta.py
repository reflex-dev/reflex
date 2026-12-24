"""Server-side page metadata resolution and HTML head injection."""

from __future__ import annotations

import asyncio
import contextvars
import html
import inspect
import logging
import re
import threading
from collections import deque
from collections.abc import Callable, Mapping, Sequence
from concurrent.futures import ThreadPoolExecutor
from typing import TYPE_CHECKING, Any, TypeVar

from reflex_base import constants
from reflex_base.components.component import Component
from reflex_base.constants.state import FIELD_MARKER
from reflex_base.event import EventCallback, EventHandler, EventSpec
from reflex_base.utils.format import make_default_page_title
from reflex_base.vars.base import LiteralVar, Var
from reflex_base.vars.sequence import ConcatVarOperation

from reflex.route import extract_route_params
from reflex.utils.misc import is_page_meta_set

if TYPE_CHECKING:
    from starlette.types import Scope

    from reflex.app import App, UnevaluatedPage
    from reflex.state import BaseState

logger = logging.getLogger(__name__)

_RAW_HTML_BLOCK_PATTERN = (
    r"<!--.*?-->|"
    r"<script\b[^>]*>.*?</script(?:>|[\s/][^>]*>)|"
    r"<style\b[^>]*>.*?</style(?:>|[\s/][^>]*>)"
)
_HEAD_CLOSE_SCAN_RE = re.compile(
    rf"{_RAW_HTML_BLOCK_PATTERN}|(</head(?:>|[\s/][^>]*>))",
    re.IGNORECASE | re.DOTALL,
)
_RAW_HTML_BLOCK_RE = re.compile(
    _RAW_HTML_BLOCK_PATTERN,
    re.IGNORECASE | re.DOTALL,
)
_TITLE_TAG_RE = re.compile(r"<title\b[^>]*>.*?</title>", re.IGNORECASE | re.DOTALL)
_META_TAG_RE = re.compile(r"<meta\b[^>]*>", re.IGNORECASE)
_META_ON_LOAD_TIMEOUT_SECONDS = 5.0
_META_SYNC_MAX_WORKERS = 4
_UNRESOLVED = object()
_meta_sync_lock = threading.Lock()
_meta_sync_executor: ThreadPoolExecutor | None = None
_meta_sync_semaphore = threading.Semaphore(_META_SYNC_MAX_WORKERS)
_T = TypeVar("_T")


def _get_meta_sync_executor() -> ThreadPoolExecutor:
    """Return the lazily initialized bounded executor for sync metadata handlers.

    Returns:
        The shared ``ThreadPoolExecutor``.
    """
    global _meta_sync_executor
    if _meta_sync_executor is None:
        with _meta_sync_lock:
            if _meta_sync_executor is None:
                _meta_sync_executor = ThreadPoolExecutor(
                    max_workers=_META_SYNC_MAX_WORKERS,
                    thread_name_prefix="reflex-meta-on-load",
                )
    return _meta_sync_executor


async def _run_in_meta_sync_pool(
    fn: Callable[[], _T],
    *,
    route: str,
    label: str,
) -> tuple[bool, _T | None]:
    """Run a synchronous callable in the bounded metadata worker pool.

    Uses a non-blocking semaphore so timed-out worker threads still count
    against capacity until they exit, preventing unbounded queueing or thread
    creation.

    Args:
        fn: The zero-argument synchronous callable to run.
        route: The matched route pattern (for logging).
        label: Human-readable handler label (for logging).

    Returns:
        ``(acquired, result)``. ``acquired`` is False when all worker slots are
        occupied and the call was skipped.
    """
    if not _meta_sync_semaphore.acquire(blocking=False):
        logger.warning(
            f"Metadata on_load sync worker capacity ({_META_SYNC_MAX_WORKERS}) "
            f"exhausted while running {label} for route {route!r}; falling back."
        )
        return False, None

    context = contextvars.copy_context()

    try:
        future = _get_meta_sync_executor().submit(context.run, fn)
    except Exception as err:
        _meta_sync_semaphore.release()
        logger.warning(
            f"Failed to submit {label} for route {route!r} "
            f"during metadata resolution: {err}"
        )
        return False, None

    future.add_done_callback(lambda _: _meta_sync_semaphore.release())
    return True, await asyncio.wrap_future(future)


_ATTR_RE = re.compile(
    r"""([a-zA-Z_:][-a-zA-Z0-9_:.]*)\s*=\s*(?:"([^"]*)"|'([^']*)'|([^\s"'=<>`]+))"""
)


def _contains_var(value: Any) -> bool:
    """Return whether a metadata value is or contains a Reflex Var.

    Args:
        value: A metadata value (str, Var, or None).

    Returns:
        True if the value depends on a Reflex Var.
    """
    if value is None:
        return False
    if isinstance(value, Var):
        return not isinstance(value, LiteralVar)
    if isinstance(value, str):
        if constants.REFLEX_VAR_OPENING_TAG not in value:
            return False
        return not isinstance(Var.create(value), LiteralVar)
    return False


def page_has_dynamic_meta(page: UnevaluatedPage) -> bool:
    """Check whether any metadata field on a page depends on a Reflex Var.

    Args:
        page: The unevaluated page definition.

    Returns:
        True if title, description, image, or any meta entry contains a Var.
    """
    if (
        _contains_var(page.title)
        or _contains_var(page.description)
        or _contains_var(page.image)
    ):
        return True

    for item in page.meta:
        if isinstance(item, Mapping):
            if any(_contains_var(v) for v in item.values()):
                return True
        elif isinstance(item, Component):
            for prop_name in ("content", "name", "property", "http_equiv", "char_set"):
                if _contains_var(getattr(item, prop_name, None)):
                    return True
    return False


def _eval_meta_value(value: Any, root_state: BaseState | None) -> str | None:
    """Evaluate a static or state-backed metadata value to a string.

    Args:
        value: The metadata value (str, LiteralVar, ConcatVarOperation, or state Var).
        root_state: An initialized root state instance, or None if not needed.

    Returns:
        The resolved string value, or None if it cannot be resolved server-side.
    """
    if value is None:
        return None
    if isinstance(value, str):
        if constants.REFLEX_VAR_OPENING_TAG not in value:
            return value
        var = Var.create(value)
        if isinstance(var, LiteralVar):
            return value
        value = var

    if isinstance(value, LiteralVar):
        return "" if value._var_value is None else str(value._var_value)

    if isinstance(value, ConcatVarOperation):
        parts: list[str] = []
        for item in value._var_value:
            resolved = _eval_meta_value(item, root_state)
            if resolved is None:
                return None
            parts.append(resolved)
        return "".join(parts)

    if isinstance(value, Var) and root_state is not None:
        var_data = value._get_all_var_data()
        if var_data and len(var_data.field_dependencies) == 1:
            state_name, fields = next(iter(var_data.field_dependencies.items()))
            if len(fields) == 1:
                field_name = fields[0]
                base_var = getattr(value, "_original", value)
                if base_var._js_expr.endswith(f".{field_name}{FIELD_MARKER}"):
                    if state_name == root_state.get_full_name():
                        substate = root_state
                    else:
                        substate = root_state.get_substate(state_name.split("."))
                    resolved = getattr(substate, field_name)
                    return "" if resolved is None else str(resolved)
    return None


def _eval_event_arg(value: Any, root_state: BaseState | None) -> Any:
    """Evaluate an EventSpec argument while preserving its Python type.

    Args:
        value: The raw or Var-wrapped event argument.
        root_state: An initialized root state instance, or None if not needed.

    Returns:
        The resolved Python value, or ``_UNRESOLVED`` if it cannot be
        resolved server-side.
    """
    if isinstance(value, str):
        if constants.REFLEX_VAR_OPENING_TAG not in value:
            return value
        var = Var.create(value)
        if isinstance(var, LiteralVar):
            return value
        value = var

    if not isinstance(value, Var):
        return value

    if isinstance(value, LiteralVar):
        return value._var_value

    if isinstance(value, ConcatVarOperation):
        parts: list[str] = []
        for item in value._var_value:
            resolved = _eval_event_arg(item, root_state)
            if resolved is _UNRESOLVED:
                return _UNRESOLVED
            parts.append("" if resolved is None else str(resolved))
        return "".join(parts)

    if root_state is not None:
        var_data = value._get_all_var_data()
        if var_data and len(var_data.field_dependencies) == 1:
            state_name, fields = next(iter(var_data.field_dependencies.items()))
            if len(fields) == 1:
                field_name = fields[0]
                base_var = getattr(value, "_original", value)
                if base_var._js_expr.endswith(f".{field_name}{FIELD_MARKER}"):
                    if state_name == root_state.get_full_name():
                        substate = root_state
                    else:
                        substate = root_state.get_substate(state_name.split("."))
                    return getattr(substate, field_name)
    return _UNRESOLVED


def _decode_scope_headers(scope: Scope) -> dict[str, str]:
    """Decode ASGI scope headers into a lowercase-keyed dict.

    Args:
        scope: The ASGI request scope.

    Returns:
        Decoded HTTP headers.
    """
    headers: dict[str, str] = {}
    for raw_key, raw_val in scope.get("headers", ()):
        key = raw_key.decode("latin-1").lower()
        val = raw_val.decode("latin-1")
        if key in headers:
            headers[key] = f"{headers[key]}, {val}"
        else:
            headers[key] = val
    return headers


def _build_router_data(
    route: str,
    request_path: str,
    scope: Scope,
) -> dict[str, Any]:
    """Construct router_data for an ephemeral server-side metadata state.

    Args:
        route: The matched route pattern (e.g. ``"/page/[slug]"``).
        request_path: The request path relative to ``frontend_path``.
        scope: The ASGI request scope.

    Returns:
        A router_data dictionary compatible with ``BaseState._update_router_vars``.
    """
    from urllib.parse import parse_qs

    headers = _decode_scope_headers(scope)
    scheme = scope.get("scheme", "http")
    host = headers.get("host", "")
    if host and "origin" not in headers:
        headers["origin"] = f"{scheme}://{host}"

    query_string = scope.get("query_string", b"").decode("latin-1")
    query_params: dict[str, Any] = {
        k: v[0] if len(v) == 1 else v
        for k, v in parse_qs(query_string, keep_blank_values=True).items()
    }
    route_params = extract_route_params(route, request_path)
    merged_params = {**query_params, **route_params}

    return {
        constants.RouteVar.PATH: route,
        constants.RouteVar.ORIGIN: request_path,
        constants.RouteVar.QUERY: merged_params,
        constants.RouteVar.HEADERS: headers,
    }


def _enqueue_returned_events(
    queue: deque[Any],
    result: Any,
    remaining_budget: int,
) -> int:
    """Enqueue returned or yielded follow-up events within ``remaining_budget``.

    Args:
        queue: The pending event queue.
        result: A handler return or yielded value.
        remaining_budget: Maximum number of additional events allowed.

    Returns:
        Updated remaining budget.
    """
    if result is None or remaining_budget <= 0:
        return remaining_budget
    items = (
        result
        if isinstance(result, Sequence) and not isinstance(result, (str, bytes))
        else (result,)
    )
    for item in items:
        if remaining_budget <= 0:
            break
        if isinstance(item, (EventSpec, EventHandler, EventCallback)):
            queue.append(item)
            remaining_budget -= 1
    return remaining_budget


async def _run_on_load_for_meta(
    app: App,
    root_state: BaseState,
    route: str,
    timeout_seconds: float | None = None,
) -> bool:
    """Execute a route's on_load handlers on an ephemeral state.

    Supports sync/async functions, generators/async generators, chained
    EventSpecs/EventHandlers, and EventCallbacks, bounded by ``timeout_seconds``.
    Errors are logged and swallowed; timeouts or exhausted worker capacity
    return ``False`` so the caller abandons ``root_state`` instead of reading
    from a state that a worker thread may still be mutating.

    Args:
        app: The Reflex App instance.
        root_state: The ephemeral root state.
        route: The matched route pattern.
        timeout_seconds: Maximum total seconds allowed for on_load execution.

    Returns:
        True if all on_load handlers completed (or none existed), False if
        execution timed out or was skipped due to exhausted worker capacity.
    """
    initial_events = app._load_events.get(route, ())
    if not initial_events:
        return True

    aborted = False

    async def _execute() -> None:
        nonlocal aborted
        queue: deque[Any] = deque(initial_events)
        budget = 32
        while queue and budget > 0:
            load_event = queue.popleft()
            if isinstance(load_event, EventSpec):
                handler = load_event.handler
                resolved_args: list[Any] = []
                unresolved_arg = False
                for arg_name, arg_val in load_event.args:
                    resolved = _eval_event_arg(arg_val, root_state)
                    if resolved is _UNRESOLVED:
                        logger.warning(
                            f"Skipping chained event {handler.fn.__qualname__} "
                            f"for route {route!r}: cannot resolve argument "
                            f"{arg_name!r} server-side."
                        )
                        unresolved_arg = True
                        break
                    resolved_args.append(resolved)
                if unresolved_arg:
                    continue
                args = tuple(resolved_args)
            elif isinstance(load_event, EventHandler):
                handler = load_event
                args = ()
            elif isinstance(load_event, EventCallback):
                try:
                    cb_func = getattr(load_event, "func", load_event)
                    if inspect.iscoroutinefunction(cb_func):
                        cb_result = await load_event()
                    else:
                        acquired, cb_result = await _run_in_meta_sync_pool(
                            load_event,
                            route=route,
                            label="on_load callback",
                        )
                        if not acquired:
                            aborted = True
                            return
                        if inspect.isawaitable(cb_result):
                            cb_result = await cb_result
                    budget = _enqueue_returned_events(queue, cb_result, budget)
                except Exception as err:
                    logger.warning(
                        f"Failed to run on_load callback for route {route!r} "
                        f"during metadata resolution: {err}"
                    )
                continue
            else:
                continue

            if handler.state is None:
                continue

            try:
                state_name = handler.state.get_full_name()
                if state_name == root_state.get_full_name():
                    target_state = root_state
                else:
                    target_state = root_state.get_substate(state_name.split("."))

                if inspect.iscoroutinefunction(
                    handler.fn
                ) or inspect.isasyncgenfunction(handler.fn):
                    result = handler.fn(target_state, *args)
                    if inspect.isasyncgen(result):
                        async for yielded in result:
                            budget = _enqueue_returned_events(queue, yielded, budget)
                    elif inspect.isawaitable(result):
                        awaited = await result
                        budget = _enqueue_returned_events(queue, awaited, budget)
                    else:
                        budget = _enqueue_returned_events(queue, result, budget)
                else:

                    def _invoke_sync(
                        fn: Callable[..., Any] = handler.fn,
                        state: BaseState = target_state,
                        call_args: tuple[Any, ...] = args,
                    ) -> tuple[str, Any]:
                        res = fn(state, *call_args)
                        if inspect.isgenerator(res):
                            return ("gen", list(res))
                        if inspect.isawaitable(res) or inspect.isasyncgen(res):
                            return ("async", res)
                        return ("value", res)

                    acquired, sync_outcome = await _run_in_meta_sync_pool(
                        _invoke_sync,
                        route=route,
                        label=getattr(handler.fn, "__qualname__", repr(handler.fn)),
                    )
                    if not acquired or sync_outcome is None:
                        aborted = True
                        return
                    kind, payload = sync_outcome
                    if kind == "gen":
                        for yielded in payload:
                            budget = _enqueue_returned_events(queue, yielded, budget)
                    elif kind == "async":
                        if inspect.isasyncgen(payload):
                            async for yielded in payload:
                                budget = _enqueue_returned_events(
                                    queue, yielded, budget
                                )
                        elif inspect.isawaitable(payload):
                            awaited = await payload
                            budget = _enqueue_returned_events(queue, awaited, budget)
                    else:
                        budget = _enqueue_returned_events(queue, payload, budget)
            except Exception as err:
                logger.warning(
                    f"Failed to run on_load handler {handler.fn.__qualname__} "
                    f"for route {route!r} during metadata resolution: {err}"
                )

    effective_timeout = (
        _META_ON_LOAD_TIMEOUT_SECONDS if timeout_seconds is None else timeout_seconds
    )
    try:
        await asyncio.wait_for(_execute(), timeout=effective_timeout)
    except TimeoutError:
        logger.warning(
            f"Timed out after {effective_timeout}s running on_load handlers "
            f"for route {route!r} during metadata resolution."
        )
        return False
    return not aborted


def _parse_meta_attrs(tag: str) -> dict[str, str]:
    """Parse HTML attributes from a ``<meta ...>`` tag.

    Args:
        tag: The raw ``<meta ...>`` tag string.

    Returns:
        Lowercase attribute name to unescaped value mapping.
    """
    attrs: dict[str, str] = {}
    for match in _ATTR_RE.finditer(tag):
        key = match.group(1).lower()
        val = (
            match.group(2)
            if match.group(2) is not None
            else (
                match.group(3) if match.group(3) is not None else (match.group(4) or "")
            )
        )
        attrs[key] = html.unescape(val)
    return attrs


def _format_meta_tag(attrs: Mapping[str, str]) -> str:
    """Format an HTML ``<meta .../>`` tag with escaped attribute values.

    Args:
        attrs: Attribute name-value pairs.

    Returns:
        The formatted ``<meta .../>`` tag.
    """
    parts = [
        f'{html.escape(str(k), quote=True)}="{html.escape(str(v), quote=True)}"'
        for k, v in attrs.items()
    ]
    return f"<meta {' '.join(parts)}/>"


def _find_head_close_index(html_text: str) -> int | None:
    """Find the index of the closing ``</head>`` tag outside scripts, styles, and comments.

    Args:
        html_text: The full HTML document.

    Returns:
        The character offset of ``</head>``, or None if not found.
    """
    for match in _HEAD_CLOSE_SCAN_RE.finditer(html_text):
        if match.group(1) is not None:
            return match.start(1)
    return None


def _sub_outside_raw_blocks(
    pattern: re.Pattern[str],
    repl: Any,
    html_text: str,
    *,
    count: int = 0,
) -> str:
    """Apply ``pattern.sub`` only to HTML outside comments, ``<script>``, and ``<style>``.

    Args:
        pattern: The regex pattern to substitute.
        repl: Replacement string or callable.
        html_text: Input HTML fragment.
        count: Maximum number of replacements (0 for unlimited).

    Returns:
        Updated HTML fragment.
    """
    parts: list[str] = []
    pos = 0
    remaining = count
    for raw_match in _RAW_HTML_BLOCK_RE.finditer(html_text):
        chunk = html_text[pos : raw_match.start()]
        if chunk and (count == 0 or remaining > 0):
            chunk, n = pattern.subn(repl, chunk, count=remaining if count > 0 else 0)
            if count > 0:
                remaining -= n
        parts.extend((chunk, raw_match.group(0)))
        pos = raw_match.end()
    tail = html_text[pos:]
    if tail and (count == 0 or remaining > 0):
        tail = pattern.sub(repl, tail, count=remaining if count > 0 else 0)
    parts.append(tail)
    return "".join(parts)


def _replace_or_remove_meta(
    head_html: str,
    *,
    key_attr: str,
    key_val: str,
    replacement: str | None,
) -> tuple[str, bool]:
    """Replace or remove a matching ``<meta>`` tag in ``head_html``.

    Args:
        head_html: The HTML substring up to ``</head>``.
        key_attr: Attribute name to match (e.g. ``"name"`` or ``"property"``).
        key_val: Attribute value to match (case-insensitive).
        replacement: Replacement tag string, or None to remove matching tags.

    Returns:
        A tuple of ``(updated_head_html, replaced_any)``.
    """
    replaced = False

    def _repl(match: re.Match[str]) -> str:
        nonlocal replaced
        attrs = _parse_meta_attrs(match.group(0))
        if attrs.get(key_attr, "").lower() == key_val.lower():
            if not replaced and replacement is not None:
                replaced = True
                return replacement
            return ""
        return match.group(0)

    return _sub_outside_raw_blocks(_META_TAG_RE, _repl, head_html), replaced


def inject_html_meta(
    html_text: str,
    *,
    title: str | None = None,
    description: str | None = None,
    image: str | None = None,
    meta_tags: Sequence[Mapping[str, str]] = (),
    is_fallback: bool = False,
) -> str:
    """Inject or update page metadata tags in an HTML document's ``<head>``.

    Args:
        html_text: The original HTML document.
        title: Resolved page title, or None to leave untouched.
        description: Resolved page description, or None.
        image: Resolved ``og:image`` URL, or None.
        meta_tags: Additional resolved ``<meta>`` attribute dicts.
        is_fallback: Whether ``html_text`` came from ``404.html`` as an SPA
            fallback for a dynamic route.

    Returns:
        The updated HTML document.
    """
    head_close_idx = _find_head_close_index(html_text)
    if head_close_idx is None:
        return html_text

    head_html = html_text[:head_close_idx]
    rest_html = html_text[head_close_idx:]
    appended: list[str] = []

    overridden_names = {attrs["name"].lower() for attrs in meta_tags if "name" in attrs}
    overridden_props = {
        attrs["property"].lower() for attrs in meta_tags if "property" in attrs
    }

    if title is not None:
        title_tag = f"<title>{html.escape(title)}</title>"
        updated_head = _sub_outside_raw_blocks(
            _TITLE_TAG_RE, lambda _: title_tag, head_html, count=1
        )
        if updated_head != head_html or _TITLE_TAG_RE.search(
            _RAW_HTML_BLOCK_RE.sub("", head_html)
        ):
            head_html = updated_head
        else:
            appended.append(title_tag)

    if description is not None and "description" not in overridden_names:
        desc_tag = _format_meta_tag({"name": "description", "content": description})
        head_html, replaced = _replace_or_remove_meta(
            head_html, key_attr="name", key_val="description", replacement=desc_tag
        )
        if not replaced:
            appended.append(desc_tag)
    elif is_fallback or "description" in overridden_names:
        head_html, _ = _replace_or_remove_meta(
            head_html, key_attr="name", key_val="description", replacement=None
        )

    if image is not None and "og:image" not in overridden_props:
        img_tag = _format_meta_tag({"property": "og:image", "content": image})
        head_html, replaced = _replace_or_remove_meta(
            head_html, key_attr="property", key_val="og:image", replacement=img_tag
        )
        if not replaced:
            appended.append(img_tag)
    elif "og:image" in overridden_props:
        head_html, _ = _replace_or_remove_meta(
            head_html, key_attr="property", key_val="og:image", replacement=None
        )

    cleared_keys: set[tuple[str, str]] = set()
    for attrs in meta_tags:
        if not attrs:
            continue
        for key_attr in ("name", "property"):
            if key_val := attrs.get(key_attr):
                key = (key_attr, key_val.lower())
                if key not in cleared_keys:
                    cleared_keys.add(key)
                    head_html, _ = _replace_or_remove_meta(
                        head_html,
                        key_attr=key_attr,
                        key_val=key_val,
                        replacement=None,
                    )
                break
        appended.append(_format_meta_tag(attrs))

    if appended:
        head_html = head_html + "".join(appended)

    return head_html + rest_html


def _extract_meta_tag_attrs(
    item: Mapping[str, Any] | Component,
    root_state: BaseState | None,
) -> dict[str, str] | None:
    """Resolve a single ``meta`` entry (dict or Meta component) to HTML attributes.

    Args:
        item: A dict of meta attributes or a ``Meta`` component.
        root_state: An initialized root state, or None.

    Returns:
        Resolved HTML attribute dict, or None if it cannot be resolved.
    """
    if isinstance(item, Mapping):
        resolved: dict[str, str] = {}
        for k, v in item.items():
            val = _eval_meta_value(v, root_state)
            if val is None:
                return None
            resolved[str(k)] = val
        return resolved

    if isinstance(item, Component):
        prop_map = {
            "char_set": "charset",
            "http_equiv": "http-equiv",
            "name": "name",
            "property": "property",
            "content": "content",
        }
        resolved = {}
        for py_attr, html_attr in prop_map.items():
            raw_val = getattr(item, py_attr, None)
            if raw_val is not None:
                val = _eval_meta_value(raw_val, root_state)
                if val is None:
                    return None
                resolved[html_attr] = val
        return resolved

    return None


async def resolve_page_html_meta(
    app: App,
    app_name: str,
    request_path: str,
    route: str,
    html_text: str,
    scope: Scope,
    is_fallback: bool,
) -> str | None:
    """Resolve page metadata for an HTTP request and inject it into the HTML.

    Args:
        app: The Reflex App instance.
        app_name: The configured app name for default page titles.
        request_path: The request path relative to ``frontend_path``.
        route: The matched route pattern.
        html_text: The HTML document read from disk.
        scope: The ASGI request scope.
        is_fallback: Whether ``html_text`` is the ``404.html`` SPA fallback.

    Returns:
        Updated HTML string, or None when no transformation is needed.
    """
    page = app._unevaluated_pages.get(route)
    if page is None:
        return None

    has_dynamic = page_has_dynamic_meta(page)
    if not is_fallback and not has_dynamic:
        return None

    root_state: BaseState | None = None
    if has_dynamic and app._state is not None:
        root_state = app._state(_reflex_internal_init=True)
        router_data = _build_router_data(route, request_path, scope)
        root_state._update_router_vars(router_data, {})
        completed = await _run_on_load_for_meta(app, root_state, route)
        if not completed:
            # Abandon the state passed to a timed-out or skipped worker thread
            # and build a fresh state for fallback evaluation so the event loop
            # never reads fields concurrently with a still-running worker.
            root_state = app._state(_reflex_internal_init=True)
            root_state._update_router_vars(router_data, {})

    raw_title = (
        page.title
        if is_page_meta_set(page.title)
        else make_default_page_title(app_name, route)
    )
    resolved_title = _eval_meta_value(raw_title, root_state)
    if resolved_title is None and is_fallback:
        resolved_title = make_default_page_title(app_name, route)

    resolved_description = (
        _eval_meta_value(page.description, root_state)
        if is_page_meta_set(page.description)
        else None
    )
    resolved_image = (
        _eval_meta_value(page.image, root_state)
        if is_page_meta_set(page.image)
        else None
    )

    resolved_meta: list[dict[str, str]] = []
    for item in page.meta:
        attrs = _extract_meta_tag_attrs(item, root_state)
        if attrs:
            resolved_meta.append(attrs)

    return inject_html_meta(
        html_text,
        title=resolved_title,
        description=resolved_description,
        image=resolved_image,
        meta_tags=resolved_meta,
        is_fallback=is_fallback,
    )
