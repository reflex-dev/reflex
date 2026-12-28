"""Send the changed items of a large list or dict instead of the whole value.

A value that was sent whole gets a revision. The first in-place change after
that takes the revision away and keeps a shallow copy of the value, and only
sending the value again gives a new one. A change that is never sent therefore
leaves no revision behind, and the next update carries the whole value.
"""

from __future__ import annotations

import contextlib
import copy
import dataclasses
import hashlib
import logging
import secrets
from collections.abc import Collection, Iterable, Iterator, Mapping, Sequence
from contextvars import ContextVar
from itertools import chain, compress, count
from operator import is_, is_not, methodcaller
from typing import TYPE_CHECKING, Any

from typing_extensions import TypeIs

from reflex_base import constants
from reflex_base.constants.state import FIELD_MARKER
from reflex_base.environment import environment
from reflex_base.utils.format import json_dumps
from reflex_base.utils.types import is_mutable_type

if TYPE_CHECKING:
    from reflex_base.state.node import StateNode
    from reflex_base.state.proxy import MutableProxy

logger = logging.getLogger(__name__)

# The instance dict key of the revisions, by var name. It is stored with the
# state, and only present once a browser that applies patches has hydrated. No
# field of an app can have this name.
REVISIONS_KEY = "$patch_revisions"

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
    # The objects taken out or put in, which may have changed in between.
    moved: list[Any] = dataclasses.field(default_factory=list)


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
            _diff_dict(base.items, self, base.touched, base.moved)
            if isinstance(self, dict) and isinstance(base.items, dict)
            else _diff_list(base.items, self, base.touched, base.moved)  # pyright: ignore[reportArgumentType]
        )
        return None if changes is None else [base.revision, self._revision, *changes]

    def _plain(self) -> list[Any] | dict[Any, Any]:
        """Copy the value without its revision.

        Returns:
            A list or dict, which is sent whole.
        """
        return dict(self) if isinstance(self, dict) else list(self)  # pyright: ignore[reportArgumentType]

    # An override may filter a copy of the delta, which pickling would turn into
    # a patch.
    __copy__ = _plain

    def __deepcopy__(self, memo: dict[int, Any]) -> list[Any] | dict[Any, Any]:
        """Copy the value and its items without the revision.

        Args:
            memo: The objects copied already.

        Returns:
            A list or dict, which is sent whole.
        """
        return copy.deepcopy(self._plain(), memo)

    def __reduce_ex__(self, protocol: Any) -> tuple[Any, ...]:
        """Pickle what the browser needs, for the app instance holding its socket.

        Args:
            protocol: The pickle protocol.

        Returns:
            How to rebuild the value or its patch.
        """
        if (patch := self._wire_patch()) is not None:
            return WirePatch, (patch,)
        return _outgoing, (self._plain(), self._revision, None)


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


def _slots_of(type_: type) -> list[str]:
    """Get the slots of a type that may hold values of its instances.

    Args:
        type_: The type.

    Returns:
        The names of the slots, including the one with the extra fields of a model.
    """
    names: list[str] = []
    for cls in type_.__mro__:
        slots = vars(cls).get("__slots__", ())
        names += (slots,) if isinstance(slots, str) else slots
    return [
        name
        for name in names
        if not name.startswith("__") or name == "__pydantic_extra__"
    ]


def _held_by(holders: Collection[Any]) -> list[Any]:
    """Get the objects that containers and rows hold directly.

    Args:
        holders: The holders. Objects of other types count as holding nothing.

    Returns:
        The objects, without immutable scalars and with proxies unwrapped.
    """
    # The module of the proxies imports this one.
    from reflex_base.state.proxy import MutableProxy

    held: list[Any] = []
    types = set(map(type, holders))
    for type_ in types:
        group = (
            holders
            if len(types) == 1
            else [holder for holder in holders if type(holder) is type_]
        )
        parts: list[Iterable[Any]] = []
        # The containers that have a serializer.
        if issubclass(type_, Mapping):
            parts.append(chain.from_iterable(map(methodcaller("values"), group)))
        elif issubclass(type_, (Sequence, set, frozenset)):
            if not issubclass(type_, (str, bytes, bytearray)):
                parts.append(chain.from_iterable(group))
        elif is_mutable_type(type_):
            parts += [
                (getattr(holder, name, None) for holder in group)
                for name in _slots_of(type_)
            ]
            if type_.__dictoffset__:
                parts.append(chain.from_iterable(map(dict.values, map(vars, group))))
        values = list(chain.from_iterable(parts))
        # Most rows hold nothing but scalars, which this tells the fastest.
        if not _ATOMIC_TYPES.issuperset(map(type, values)):
            held += [value for value in values if type(value) not in _ATOMIC_TYPES]
    if any(issubclass(type_, MutableProxy) for type_ in set(map(type, held))):
        held = [
            value.__wrapped__ if issubclass(type(value), MutableProxy) else value
            for value in held
        ]
    return held


