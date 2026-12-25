"""Send the changed items of a large list or dict instead of the whole value.

A value that was sent whole gets a revision. The first in-place change after
that takes the revision away and keeps a shallow copy of the value, and only
sending the value again gives a new one. A change that is never sent therefore
leaves no revision behind, and the next update carries the whole value.
"""

from __future__ import annotations

import contextlib
import dataclasses
import functools
import hashlib
import logging
import random
from collections.abc import Callable, Iterable, Iterator, Mapping
from contextvars import ContextVar
from itertools import chain, compress, count
from operator import is_not
from typing import TYPE_CHECKING, Any, get_args, get_type_hints

from reflex_base import constants
from reflex_base.constants.state import FIELD_MARKER
from reflex_base.environment import environment
from reflex_base.utils.format import json_dumps
from reflex_base.utils.types import _MUTABLE_BUILTIN_TYPES, is_mutable_type

if TYPE_CHECKING:
    from reflex_base.state.node import StateNode
    from reflex_base.state.proxy import MutableProxy

logger = logging.getLogger(__name__)

# The instance dict key of the revisions, by var name. It is stored with the
# state, and only present once a browser that applies patches has hydrated.
_REVISIONS = "_patch_revisions"

# Values with fewer items are always sent whole.
_MIN_ITEMS = 50

# The largest share of the items a patch may carry.
_MAX_SHARE = 0.5

# In development, larger values are not checked for unrecorded changes: the check
# encodes every item.
_MAX_CHECKED_ITEMS = 10_000

# The values built into the current delta, for `confirm_sent`.
_sent: ContextVar[list[tuple[StateNode, str, Any]] | None] = ContextVar(
    "_sent", default=None
)

# Immutable item types. A tuple is not one: it may hold a mutable value.
_ATOMIC_TYPES = frozenset({str, int, float, bool, type(None)})


@dataclasses.dataclass(slots=True)
class PatchBase:
    """What the browser holds of a value that changed since it was sent."""

    # A shallow copy from before the first change, or None if the change cannot
    # be expressed as a patch.
    items: list[Any] | dict[Any, Any] | None
    # The revision the browser holds.
    revision: int
    # The items changed in place.
    touched: list[Any] = dataclasses.field(default_factory=list)


class _Outgoing:
    """The whole value of a var on its way to the browser, and its revision."""

    _revision: int
    _base: PatchBase | None

    def _wire_patch(self) -> list[Any] | None:
        """Get the patch to send in place of the whole value.

        Computed when the update is encoded, so a value that something edited on
        the way out is compared as it stands.

        Returns:
            The patch, or None to send the whole value.
        """
        base = self._base
        if base is None or base.items is None or not _is_patchable(self):
            return None
        changes = (
            _diff_dict(base.items, self, base.touched)
            if isinstance(self, dict) and isinstance(base.items, dict)
            else _diff_list(base.items, self, base.touched)  # pyright: ignore[reportArgumentType]
        )
        return None if changes is None else [base.revision, self._revision, *changes]

    def __reduce_ex__(self, protocol: Any) -> tuple[Any, ...]:
        """Pickle what the browser needs, for the app instance holding its socket.

        Args:
            protocol: The pickle protocol.

        Returns:
            How to rebuild the value or its patch.
        """
        if (patch := self._wire_patch()) is not None:
            return WirePatch, (patch,)
        plain = dict(self) if isinstance(self, dict) else list(self)  # pyright: ignore[reportArgumentType]
        return _outgoing, (plain, self._revision, None)


class OutgoingList(_Outgoing, list):
    """A list on its way to the browser."""


class OutgoingDict(_Outgoing, dict):
    """A dict on its way to the browser."""


@dataclasses.dataclass(frozen=True, slots=True)
class WirePatch:
    """A patch computed by another app instance."""

    patch: list[Any]


def _outgoing(
    value: list[Any] | dict[Any, Any], revision: int, base: PatchBase | None
) -> OutgoingList | OutgoingDict:
    """Copy a value for sending.

    Args:
        value: The value; its copy keeps later changes out of a waiting update.
        revision: The revision the browser holds once it has the value.
        base: What the browser holds now, if known.

    Returns:
        The copy carrying both.
    """
    out = OutgoingDict(value) if isinstance(value, dict) else OutgoingList(value)
    out._revision = revision
    out._base = base
    return out


