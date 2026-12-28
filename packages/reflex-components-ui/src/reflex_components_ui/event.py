"""What a handler of rx.ui is told of a change: the details UI SDK gives it."""

from __future__ import annotations

import inspect
from collections.abc import Callable
from typing import Any, TypedDict, get_args, get_type_hints

from reflex_base.event import EventHandler
from reflex_base.vars.base import Var


class ChangeDetails(TypedDict):
    """What UI SDK says of a change, as a handler of rx.ui is given it.

    Attributes:
        reason: What asked for the change, such as ``"item-press"``,
            ``"escape-key"`` or ``"imperative"``.
        source: What the change came from: ``"keyboard"``, ``"mouse"``,
            ``"touch"``, ``"pen"``, ``"virtual"``, ``"programmatic"``, or
            ``"agent"`` for a step of the agent bridge.
    """

    reason: str
    source: str


def _details(details: Var) -> Var[ChangeDetails]:
    """Take from the details of a change what a handler is sent.

    Args:
        details: The details UI SDK passes, which hold the event and a
            function as well, neither of which can be sent.

    Returns:
        The reason and the source of the change.
    """
    return Var(
        f"({{ reason: {details!s}?.reason, source: {details!s}?.source }})",
        _var_type=ChangeDetails,
    )


def with_details(
    spec: Callable[..., tuple[Var, ...]],
) -> Callable[..., tuple[Var, ...]]:
    """Give an event of a change the details UI SDK says of it, after its value.

    A handler of the event may take the value alone, as before, or the
    details too: ``def handler(self, value: str, details: ChangeDetails)``.

    Args:
        spec: The event spec of the value.

    Returns:
        The event spec of the value and its details.
    """
    # The spec's own annotations, which a module with postponed annotations
    # holds as strings.
    hints = get_type_hints(spec)
    first = next(iter(inspect.signature(spec).parameters))
    value = inspect.Parameter(
        "ev_0", inspect.Parameter.POSITIONAL_OR_KEYWORD, annotation=hints[first]
    )
    returns = (*get_args(hints["return"]), Var[ChangeDetails])

    def inner(ev_0: Var, ev_1: Var) -> tuple[Var, ...]:
        """Pass on the value, then the details of the change.

        Args:
            ev_0: The value UI SDK calls back with.
            ev_1: The details of the change.

        Returns:
            What the spec passes of the value, then the details.
        """
        return (*spec(ev_0), _details(ev_1))

    inner.sends_details = True  # pyright: ignore[reportFunctionMemberAccess]

    inner.__signature__ = inspect.Signature(  # pyright: ignore[reportFunctionMemberAccess]
        parameters=[
            value,
            inspect.Parameter(
                "ev_1",
                inspect.Parameter.POSITIONAL_OR_KEYWORD,
                annotation=Var[ChangeDetails],
            ),
        ],
        return_annotation=tuple[returns],
    )
    inner.__annotations__ = {
        "ev_0": value.annotation,
        "ev_1": Var[ChangeDetails],
        "return": tuple[returns],
    }
    return inner


def _native_details(event: Var) -> Var[ChangeDetails]:
    """Say what a change of a native control came from.

    A click an agent's step dispatches says so; otherwise a click is from
    the pointer it names, and a key's click or an input from the keyboard.

    Args:
        event: The event React hands the handler of the change.

    Returns:
        The reason and the source of the change.
    """
    native = f"{event!s}?.nativeEvent"
    return Var(
        f'({{ reason: "change", source: {native}?.reflexUISource ?? '
        f'({native}?.detail === 0 ? "keyboard" : {native}?.pointerType || "mouse") }})',
        _var_type=ChangeDetails,
    )


def with_native_details(
    spec: Callable[..., tuple[Var, ...]],
) -> Callable[..., tuple[Var, ...]]:
    """Give an event of a change of a native control its details, after its value.

    The handler of a native checkbox, radio group or segmented control takes
    the details of the change as those of UI SDK do, ``source`` included:
    ``"agent"`` for a step of the agent bridge.

    Args:
        spec: The event spec of the value, from React's event.

    Returns:
        The event spec of the value and its details.
    """
    hints = get_type_hints(spec)
    first = next(iter(inspect.signature(spec).parameters))
    event = inspect.Parameter(
        "e", inspect.Parameter.POSITIONAL_OR_KEYWORD, annotation=hints[first]
    )
    returns = (*get_args(hints["return"]), Var[ChangeDetails])

    def inner(e: Var) -> tuple[Var, ...]:
        """Pass on the value of a native event, then the details of the change.

        Args:
            e: The native event.

        Returns:
            What the spec passes of the event, then the details.
        """
        return (*spec(e), _native_details(e))

    inner.sends_details = True  # pyright: ignore[reportFunctionMemberAccess]

    inner.__signature__ = inspect.Signature(  # pyright: ignore[reportFunctionMemberAccess]
        parameters=[event], return_annotation=tuple[returns]
    )
    inner.__annotations__ = {"e": event.annotation, "return": tuple[returns]}
    return inner


def takes_details(handler: EventHandler) -> bool:
    """Whether a handler of a change is given its details after its value.

    The details go to the parameter after the value, unless it has a default
    and is not annotated ``ChangeDetails`` or ``ChangeDetails | None``: a
    handler such as ``def set_name(self, value: str, strip: bool = True)``
    keeps its default.

    Args:
        handler: The handler, not called.

    Returns:
        False when the parameter after the value is one of the handler's own.
    """
    parameters = list(handler._parameters.values())[
        1 if handler.state is not None else 0 :
    ]
    if len(parameters) < 2:
        return True
    second = parameters[1]
    if second.default is inspect.Parameter.empty:
        return True
    hint = handler._get_type_hints().get(second.name)
    return hint is ChangeDetails or ChangeDetails in get_args(hint)


def value_only(handler: Any) -> Any:
    """Give a handler a change sends no details to the value alone.

    Args:
        handler: What a trigger whose spec sends the details is given: a
            handler, a list of them, or anything else.

    Returns:
        A handler that takes the details as it is, else a function of the
        value and the details that calls it with the value.
    """
    if isinstance(handler, (list, tuple)):
        return type(handler)(value_only(item) for item in handler)
    if isinstance(handler, EventHandler) and not takes_details(handler):
        return lambda value, details: handler(value)
    return handler