def _is_held(value: list[Any] | dict[Any, Any], objects: Iterable[Any]) -> bool:
    """Check whether an item of a value holds one of some objects, at any depth.

    A row held by another row shows up in both, and a change recorded on one
    would leave the other outdated in the browser.

    Args:
        value: The list or dict.
        objects: The objects. Being an item of the value does not count.

    Returns:
        Whether an item holds one.
    """
    ids = set(map(id, objects))
    seen: set[int] = set()
    holders: Collection[Any] = value.values() if isinstance(value, dict) else value
    while holders:
        # Rows often share no object, but may hold themselves.
        found = {id(held): held for held in _held_by(holders)}
        if not ids.isdisjoint(found):
            return True
        holders = [held for key, held in found.items() if key not in seen]
        seen.update(found)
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
        type_ in _ATOMIC_TYPES or is_mutable_type(type_)
        for type_ in set(map(type, items))
    )


def _diff_list(
    base: list[Any],
    items: list[Any],
    touched: Iterable[Any],
    moved: Iterable[Any],
) -> tuple[list[Any] | None, dict[str, Any]] | None:
    """Describe the change between two lists that share their unchanged items.

    Items are compared by identity, which runs no user code and also finds the
    same item listed twice.

    Args:
        base: The list the browser holds.
        items: The current list.
        touched: Items changed in place.
        moved: Objects taken out or put in, sent again where they are items.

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
    if touched or moved:
        ids = set(map(id, touched))
        if not ids.issubset(map(id, chain(items, base))):
            # Something inside an item changed, and no telling which.
            return None
        ids.update(map(id, moved))
        for i in compress(count(), map(ids.__contains__, map(id, items))):
            if splice is None or not start <= i < start + inserted:
                changed[str(i)] = items[i]
    carried = len(changed) + (inserted if splice else 0)
    return None if carried > _MAX_SHARE * new_len else (splice, changed)


def _diff_dict(
    base: dict[Any, Any],
    items: dict[Any, Any],
    touched: Iterable[Any],
    moved: Iterable[Any],
) -> tuple[list[Any], dict[str, Any]] | None:
    """Describe the change between two dicts that share their unchanged values.

    Args:
        base: The dict the browser holds.
        items: The current dict.
        touched: Values changed in place.
        moved: Objects taken out or put in, sent again where they are values.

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
    ids.update(map(id, moved))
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
    if enabled != (REVISIONS_KEY in vars(root)):
        root._was_touched = True
    _forget_all(root)
    if enabled:
        vars(root)[REVISIONS_KEY] = {}


def restart(root: StateNode, *, from_browser: bool) -> None:
    """Forget what the browser holds, as it is sent all vars without revisions.

    Args:
        root: The root of the states.
        from_browser: Whether the browser asked for it with an event that cannot
            tell that it applies patches, as an older frontend does. The backend
            uses the same event for browsers that may apply them.
    """
    set_enabled(root, not from_browser and REVISIONS_KEY in vars(root))


def _forget_all(state: StateNode) -> None:
    """Drop the revisions of a state and its substates.

    Args:
        state: The state.
    """
    # Without any revision left the entry still says that patches are enabled.
    if vars(state).pop(REVISIONS_KEY, None) is not None:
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
    if (revisions := vars(state).get(REVISIONS_KEY)) is not None:
        return revisions
    root = state
    while True:
        # A shared state serves several browsers from one instance.
        if hasattr(type(root), "_linked_from"):
            return None
        if root.parent_state is None:
            break
        root = root.parent_state
    if REVISIONS_KEY not in vars(root):
        return None
    revisions = vars(state)[REVISIONS_KEY] = {}
    return revisions