def _leaf_types(hint: Any) -> Iterator[Any]:
    """Get the types an annotation is made of.

    Args:
        hint: The annotation.

    Yields:
        The types without arguments of their own.
    """
    if args := get_args(hint):
        for arg in args:
            yield from _leaf_types(arg)
    elif isinstance(hint, type):
        yield hint


@functools.cache
def _holds_own_type(row_type: type) -> bool:
    """Check whether the declared fields of a row type can lead back to it.

    A row held by another row, as in a tree, shows up in both, and a change
    recorded on one would leave the other outdated in the browser.

    Args:
        row_type: The type of the rows.

    Returns:
        Whether a row can hold another row, also if its fields cannot be read.
    """
    if issubclass(row_type, _MUTABLE_BUILTIN_TYPES):
        return False
    seen = {row_type}
    pending = [row_type]
    try:
        while pending:
            for hint in get_type_hints(pending.pop()).values():
                for leaf in _leaf_types(hint):
                    if leaf in seen or not is_mutable_type(leaf):
                        if leaf is row_type:
                            return True
                        continue
                    if issubclass(row_type, leaf) or issubclass(leaf, row_type):
                        return True
                    seen.add(leaf)
                    if not issubclass(leaf, _MUTABLE_BUILTIN_TYPES):
                        pending.append(leaf)
    except Exception:
        return True
    return False


def _is_patchable(value: Any) -> bool:
    """Check that every in-place change to the items of a value is recorded.

    Args:
        value: The list or dict.

    Returns:
        Whether its items are immutable scalars or tracked mutable values.
    """
    items = value.values() if isinstance(value, dict) else value
    return all(
        type_ in _ATOMIC_TYPES
        or (is_mutable_type(type_) and not _holds_own_type(type_))
        for type_ in set(map(type, items))
    )


def _diff_list(
    base: list[Any], items: list[Any], touched: Iterable[Any]
) -> tuple[list[Any] | None, dict[str, Any]] | None:
    """Describe the change between two lists that share their unchanged items.

    Items are compared by identity, which runs no user code and also finds the
    same item listed twice.

    Args:
        base: The list the browser holds.
        items: The current list.
        touched: Items changed in place.

    Returns:
        The replaced range as ``[start, removed, inserted]``, if any, and the
        other changed items by their index in the new list. None if the whole
        list is the better choice.
    """
    old_len, new_len = len(base), len(items)
    shared = min(old_len, new_len)
    start = next(compress(count(), map(is_not, base, items)), shared)
    left = shared - start
    tail = next(compress(count(), map(is_not, reversed(base), reversed(items))), left)
    tail = min(tail, left)
    removed, inserted = old_len - start - tail, new_len - start - tail
    splice, changed = None, {}
    if removed == inserted:
        end = start + inserted
        for i in compress(
            range(start, end), map(is_not, base[start:end], items[start:end])
        ):
            changed[str(i)] = items[i]
    else:
        splice = [start, removed, items[start : start + inserted]]
    if touched:
        ids = set(map(id, touched))
        if not ids.issubset(map(id, chain(items, base))):
            # Something inside an item changed, and no telling which.
            return None
        for i in compress(count(), map(ids.__contains__, map(id, items))):
            if splice is None or not start <= i < start + inserted:
                changed[str(i)] = items[i]
    carried = len(changed) + (inserted if splice else 0)
    return None if carried > _MAX_SHARE * new_len else (splice, changed)


