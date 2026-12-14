"""Stable fingerprints of page registrations, including factory arguments."""

from __future__ import annotations

import dataclasses
import functools
import hashlib
import marshal
import secrets
from types import FunctionType, MethodType, ModuleType
from typing import TYPE_CHECKING, Any

from reflex_base.components.component import BaseComponent
from reflex_base.event import EventHandler
from reflex_base.utils.format import json_dumps
from reflex_base.vars import Var

if TYPE_CHECKING:
    from collections.abc import Iterable

    from reflex_base.plugins import PageDefinition


def _stable_value(value: Any) -> Any:
    """Describe a registration value without relying on object identity or repr.

    Args:
        value: A page field or captured value.

    Returns:
        A JSON-compatible, type-tagged description.

    Raises:
        TypeError: The registration cannot safely be reused.
    """
    if value is None or type(value) in (str, int, float, bool):
        return value
    if isinstance(value, Var):
        return ["var", str(value)]
    if isinstance(value, BaseComponent):
        return ["component", value.render()]
    if type(value) is EventHandler:
        # A bound event's frontend identity is its owning state and handler.
        # Its cached type hints and state class are process-local objects.
        return [
            "event",
            value.state_full_name,
            _stable_value(value.fn),
            _stable_value(value.event_actions),
        ]
    if type(value) is dict:
        return [
            "dict",
            [(_stable_value(k), _stable_value(v)) for k, v in value.items()],
        ]
    if type(value) in (list, tuple):
        return [type(value).__name__, [_stable_value(item) for item in value]]
    if isinstance(value, ModuleType):
        # Module files are tracked by the import graph.
        return ["module", value.__name__]
    if isinstance(value, functools.partial):
        return [
            "partial",
            _stable_value(value.func),
            _stable_value(value.args),
            _stable_value(value.keywords),
        ]
    if isinstance(value, MethodType):
        return ["method", _stable_value(value.__func__), _stable_value(value.__self__)]
    if isinstance(value, FunctionType):
        # A named page's body is already a per-page dependency. Anonymous
        # functions inside add_page calls are excluded from the entrypoint
        # slice and can have identical names. Include their code explicitly.
        code = value.__code__
        return [
            "function",
            value.__module__,
            value.__qualname__,
            hashlib.sha256(marshal.dumps(code, 2)).hexdigest()
            if code.co_name == "<lambda>" or "<locals>" in code.co_qualname
            else None,
            _stable_value(value.__defaults__),
            _stable_value(value.__kwdefaults__),
            [_stable_value(cell.cell_contents) for cell in value.__closure__ or ()],
        ]
    if dataclasses.is_dataclass(value) and not isinstance(value, type):
        return [
            "record",
            type(value).__module__,
            type(value).__qualname__,
            [
                (field.name, _stable_value(getattr(value, field.name)))
                for field in dataclasses.fields(value)
            ],
        ]
    msg = "Opaque registration input"
    raise TypeError(msg)


def _registration_digest(page: PageDefinition) -> str:
    """Digest a registration or force a miss if it has no stable representation.

    Args:
        page: Page definition including its metadata and component.

    Returns:
        A SHA-256 digest, or a fresh nonce for opaque or cyclic registrations.
    """
    try:
        return hashlib.sha256(json_dumps(_stable_value(page)).encode()).hexdigest()
    except (TypeError, ValueError, RecursionError, AttributeError):
        # Repr can be identical across unrelated instances, and a constant
        # sentinel would match the previous build on the next reload.
        return secrets.token_hex(32)


def registration_digests(pages: Iterable[PageDefinition]) -> dict[str, str]:
    """Digest each page's registration before evaluating any pages.

    Args:
        pages: The page definitions.

    Returns:
        Each route's registration digest.
    """
    return {page.route: _registration_digest(page) for page in pages}