def forget(state: StateNode, name: str) -> None:
    """Send a var whole in its next update.

    Args:
        state: The state of the var.
        name: The name of the var.
    """
    if revisions := vars(state).get(REVISIONS_KEY):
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
    revisions = vars(state).get(REVISIONS_KEY)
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


def record_moved(proxy: MutableProxy, objects: Iterable[Any]) -> None:
    """Record what a change took out of a var or put into it.

    The caller holds these objects without a proxy, so a change to an item that
    was taken out and is put back later is not recorded.

    Args:
        proxy: The proxy of the object that changed.
        objects: The arguments and the result of the change.
    """
    state, name = proxy._self_state, proxy._self_field_name
    if (
        (base := state._patch_bases.get(name)) is None
        or base.items is None
        # A change further down sends the item it was made in.
        or proxy.__wrapped__ is not vars(state).get(name)
    ):
        return
    # The module of the proxies imports this one.
    from reflex_base.state.proxy import MutableProxy

    for value in objects:
        if type(value) in _ATOMIC_TYPES:
            continue
        value = value.__wrapped__ if issubclass(type(value), MutableProxy) else value
        # An operator like `+=` takes and returns the var itself.
        if value is proxy.__wrapped__:
            continue
        base.moved.append(value)
        # Several items at once, as for `extend` and `update`.
        if isinstance(value, Mapping):
            value = value.values()
        elif not isinstance(value, (list, tuple)):
            continue
        base.moved += [item for item in value if type(item) not in _ATOMIC_TYPES]


def _unwrap_items(value: list[Any] | dict[Any, Any]) -> None:
    """Replace the proxies of Reflex in a value with the objects they stand for.

    An item read from the state and added again is stored as a proxy, whose
    identity says nothing about the item. Storing the state drops it as well.

    Args:
        value: The list or dict.
    """
    # The module of the proxies imports this one.
    from reflex_base.state.proxy import MutableProxy

    items = value.values() if isinstance(value, dict) else value
    if not any(issubclass(type_, MutableProxy) for type_ in set(map(type, items))):
        return
    for key, item in list(
        value.items() if isinstance(value, dict) else enumerate(value)
    ):
        if issubclass(type(item), MutableProxy):
            value[key] = item.__wrapped__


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
    _unwrap_items(value)
    base = state._patch_bases.get(name)
    # A new sequence starts at random, so that a revision left over from an
    # earlier connection does not match by accident.
    revision = secrets.randbits(40) if base is None else base.revision + 1
    revisions[name] = revision
    state._was_touched = True
    if (
        base is not None
        and base.items is not None
        and base.touched
        and _is_held(value, base.touched)
    ):
        base.items = None
    if _is_checked(value):
        _check_unrecorded(state, name, value, base)
    out = _outgoing(value, revision, base)
    if (sent := _sent.get()) is not None:
        sent.append((state, name, out))
    return out


class SentValues:
    """The values built into a delta, matched against what is left of it.

    The browser holds nothing of a delta that failed to build, nor a value that
    a ``get_delta`` override dropped or edited.
    """

    __slots__ = ("_values",)

    def __init__(self) -> None:
        """Start without any value."""
        self._values: list[tuple[StateNode, str, Any]] = []

    @contextlib.contextmanager
    def collect(self) -> Iterator[None]:
        """Collect the values built in this block, or forget them if it raises."""
        token = _sent.set(self._values)
        try:
            yield
        except BaseException:
            self.confirm({})
            raise
        finally:
            _sent.reset(token)

    def forget_edited(self, delta: Mapping[str, Any]) -> None:
        """Send the values an override changed whole next time.

        Args:
            delta: The delta as the override returned it.
        """
        kept = []
        for state, name, out in self._values:
            if _in_delta(delta, state, name, out) and (
                _changed_since(state, name, out)
                or _same_items(out, vars(state).get(name))
            ):
                kept.append((state, name, out))
            else:
                forget(state, name)
        self._values[:] = kept

    def confirm(self, delta: Mapping[str, Any]) -> None:
        """Check the finished delta, and bring values that changed up to date.

        Args:
            delta: The delta. A value changed while its coroutines were resolved
                is replaced: its var is no longer dirty after this delta.
        """
        for state, name, out in self._values:
            if not _in_delta(delta, state, name, out):
                forget(state, name)
            elif _changed_since(state, name, out):
                value = vars(state)[name]
                delta[state.get_full_name()][name + FIELD_MARKER] = (
                    value.copy() if type(value) in (list, dict) else value
                )
                forget(state, name)
        # A task started while the delta was built still refers to this list.
        self._values.clear()