def _diff_dict(
    base: dict[Any, Any], items: dict[Any, Any], touched: Iterable[Any]
) -> tuple[list[Any], dict[str, Any]] | None:
    """Describe the change between two dicts that share their unchanged values.

    Args:
        base: The dict the browser holds.
        items: The current dict.
        touched: Values changed in place.

    Returns:
        The removed keys and the changed values by key, or None if the whole
        dict is the better choice.
    """
    if any(type(key) is not str for key in items) or any(
        type(key) is not str for key in base
    ):
        return None
    removed = [key for key in base if key not in items]
    kept = [key for key in base if key in items] if removed else base
    # Mappings render in key order: kept keys first, then the new ones.
    if any(map(is_not, kept, items)) and list(kept) != list(items)[: len(kept)]:
        return None
    ids = set(map(id, touched))
    if not ids.issubset(map(id, chain(items.values(), base.values()))):
        return None
    changed = {
        key: value
        for key, value in items.items()
        if key not in base or base[key] is not value or id(value) in ids
    }
    if len(changed) + len(removed) > _MAX_SHARE * len(items):
        return None
    return removed, changed


def set_enabled(root: StateNode, enabled: bool) -> None:
    """Forget what the browser holds, and choose whether to send it patches.

    Args:
        root: The root of the states the browser is about to receive.
        enabled: Whether the browser applies patches.
    """
    # The root carries the choice, so only states that hold revisions are
    # written to storage again.
    if enabled != (_REVISIONS in vars(root)):
        root._was_touched = True
    _forget_all(root)
    if enabled:
        vars(root)[_REVISIONS] = {}


def _forget_all(state: StateNode) -> None:
    """Drop the revisions of a state and its substates.

    Args:
        state: The state.
    """
    if vars(state).pop(_REVISIONS, None):
        state._was_touched = True
    state._patch_bases.clear()
    state._patch_digests.clear()
    for substate in state.substates.values():
        _forget_all(substate)


def _revisions_of(state: StateNode) -> dict[str, int] | None:
    """Get the revisions of a state, starting them if its browser takes patches.

    Args:
        state: The state.

    Returns:
        The revisions by var name, or None if the state is always sent whole.
    """
    if (revisions := vars(state).get(_REVISIONS)) is not None:
        return revisions
    root = state
    while True:
        # A shared state serves several browsers from one instance.
        if hasattr(type(root), "_linked_from"):
            return None
        if root.parent_state is None:
            break
        root = root.parent_state
    if _REVISIONS not in vars(root):
        return None
    revisions = vars(state)[_REVISIONS] = {}
    return revisions


def forget(state: StateNode, name: str) -> None:
    """Send a var whole in its next update.

    Args:
        state: The state of the var.
        name: The name of the var.
    """
    if revisions := vars(state).get(_REVISIONS):
        revisions.pop(name, None)
    if (base := state._patch_bases.get(name)) is not None:
        base.items = None


def record_change(proxy: MutableProxy) -> None:
    """Record an in-place change just before it is made.

    Args:
        proxy: The proxy of the object about to change.
    """
    state, name = proxy._self_state, proxy._self_field_name
    bases = state._patch_bases
    revisions = vars(state).get(_REVISIONS)
    if not revisions and not bases:
        return
    value = vars(state).get(name)
    base = bases.get(name)
    revision = revisions.pop(name, None) if revisions else None
    if base is None and revision is not None:
        items = value.copy() if type(value) in (list, dict) else None
        base = bases[name] = PatchBase(items, revision)
    if base is None:
        return
    changed = proxy.__wrapped__
    if changed is value:
        return
    if len(proxy._self_path) <= 1:
        # An item, or something taken out of one, which the diff tells apart.
        base.touched.append(changed)
    else:
        # Two items can share a nested value, which changes both.
        base.items = None


def outgoing(state: StateNode, name: str, value: Any) -> Any:
    """Prepare the value of a changed var for its update.

    Args:
        state: The state of the var.
        name: The name of the var.
        value: The current value.

    Returns:
        A copy that can be sent as a patch, or the value itself.
    """
    if type(value) not in (list, dict):
        return value
    if (
        len(value) < _MIN_ITEMS
        or (revisions := _revisions_of(state)) is None
        # The browser also writes these to its storage as they arrive.
        or type(state)._is_client_storage(name)  # pyright: ignore[reportAttributeAccessIssue]
    ):
        forget(state, name)
        return value
    base = state._patch_bases.get(name)
    # A new sequence starts at random, so that a revision left over from an
    # earlier connection does not match by accident.
    revision = random.getrandbits(40) if base is None else base.revision + 1
    revisions[name] = revision
    state._was_touched = True
    if (
        len(value) <= _MAX_CHECKED_ITEMS
        and environment.REFLEX_ENV_MODE.get() != constants.Env.PROD
    ):
        _check_unrecorded(state, name, value, base)
    out = _outgoing(value, revision, base)
    if (sent := _sent.get()) is not None:
        sent.append((state, name, out))
    return out


