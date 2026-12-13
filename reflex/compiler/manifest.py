"""Validate JSON records at the compile cache boundary before using any of them."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any, TypedDict, TypeGuard

from reflex.compiler.page_cache import ABSENT_ENTRY, RACY_ENTRY

if TYPE_CHECKING:
    from reflex.compiler.dependencies import DeclaredInputs


class PageRecord(TypedDict):
    """A page's inputs and contributions to shared compiler outputs."""

    deps: list[str]
    declared: DeclaredInputs | None
    observed: dict[str, str]
    registration: str
    app_wraps: dict[str, str]
    component_counts: dict[str, int]
    is_stateful: bool
    state_slice: dict[str, dict[str, Any]] | None
    dynamic_claims: list[list[str]]
    memo_keys: list[str]
    radix: bool


class MemoRecord(TypedDict):
    """Definitions and input files for a generated memo module."""

    def_keys: list[list[str]]
    deps: list[str]
    owner_route: str | None


def _strings(value: object) -> TypeGuard[list[str]]:
    """Check a JSON string array.

    Args:
        value: Decoded JSON field.

    Returns:
        True for an array of strings.
    """
    return isinstance(value, list) and all(
        isinstance(v, str) and "\0" not in v for v in value
    )


def _pairs(value: object) -> bool:
    """Check the arity of entries that the compiler unpacks as pairs.

    Args:
        value: Decoded JSON field.

    Returns:
        True for an array of string pairs.
    """
    return isinstance(value, list) and all(
        _strings(pair) and len(pair) == 2 for pair in value
    )


def _mapping(value: object, kind: type = str) -> bool:
    """Check values of an object whose keys are strings by JSON construction.

    Args:
        value: Decoded JSON field.
        kind: Required type of each value.

    Returns:
        Whether the object has the expected value type.
    """
    return isinstance(value, dict) and all(isinstance(v, kind) for v in value.values())


def _page(entry: object) -> TypeGuard[PageRecord]:
    """Validate the inputs, dynamic state claims and context data of a route.

    Args:
        entry: Page record from the manifest.

    Returns:
        Whether this record can be used for a route.
    """
    if not isinstance(entry, dict):
        return False
    declared = entry["declared"]
    state = entry["state_slice"]
    return (
        _strings(entry["deps"])
        and _mapping(entry["observed"])
        and all(
            key.startswith(("env:", "dir:")) and "\0" not in key
            for key in entry["observed"]
        )
        and (
            declared is None
            or (
                isinstance(declared, dict)
                and isinstance(declared["digest"], str | None)
                and _strings(declared["files"])
                and _strings(declared["globs"])
            )
        )
        and isinstance(entry["registration"], str)
        and _mapping(entry["app_wraps"])
        and _mapping(entry["component_counts"], int)
        and isinstance(entry["is_stateful"], bool)
        and (
            state is None
            or (
                isinstance(state, dict)
                and isinstance(state["initial_state"], dict)
                and _mapping(state["client_storage"], dict)
                and _mapping(state["schema"], list)
            )
        )
        and _pairs(entry["dynamic_claims"])
        and _strings(entry["memo_keys"])
        and isinstance(entry["radix"], bool)
    )


def _memo(entry: object) -> TypeGuard[MemoRecord]:
    """Validate a memo module before looking up its owner.

    Args:
        entry: Memo record from the manifest.

    Returns:
        Whether the record has the expected memo fields.
    """
    return (
        isinstance(entry, dict)
        and _pairs(entry["def_keys"])
        and _strings(entry["deps"])
        and isinstance(entry["owner_route"], str | None)
    )


def _imports(entries: object) -> bool:
    """Check the exact keyword arguments accepted by ImportVar.

    Args:
        entries: Serialized imports for one library.

    Returns:
        Whether every entry can be passed to ImportVar.
    """
    return isinstance(entries, list) and all(
        isinstance(item, dict)
        and len(item) == 6
        and isinstance(item["tag"], str | None)
        and isinstance(item["alias"], str | None)
        and isinstance(item["package_path"], str)
        and isinstance(item["is_default"], bool | None)
        and isinstance(item["install"], bool | None)
        and isinstance(item["render"], bool | None)
        for item in entries
    )


def validate(data: object, schema: int) -> bool:
    """Reject partial records before seeding process caches or publishing files.

    Args:
        data: The decoded JSON document.
        schema: The layout version this compiler can read.

    Returns:
        Whether the document can be used for an incremental attempt.
    """
    if not isinstance(data, dict) or data.get("schema") != schema:
        return False
    try:
        entry = data["entry"]
        states = data["module_states"]
        root = data["app_root"]
        return (
            isinstance(data["root"], str)
            and isinstance(data["reflex_version"], str)
            and isinstance(data["mode"], str)
            and isinstance(data["uses_upload"], bool)
            and isinstance(entry, dict)
            and isinstance(entry["path"], str | None)
            and isinstance(entry["digest"], str | None)
            and _mapping(data["globals"])
            and all("\0" not in path for path in data["globals"].values())
            and _strings(data["globals_absent"])
            and _mapping(data["outputs"])
            and _mapping(data["plugin_sources"])
            and all("\0" not in name for name in data["plugin_sources"])
            and isinstance(states, dict)
            and _strings(states["names"])
            and _strings(states["files"])
            and _strings(states["dynamic"])
            and isinstance(root, dict)
            and _mapping(root["wraps"])
            and _strings(root["libraries"])
            and _strings(root["memo_keys"])
            and isinstance(data["pages"], dict)
            and all(_page(v) for v in data["pages"].values())
            and isinstance(data["memo_files"], dict)
            and all(_memo(v) for v in data["memo_files"].values())
            and isinstance(data["all_imports"], dict)
            and all(_imports(v) for v in data["all_imports"].values())
            and isinstance(data["files"], dict)
            and all(
                value in (ABSENT_ENTRY, RACY_ENTRY)
                or (
                    isinstance(value, list)
                    and len(value) == 5
                    and isinstance(value[0], str)
                    and all(isinstance(n, int) for n in value[1:])
                )
                for value in data["files"].values()
            )
            and isinstance(data["import_names"], dict)
            and all(
                isinstance(value, list)
                and len(value) == 2
                and isinstance(value[0], list)
                and len(value[0]) == 4
                and all(isinstance(n, int) for n in value[0])
                and _strings(value[1])
                for value in data["import_names"].values()
            )
        )
    except KeyError:
        # One boundary for missing required fields at every depth.
        return False