def _in_delta(delta: Mapping[str, Any], state: StateNode, name: str, out: Any) -> bool:
    """Check that a delta still carries the value built for a var.

    Args:
        delta: The delta.
        state: The state of the var.
        name: The name of the var.
        out: The value built.

    Returns:
        Whether it does.
    """
    values = delta.get(state.get_full_name())
    return values is not None and values.get(name + FIELD_MARKER) is out


def _changed_since(state: StateNode, name: str, out: _Outgoing) -> bool:
    """Check whether a var changed after its value was built into a delta.

    Args:
        state: The state of the var.
        name: The name of the var.
        out: The value built.

    Returns:
        Whether it did.
    """
    return vars(state).get(REVISIONS_KEY, {}).get(name) != out._revision


def _same_items(a: Any, b: Any) -> bool:
    """Check that two lists or dicts hold the same objects in the same order.

    Args:
        a: A list or dict.
        b: The other one, of the same kind.

    Returns:
        Whether they do.
    """
    if len(a) != len(b):
        return False
    if isinstance(a, dict):
        return all(map(is_, a, b)) and all(map(is_, a.values(), b.values()))
    return all(map(is_, a, b))


def merge_late(delta: dict[str, Any], late: Mapping[str, Mapping[str, Any]]) -> None:
    """Add the changes made while a delta was built to it.

    Args:
        delta: The delta, not sent yet.
        late: The delta of the later changes.
    """
    for state_name, values in late.items():
        earlier = delta.get(state_name, {})
        for key, value in values.items():
            if isinstance(value, _Outgoing) and key in earlier:
                # Its base is the value it replaces here, which is never sent.
                value._base = None
        delta[state_name] = {**earlier, **values}


def _digest_items(value: list[Any] | dict[Any, Any]) -> dict[int, bytes] | None:
    """Digest the items that can change in place.

    Args:
        value: The list or dict.

    Returns:
        The digests by the id of the item, or None if a serializer of the app
        fails, which is for whoever sends the value to report.
    """
    try:
        return {
            id(item): hashlib.blake2b(
                json_dumps(item).encode(), digest_size=16
            ).digest()
            for item in (value.values() if isinstance(value, dict) else value)
            if type(item) not in _ATOMIC_TYPES
        }
    except Exception:
        return None


def _is_checked(value: Any) -> TypeIs[list[Any] | dict[Any, Any]]:
    """Whether a value is checked for unrecorded changes.

    Args:
        value: The value of a var that has a revision.

    Returns:
        True in development, unless the value is too large.
    """
    return (
        type(value) in (list, dict)
        and len(value) <= _MAX_CHECKED_ITEMS
        and environment.REFLEX_ENV_MODE.get() != constants.Env.PROD
    )


def restore_checks(state: StateNode) -> None:
    """Remember the items of a loaded state, to find unrecorded changes to them.

    Args:
        state: The state, just loaded from storage.
    """
    for name in vars(state)[REVISIONS_KEY]:
        if (
            _is_checked(value := vars(state).get(name))
            and (digests := _digest_items(value)) is not None
        ):
            state._patch_digests[name] = digests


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
    known = state._patch_digests.pop(name, None)
    if (digests := _digest_items(value)) is None:
        return
    state._patch_digests[name] = digests
    if known is None or base is None or base.items is None:
        return
    held = base.items.values() if isinstance(base.items, dict) else base.items
    recorded = set(map(id, chain(base.touched, base.moved)))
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
    pending = [root]
    while pending:
        state = pending.pop()
        pending.extend(state.substates.values())
        values = delta.get(state.get_full_name(), {})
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