@contextlib.contextmanager
def confirm_sent(deliver: bool) -> Iterator[Callable[[Mapping[str, Any]], None]]:
    """Match what a delta was built with against what is left of it.

    A ``get_delta`` override may drop or replace a value, which the browser then
    does not hold. Nor does it hold anything of a delta that failed to build.

    Args:
        deliver: Whether the delta built in this block is sent at all.

    Yields:
        A function to call with the finished delta.
    """
    sent: list[tuple[StateNode, str, Any]] | None = [] if deliver else None

    def confirm(delta: Mapping[str, Any]) -> None:
        for state, name, out in sent or ():
            values = delta.get(state.get_full_name())
            if values is None or values.get(name + FIELD_MARKER) is not out:
                forget(state, name)

    token = _sent.set(sent)
    try:
        yield confirm
    except BaseException:
        confirm({})
        raise
    finally:
        _sent.reset(token)


def _check_unrecorded(
    state: StateNode, name: str, value: Any, base: PatchBase | None
) -> None:
    """In development, find items that changed without being recorded.

    Such an item, changed through a reference taken before it was added to the
    state, would keep its old content in the browser.

    Args:
        state: The state of the var.
        name: The name of the var.
        value: The current value.
        base: What the browser holds; set to be sent whole if an item is found.
    """
    items = value.values() if isinstance(value, dict) else value
    digests = {
        id(item): hashlib.blake2b(json_dumps(item).encode(), digest_size=16).digest()
        for item in items
        if type(item) not in _ATOMIC_TYPES
    }
    known = state._patch_digests.get(name)
    state._patch_digests[name] = digests
    if known is None or base is None or base.items is None:
        return
    held = base.items.values() if isinstance(base.items, dict) else base.items
    recorded = set(map(id, base.touched))
    if any(
        digests.get(key, known.get(key)) != known.get(key)
        for key in set(map(id, held)) - recorded
    ):
        base.items = None
        logger.error(
            f"An item of `{state.get_full_name()}.{name}` changed without Reflex"
            " noticing, so the whole value is sent. In production the browser"
            " would keep showing the old item. Change items through the state,"
            f" like `self.{name}[i]`, or assign `self.{name}` again afterwards."
        )


def track_snapshot(root: StateNode, delta: dict[str, dict[str, Any]]) -> None:
    """Give the large values of a hydration snapshot a revision.

    Args:
        root: The root state.
        delta: The snapshot, whose values are replaced by copies.
    """
    prefix = root.get_full_name()
    for state_name, values in delta.items():
        path = state_name.removeprefix(prefix).split(".")[1:]
        state = root.get_substate(path) if path else root
        for key, value in values.items():
            name = key.removesuffix(FIELD_MARKER)
            if vars(state).get(name) is value:
                values[key] = outgoing(state, name, value)


def split_patches(
    delta: Mapping[str, Mapping[str, Any]],
) -> tuple[Mapping[str, Any], dict[str, Any], dict[str, Any]]:
    """Separate the values sent as patches from those sent whole.

    Args:
        delta: The delta of an update.

    Returns:
        The values sent whole, the patches, and the revisions of whole values.
    """
    patches: dict[str, dict[str, Any]] = {}
    revisions: dict[str, dict[str, int]] = {}
    for state_name, values in delta.items():
        for key, value in values.items():
            if isinstance(value, WirePatch):
                patch = value.patch
            elif not isinstance(value, _Outgoing):
                continue
            elif (patch := value._wire_patch()) is None:
                revisions.setdefault(state_name, {})[key] = value._revision
                continue
            patches.setdefault(state_name, {})[key] = patch
    if patches:
        delta = {
            state_name: whole
            for state_name, values in delta.items()
            if (
                whole := values
                if (sent := patches.get(state_name)) is None
                else {key: value for key, value in values.items() if key not in sent}
            )
        }
    return delta, patches, revisions
