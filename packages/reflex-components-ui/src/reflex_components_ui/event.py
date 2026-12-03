"""What a handler of rx.ui is told of a change: the details UI SDK gives it."""

from __future__ import annotations

import inspect
from collections.abc import Callable
from typing import TypedDict, get_args, get_type_hints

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
        return (*spec(ev_0), _details(ev_1))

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
